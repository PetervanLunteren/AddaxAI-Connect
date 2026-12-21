"""
The activity log page: who did what, and when. What a line is and how it is
written lives in utils/activity.py.

Two routers on the same function, like the API keys. A project admin reads
the lines of their project. A server admin reads every line on the server,
also those of a project that is gone, and can narrow it to one project.

There is no route that changes or removes a line.
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_async_session
from shared.models import ActivityEvent, User
from auth.permissions import require_project_admin_access, require_server_admin
from utils.activity import GROUPS

project_router = APIRouter(prefix="/api/projects/{project_id}/activity", tags=["activity"])
server_router = APIRouter(prefix="/api/admin/activity", tags=["activity"])

PAGE_SIZE = 100


class ActivityEventOut(BaseModel):
    id: int
    created_at: datetime
    actor_label: str
    by_api_key: bool
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    action: str
    target_label: Optional[str] = None
    details: Optional[dict] = None


class ActivityPage(BaseModel):
    events: List[ActivityEventOut]
    has_more: bool  # ask again with before_id of the last line


class Filters:
    """The filters of the page, the same for both routers."""

    def __init__(
        self,
        group: Optional[str] = Query(None, description="The type of action, the part of the code before the dot"),
        # The log page cuts a longer search to this (MAX_SEARCH in components/ActivityLog.tsx).
        search: Optional[str] = Query(None, max_length=200, description="Part of the user, the name of the thing or the project"),
        since: Optional[datetime] = Query(None),
        until: Optional[datetime] = Query(None),
        before_id: Optional[int] = Query(None, description="Only lines older than this one"),
        limit: int = Query(PAGE_SIZE, ge=1, le=PAGE_SIZE),
    ) -> None:
        if group is not None and group not in GROUPS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown type of action '{group}'")
        self.group = group
        self.search = search.strip() if search else None
        self.since = since
        self.until = until
        self.before_id = before_id
        self.limit = limit


async def _page(db: AsyncSession, project_id: Optional[int], filters: Filters) -> ActivityPage:
    """The newest lines first. project_id None is every line on the server."""
    query = select(ActivityEvent)
    if project_id is not None:
        query = query.where(ActivityEvent.project_id == project_id)
    if filters.group:
        query = query.where(ActivityEvent.action.startswith(f"{filters.group}.", autoescape=True))
    if filters.search:
        # The project too, the only way to find a project that is gone.
        query = query.where(or_(
            ActivityEvent.actor_label.icontains(filters.search, autoescape=True),
            ActivityEvent.target_label.icontains(filters.search, autoescape=True),
            ActivityEvent.project_name.icontains(filters.search, autoescape=True),
        ))
    if filters.since:
        query = query.where(ActivityEvent.created_at >= filters.since)
    if filters.until:
        query = query.where(ActivityEvent.created_at < filters.until)
    if filters.before_id is not None:
        query = query.where(ActivityEvent.id < filters.before_id)

    # One more than asked, to know whether there is a next page.
    rows = (await db.execute(query.order_by(ActivityEvent.id.desc()).limit(filters.limit + 1))).scalars().all()
    events = [
        ActivityEventOut(
            id=row.id,
            created_at=row.created_at,
            actor_label=row.actor_label,
            by_api_key=row.actor_user_id is None,
            project_id=row.project_id,
            project_name=row.project_name,
            action=row.action,
            target_label=row.target_label,
            details=row.details,
        )
        for row in rows[:filters.limit]
    ]
    return ActivityPage(events=events, has_more=len(rows) > filters.limit)


@project_router.get("", response_model=ActivityPage)
async def list_project_activity(
    project_id: int,
    filters: Filters = Depends(),
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
) -> ActivityPage:
    """The activity log of this project, for its admins."""
    return await _page(db, project_id, filters)


@server_router.get("", response_model=ActivityPage)
async def list_server_activity(
    project_id: Optional[int] = Query(None, description="Only the lines of this project"),
    filters: Filters = Depends(),
    user: User = Depends(require_server_admin),
    db: AsyncSession = Depends(get_async_session),
) -> ActivityPage:
    """Every line on the server: the server events and those of all projects."""
    return await _page(db, project_id, filters)
