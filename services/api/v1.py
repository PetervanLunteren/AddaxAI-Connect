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
from datetime import date
from typing import Annotated, Dict, List, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from shared.version import __version__
from shared.database import get_async_session
from shared.logger import get_logger
from shared.models import ApiKey, Camera, Project
from auth.api_keys import CAMERAS_ADD, CAMERAS_READ, LOCATIONS_READ, require_scope
from routers.cameras import camera_in_service, camera_responses, device_id_in_use_detail, new_camera
from utils.activity import listed, record_activity
from utils.tags import MAX_TAG_LENGTH

logger = get_logger("api.v1")

v1_app = FastAPI(
    title="AddaxAI Connect API",
    description=(
        "Reach AddaxAI Connect from another platform with an API key. An admin makes "
        "a key on the API keys page and chooses what it may do. Send it with every "
        "request as `Authorization: Bearer <key>`."
    ),
    version=f"v1 ({__version__})",
    # A path with a slash too many is a 404, not a redirect. Behind nginx the
    # redirect would point at http, and a client that follows it could send
    # its key unencrypted.
    redirect_slashes=False,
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


async def project_for(db: AsyncSession, key: ApiKey, asked: Optional[int]) -> Optional[Project]:
    """The project a request is about. A project key works in its own project
    and nowhere else. A server key (no project) works in the one that is
    asked for, or in all of them when none is (None). A project that does
    not exist is a 404 for every call, so a typo never looks like an empty
    project."""
    if key.project_id is not None and asked not in (None, key.project_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This API key cannot be used for that project",
        )
    project_id = key.project_id if key.project_id is not None else asked
    if project_id is None:
        return None
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@v1_app.get("/cameras", response_model=CameraList, summary="List cameras")
async def list_cameras(
    project_id: Optional[int] = Query(None, description="Only the cameras of this project"),
    key: ApiKey = Depends(require_scope(CAMERAS_READ)),
    db: AsyncSession = Depends(get_async_session),
):
    """
    The cameras the key may read, with their health. Retired cameras are left
    out, so a `camera_id` is in the list once. An upload that named no camera
    is no camera and is not in the list.

    `site` and `gps` need the permission `locations:read`.
    """
    project = await project_for(db, key, project_id)

    query = (
        select(Camera, Project.name)
        .join(Project, Project.id == Camera.project_id)
        .where(Camera.retired_at.is_(None), Camera.is_placeholder.is_(False))
        .order_by(Camera.device_id, Camera.id)
    )
    if project is not None:
        query = query.where(Camera.project_id == project.id)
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


# --- Adding cameras ---

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# The limit of the tag field in the app, so the API stores nothing the app refuses.
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TAG_LENGTH)]
MAX_CAMERAS_PER_CALL = 500

# A field the API does not know is refused, never dropped in silence: a
# caller that misspells sim_expiry_date must not think it was saved.
STRICT = ConfigDict(extra="forbid")


class NewCamera(BaseModel):
    model_config = STRICT

    # What the camera reports with. 50 is the width of the column.
    camera_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    sim_expiry_date: Optional[date] = None
    tags: List[Tag] = Field(default_factory=list, max_length=20)
    custom_fields: Dict[ShortText, Annotated[str, StringConstraints(max_length=500)]] = Field(
        default_factory=dict, max_length=50)


class AddCameras(BaseModel):
    model_config = STRICT

    project_id: Optional[int] = Field(None, description="Needed with a server key. A project key adds to its own project.")
    cameras: List[NewCamera] = Field(min_length=1, max_length=MAX_CAMERAS_PER_CALL)


class AddResult(BaseModel):
    camera_id: str
    # added: the camera is new in the project. exists: it was there already
    # and is left as it was. refused: it is not added, see reason.
    result: Literal["added", "exists", "refused"]
    id: Optional[int] = None  # of the camera in this project, when added or exists
    reason: Optional[str] = None


class AddCamerasResponse(BaseModel):
    project: ProjectRef
    results: List[AddResult]


@v1_app.post("/cameras", response_model=AddCamerasResponse, summary="Add cameras")
async def add_cameras(
    body: AddCameras,
    key: ApiKey = Depends(require_scope(CAMERAS_ADD)),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Add cameras to a project, so it accepts their photos. One result per
    camera, in the order they were sent.

    A camera that is in the project already is left as it was and answered
    with `exists`, so the same list can be sent again. Nothing here changes,
    moves or removes a camera.
    """
    project = await project_for(db, key, body.project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A server key needs a project_id to add cameras to",
        )
    project_id = project.id

    results: List[AddResult] = []
    for new in body.cameras:
        existing = await camera_in_service(db, new.camera_id)
        if existing is None:
            camera = new_camera(
                project_id, new.camera_id, custom_fields=new.custom_fields,
                tags=new.tags, sim_expiry_date=new.sim_expiry_date,
            )
            try:
                # A savepoint per camera. When another request adds the same
                # id at the same moment, the unique index refuses this one
                # and only this row is undone.
                async with db.begin_nested():
                    db.add(camera)
                results.append(AddResult(camera_id=new.camera_id, result="added", id=camera.id))
                continue
            except IntegrityError:
                existing = await camera_in_service(db, new.camera_id)
                if existing is None:
                    raise

        if existing.project_id == project_id:
            results.append(AddResult(camera_id=new.camera_id, result="exists", id=existing.id))
        else:
            # No user, so the sentence does not name the other project.
            results.append(AddResult(
                camera_id=new.camera_id, result="refused",
                reason=await device_id_in_use_detail(db, existing, None, project_id),
            ))

    added = [result.camera_id for result in results if result.result == "added"]
    if added:
        # The key is who did it: it belongs to a platform, not to a person.
        target, counted = listed(added)
        await record_activity(db, key, "camera.create", project_id=project_id, target=target, details=counted)
    await db.commit()
    logger.info(
        "Cameras added with an API key", api_key_id=key.id, project_id=project_id,
        added=sum(1 for r in results if r.result == "added"), sent=len(results),
    )
    return AddCamerasResponse(project=ProjectRef(id=project.id, name=project.name), results=results)
