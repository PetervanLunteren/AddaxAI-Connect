"""API keys: what a key is, and whether it may pass.

Another platform reads the public API (/api/v1, services/api/v1.py) with a
key that an admin made on the API keys page (routers/api_keys.py). Two rules
keep keys apart from people:

- A key works only on /api/v1, and /api/v1 accepts nothing but a key. A key
  starts with "aac_" and is not a JWT, so every other route refuses it.
- A key cannot manage keys. Those routes take a logged-in admin.

A key is 32 random bytes. That cannot be guessed, so a plain SHA-256 is
enough to store it (the same reasoning as the recovery codes in
two_factor.py), and the lookup is one read on a unique index.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, List, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_async_session
from shared.logger import get_logger
from shared.models import ApiKey

logger = get_logger("api.auth.api_keys")

# The start of every key. It tells a key from a login token, and lets a
# secret scanner recognise one that was committed by accident.
KEY_PREFIX = "aac_"

# What a key can be allowed to do. The page has the words for each
# (services/frontend/src/components/ApiKeys.tsx).
CAMERAS_READ = "cameras:read"
LOCATIONS_READ = "locations:read"
# The one scope that writes. It adds cameras and nothing else: a key never
# changes, moves or removes one, so Connect stays the owner of the list.
CAMERAS_ADD = "cameras:add"
SCOPES = {CAMERAS_READ, LOCATIONS_READ, CAMERAS_ADD}

# A key that ends within this many days is "expiring": the page and Needs
# attention warn about it.
EXPIRING_DAYS = 14

ACTIVE = "active"
EXPIRING = "expiring"
EXPIRED = "expired"


def new_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def key_status(expires_at: Optional[datetime], now: datetime) -> str:
    """The one rule for the page, Needs attention and the check at the door."""
    if expires_at is None:
        return ACTIVE
    if expires_at <= now:
        return EXPIRED
    if expires_at <= now + timedelta(days=EXPIRING_DAYS):
        return EXPIRING
    return ACTIVE


def scopes_error(scopes: List[str]) -> Optional[str]:
    """Why these scopes cannot be saved, or None when they can."""
    if not scopes:
        return "Choose at least one permission"
    unknown = sorted(set(scopes) - SCOPES)
    if unknown:
        return f"Unknown permission {', '.join(unknown)}"
    if LOCATIONS_READ in scopes and CAMERAS_READ not in scopes:
        # A location is a field of a camera, so there is nothing to put it on.
        return "Camera locations need the cameras permission"
    return None


def _refuse(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authenticate(db: AsyncSession, token: Optional[str], now: datetime) -> ApiKey:
    """The key behind `token`, or a 401.

    An expired key gets its own sentence: only the holder of the real key
    gets that far, and it tells them what to fix.
    """
    if not token or not token.startswith(KEY_PREFIX):
        raise _refuse("An API key is required")
    key = (await db.execute(
        select(ApiKey).where(ApiKey.key_hash == hash_key(token))
    )).scalar_one_or_none()
    if key is None:
        raise _refuse("Invalid API key")
    if key_status(key.expires_at, now) == EXPIRED:
        raise _refuse("This API key has expired")

    # One statement that only writes when the stamp is empty or old, so a
    # busy reader does not cost a write per request and two requests at once
    # cannot clash.
    await db.execute(
        text("""
            UPDATE api_keys SET last_used_at = now()
            WHERE id = :id AND (last_used_at IS NULL OR last_used_at < now() - interval '5 minutes')
        """),
        {"id": key.id},
    )
    await db.commit()
    # The request log cannot know which key asked, so this line says it. It
    # carries the same request_id as the request line.
    logger.info("API key used", api_key_id=key.id, project_id=key.project_id)
    return key


# auto_error off, so a missing header gets our own 401 and not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False, description="An API key, made on the API keys page")


async def api_key(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: AsyncSession = Depends(get_async_session),
) -> ApiKey:
    """The key of this request. Every route of the public API depends on it."""
    token = credentials.credentials if credentials else None
    return await authenticate(db, token, datetime.now(timezone.utc))


def require_scope(scope: str) -> Callable[..., Awaitable[ApiKey]]:
    """A dependency that lets a key pass only when it has `scope`."""
    async def check(key: ApiKey = Depends(api_key)) -> ApiKey:
        if scope not in key.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This API key does not have the permission {scope}",
            )
        return key
    return check
