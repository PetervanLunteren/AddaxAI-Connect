"""
The API keys page: admins make and revoke the keys other platforms read the
public API with (/api/v1). What a key is lives in auth/api_keys.py.

Two routers, one for a project and one for the whole server, on the same
three functions. A project admin manages the keys of their project and sees
the server keys too, since those work in the project as well. A server admin
manages the server keys.

These routes take a logged-in admin, never a key: a key cannot make keys.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.database import get_async_session
from shared.logger import get_logger
from shared.models import ApiKey, User
from auth.api_keys import hash_key, key_status, new_key, scopes_error
from utils.activity import record_activity
from auth.permissions import require_project_admin_access, require_server_admin

logger = get_logger("api.api_keys")
settings = get_settings()

project_router = APIRouter(prefix="/api/projects/{project_id}/api-keys", tags=["api-keys"])
server_router = APIRouter(prefix="/api/admin/api-keys", tags=["api-keys"])


# --- Schemas ---

class ApiKeyOut(BaseModel):
    """A key as the page lists it. Never the key itself, never its hash."""
    id: int
    name: str
    key_hint: str
    scopes: List[str]
    created_by: Optional[str] = None  # email, None when that user is gone
    created_at: datetime
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    status: str  # active | expiring | expired, see auth.api_keys.key_status
    server_wide: bool  # a key of the whole server, not of one project


class ApiKeyList(BaseModel):
    keys: List[ApiKeyOut]


class ApiKeyCreate(BaseModel):
    name: str = Field(max_length=100)
    scopes: List[str]
    expires_in_days: Optional[int] = Field(None, ge=1, le=366)  # None: no expiry


class ApiKeyCreated(ApiKeyOut):
    key: str  # the only time the key leaves the server


# --- Shared by both routers; project_id None is the server ---

def _out(key: ApiKey, created_by: Optional[str], now: datetime) -> ApiKeyOut:
    return ApiKeyOut(
        id=key.id,
        name=key.name,
        key_hint=key.key_hint,
        scopes=key.scopes,
        created_by=created_by,
        created_at=key.created_at,
        expires_at=key.expires_at,
        last_used_at=key.last_used_at,
        status=key_status(key.expires_at, now),
        server_wide=key.project_id is None,
    )


async def _list(db: AsyncSession, project_id: Optional[int]) -> List[ApiKeyOut]:
    rows = (await db.execute(
        select(ApiKey, User.email)
        .outerjoin(User, User.id == ApiKey.created_by_user_id)
        .where(ApiKey.project_id == project_id if project_id is not None else ApiKey.project_id.is_(None))
        .order_by(ApiKey.created_at.desc(), ApiKey.id.desc())
    )).all()
    now = datetime.now(timezone.utc)
    return [_out(key, email, now) for key, email in rows]


async def _create(db: AsyncSession, project_id: Optional[int], body: ApiKeyCreate, user: User) -> ApiKeyCreated:
    if settings.demo_mode:
        # The demo visitor is a project admin, so anyone could make keys.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API keys are switched off on the demo server",
        )
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Give the key a name")
    if error := scopes_error(body.scopes):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error)

    now = datetime.now(timezone.utc)
    secret = new_key()
    key = ApiKey(
        project_id=project_id,
        name=name,
        key_hash=hash_key(secret),
        key_hint=secret[-4:],
        scopes=sorted(set(body.scopes)),
        created_by_user_id=user.id,
        expires_at=now + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )
    db.add(key)
    await record_activity(
        db, user, "integration.key_create", project_id=project_id, target=name,
        details={"scopes": key.scopes, "expires_at": key.expires_at},
    )
    await db.commit()
    await db.refresh(key)
    logger.info("API key created", api_key_id=key.id, name=name, project_id=project_id,
                scopes=key.scopes, user_id=user.id)
    return ApiKeyCreated(**_out(key, user.email, now).model_dump(), key=secret)


async def _revoke(db: AsyncSession, project_id: Optional[int], key_id: int, user: User) -> None:
    key = await db.get(ApiKey, key_id)
    # A key of another project is as absent as one that does not exist.
    if key is None or key.project_id != project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    await db.delete(key)
    await record_activity(db, user, "integration.key_revoke", project_id=project_id, target=key.name)
    await db.commit()
    # The row is gone, so this line is the record that the key existed.
    logger.info("API key revoked", api_key_id=key_id, name=key.name, project_id=project_id, user_id=user.id)


# --- A project's keys ---

@project_router.get("", response_model=ApiKeyList)
async def list_project_keys(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Every key that works in this project: its own, then the server keys.
    A project admin sees who else can reach the project, with who made each
    key and when it was last used. Revoking a server key stays with the
    server admin (revoke_project_key answers 404 for one)."""
    return ApiKeyList(keys=await _list(db, project_id) + await _list(db, None))


@project_router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_project_key(
    project_id: int,
    body: ApiKeyCreate,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Make a key for this project. The answer is the only time the key is shown."""
    return await _create(db, project_id, body, user)


@project_router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_project_key(
    project_id: int,
    key_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Revoke a key of this project. It stops working at once."""
    await _revoke(db, project_id, key_id, user)


# --- The server's keys ---

@server_router.get("", response_model=ApiKeyList)
async def list_server_keys(
    user: User = Depends(require_server_admin),
    db: AsyncSession = Depends(get_async_session),
):
    """The keys that can read every project on this server."""
    return ApiKeyList(keys=await _list(db, None))


@server_router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_server_key(
    body: ApiKeyCreate,
    user: User = Depends(require_server_admin),
    db: AsyncSession = Depends(get_async_session),
):
    """Make a key for the whole server. The answer is the only time the key is shown."""
    return await _create(db, None, body, user)


@server_router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_server_key(
    key_id: int,
    user: User = Depends(require_server_admin),
    db: AsyncSession = Depends(get_async_session),
):
    """Revoke a server key. It stops working at once."""
    await _revoke(db, None, key_id, user)
