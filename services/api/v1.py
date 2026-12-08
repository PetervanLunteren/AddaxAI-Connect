"""
The public API: what another platform may ask with an API key.

An app of its own, mounted on /api/v1 by main.py. That keeps it apart from
the API of the web app in two ways that matter. Its reference at
/api/v1/docs lists only these routes, and it does not show up in /api/docs.
And its routes accept nothing but an API key (auth/api_keys.py), while the
other routes accept nothing but a login.

This is a promise to other people's code. A field can be added. A field
that is out is never renamed, removed or given another meaning. A change
that breaks a reader goes in /api/v2.
"""
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.version import __version__
from shared.database import get_async_session
from shared.models import ApiKey, Camera, Project
from auth.api_keys import CAMERAS_READ, LOCATIONS_READ, require_scope
from routers.cameras import camera_responses

v1_app = FastAPI(
    title="AddaxAI Connect API",
    description=(
        "Read from AddaxAI Connect with an API key. An admin makes a key on the "
        "API keys page and chooses what it may read. Send it with every request "
        "as `Authorization: Bearer <key>`."
    ),
    version=f"v1 ({__version__})",
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)


class ProjectRef(BaseModel):
    id: int
    name: str


class SiteOut(BaseModel):
    id: int
    name: str
    latitude: float
    longitude: float


class Coordinates(BaseModel):
    latitude: float
    longitude: float


class CameraOut(BaseModel):
    id: int
    camera_id: Optional[str] = None  # what the camera reports with, its IMEI for most models
    project: ProjectRef
    status: str  # active | inactive | never_reported, from when the server last heard from it
    battery_percentage: Optional[int] = None
    signal_quality: Optional[int] = None
    sd_utilization_percentage: Optional[float] = None
    # The camera's own clock, read in the timezone of the server.
    last_report_at: Optional[str] = None
    last_image_at: Optional[str] = None
    sim_expiry_date: Optional[str] = None  # YYYY-MM-DD
    low_battery: bool
    sd_nearly_full: bool
    sim_expiring: bool
    tags: List[str]
    custom_fields: Dict[str, object]
    # Only with the permission locations:read, else null.
    site: Optional[SiteOut] = None  # where the camera stands now
    gps: Optional[Coordinates] = None  # its own last GPS reading


class CameraList(BaseModel):
    cameras: List[CameraOut]


@v1_app.get("/cameras", response_model=CameraList, summary="List cameras")
async def list_cameras(
    project_id: Optional[int] = Query(None, description="Only the cameras of this project"),
    key: ApiKey = Depends(require_scope(CAMERAS_READ)),
    db: AsyncSession = Depends(get_async_session),
):
    """
    The cameras the key may read, with their health. Retired cameras are left
    out, so a `camera_id` is in the list once.

    `site` and `gps` need the permission `locations:read`.
    """
    # A project key reads its own project, a server key (no project) reads all.
    if key.project_id is not None:
        if project_id not in (None, key.project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This API key cannot read that project",
            )
        project_id = key.project_id

    query = (
        select(Camera, Project.name)
        .join(Project, Project.id == Camera.project_id)
        .where(Camera.retired_at.is_(None))
        .order_by(Camera.device_id, Camera.id)
    )
    if project_id is not None:
        query = query.where(Camera.project_id == project_id)
    found = (await db.execute(query)).all()

    # The rows of the Cameras page, so the flags here are the ones people see.
    rows = await camera_responses(db, [camera for camera, _ in found], set())
    with_location = LOCATIONS_READ in key.scopes

    return CameraList(cameras=[
        CameraOut(
            id=row.id,
            camera_id=row.device_id,
            project=ProjectRef(id=camera.project_id, name=project_name),
            status=row.status,
            battery_percentage=row.battery_percentage,
            signal_quality=row.signal_quality,
            sd_utilization_percentage=row.sd_utilization_percentage,
            last_report_at=row.last_report_timestamp,
            last_image_at=row.last_image_timestamp,
            sim_expiry_date=row.sim_expiry_date,
            low_battery=row.low_battery,
            sd_nearly_full=row.sd_nearly_full,
            sim_expiring=row.sim_expiring,
            tags=row.tags or [],
            custom_fields=row.custom_fields or {},
            site=SiteOut(**row.current_site) if with_location and row.current_site else None,
            gps=(
                Coordinates(latitude=row.location["lat"], longitude=row.location["lon"])
                if with_location and row.location else None
            ),
        )
        for (camera, project_name), row in zip(found, rows)
    ])
