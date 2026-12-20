"""
Bulk image upload endpoints

Project-admin-only. The client scans the user's folder locally, picks a
camera, then POSTs one file at a time to a job's staging prefix. Once
every file is in MinIO the client calls /finalize, which flips the job
to 'processing' and publishes to the bulk-upload worker.

Status flow:
    uploading -> processing -> done | failed | cancelled
"""
import asyncio
import io
import os
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, NamedTuple, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from shared.bulk_dedup import files_already_present, safe_basename
from shared.bulk_jobs import BULK_IMAGE_EXTENSIONS, BULK_MAX_FILE_MB
from shared.camera_names import shown_name, shown_name_of
from shared.camera_profiles import identify_camera_profile
from shared.camera_status import camera_status
from shared.database import get_async_session
from shared.logger import get_logger
from shared.models import BulkUploadJob, Camera, Deployment, Image, Project, Site, User
from shared.queue import QUEUE_BULK_UPLOAD_JOB_PROCESS, RedisQueue
from shared.storage import BUCKET_BULK_UPLOAD_STAGING, StorageClient
from auth.permissions import require_project_admin_access
from routers.cameras import device_id_in_use_detail
from routers.image_admin import delete_images_by_ids
from utils.activity import record_activity
from utils.camera_recency import fetch_camera_recency
from utils.image_delete import delete_image_files
from utils.spreadsheet import SafeCsvWriter

router = APIRouter(
    prefix="/api/projects/{project_id}/bulk-upload",
    tags=["bulk-upload"],
)
logger = get_logger("api.bulk_upload")

# Per-file and per-job caps. The file limit is shared with the worker.
# 20000 files matches the per-job cap users see in the modal, sized for a
# full-season SD card pull.
MAX_FILE_SIZE_BYTES = BULK_MAX_FILE_MB * 1024 * 1024
MAX_FILES_PER_JOB = 20000
# A camera clock correction never needs more than this. Thirty years covers
# a clock reset to the firmware's default year.
MAX_TIME_OFFSET_SECONDS = 30 * 366 * 24 * 3600
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg"}

# Jobs that have been accepting uploads for longer than this without a
# finalize call get auto-failed and their staged objects deleted. Covers
# a user who closes the tab and never resumes. A week survives a weekend
# and a day off; the disk check and the open-job cap bound what an
# abandoned job can hold.
UPLOAD_TTL = timedelta(days=7)

# Cap on jobs per project waiting in or running through the worker. High
# enough for the SD cards of one field trip, sent one after another from the
# browser's upload line. The worker runs jobs in the order they arrive, so a
# full line delays the bulk uploads of other projects; live cameras keep
# their priority. Paused uploads do not count: they hold no worker time, can
# wait a week for a resume, and the disk check limits what they store.
MAX_CONCURRENT_JOBS_PER_PROJECT = 50

# A bulk import lands its full size on the local data disk (first in the
# staging bucket, then in raw-images) before the cold tier can drain it.
# Postgres, Redis, and MinIO share that one volume, so an import that does
# not fit would fill the disk and take the database down. Refuse such a job
# up front instead. The API container sees the same volume through its
# project-images mount, so free space there matches the disk MinIO writes to.
DATA_DISK_PROBE_PATH = "/app/project-images"
DISK_RESERVE_BYTES = int(
    float(os.environ.get("BULK_UPLOAD_DISK_RESERVE_GB", "5")) * (1024 ** 3)
)

# Soft cap on in-flight per-file uploads handled by this API process.
# The client uploads with concurrency 4, so a single legitimate user
# never hits the limit; the bound mostly defends against a user who
# opens several tabs or a bug that hammers the endpoint. Module-level
# semaphore so it's process-wide. Multiple uvicorn workers each get
# their own bucket, which is fine: this is a soft DoS guard, not a
# strict admission control.
_UPLOAD_CONCURRENCY = 8
_upload_semaphore = asyncio.Semaphore(_UPLOAD_CONCURRENCY)


class BulkUploadJobResponse(BaseModel):
    """One bulk-upload job row, as returned to the frontend."""
    # The number people call an upload by ("Upload 12"), 1, 2, 3 per project.
    number: int
    uuid: str
    project_id: int
    camera_id: Optional[int]
    camera_name: Optional[str]
    original_filename: str
    status: str
    total_files: int
    processed_files: int
    skipped_files: int
    error_message: Optional[str]
    manifest: Optional[Dict[str, Any]] = None
    time_offset_seconds: int = 0
    queue_position: Optional[int] = None
    started_at: Optional[str]
    process_started_at: Optional[str] = None
    finished_at: Optional[str]
    created_at: str
    created_by_email: Optional[str]
    # Where the upload's photos are today: the names of their sites, sorted.
    # Empty while it has no photos in the project.
    sites: List[str] = []
    # Some of its photos have no site (they show in Needs attention, unless
    # the upload named no camera).
    photos_without_site: bool = False


class CreateBulkUploadRequest(BaseModel):
    """
    Create an empty bulk-upload job. Files are uploaded separately.

    Exactly one of `device_id` / `site_id` selects the mode:

    - **device_id (Mode A):** the pre-flight matched a camera profile. The
      camera is resolved (and auto-created within this project if new), and
      each image's site + deployment are resolved from its own GPS, like FTPS.
    - **site_id (Mode B):** no profile matched, so the whole batch is pinned to
      one user-chosen site. `camera_id` names the camera of the project it
      came from. Without it the photos go to the placeholder camera of the
      site, which is no camera to the user.
    """
    folder_name: str = Field(min_length=1, max_length=255)
    device_id: Optional[str] = Field(default=None, max_length=50)
    site_id: Optional[int] = None
    camera_id: Optional[int] = None
    total_files: int = Field(ge=1, le=MAX_FILES_PER_JOB)
    # Sum of the byte sizes of the files about to be uploaded. Used to
    # refuse a job up front when it would not fit on the local data disk.
    total_bytes: int = Field(ge=0)
    # Free-form client-computed scan summary. Stored on the job and shown
    # back in the review UI. See the bulk-upload worker for the shape.
    manifest: Dict[str, Any] = Field(default_factory=dict)
    # Camera clock correction in seconds, added to every capture time. The
    # manifest's date_range must already include it. Bounded so a typo in
    # the year cannot move a batch centuries.
    time_offset_seconds: int = Field(
        default=0, ge=-MAX_TIME_OFFSET_SECONDS, le=MAX_TIME_OFFSET_SECONDS,
    )

    @model_validator(mode="after")
    def _exactly_one_target(self) -> "CreateBulkUploadRequest":
        if bool(self.device_id) == bool(self.site_id):
            raise ValueError(
                "Provide exactly one of device_id (profile mode) or site_id (manual mode)"
            )
        if self.camera_id is not None and not self.site_id:
            raise ValueError("camera_id only goes with site_id (manual mode)")
        return self


class ScanProfileEntry(BaseModel):
    """One sampled image's identifying EXIF, as read by the client scan."""
    make: Optional[str] = None
    model: Optional[str] = None
    serial: Optional[str] = None
    filename: str = ""


class ScanProfileRequest(BaseModel):
    """A representative sample of scanned images for the pre-flight profile hunt."""
    entries: List[ScanProfileEntry] = Field(default_factory=list)


class ScanProfileResponse(BaseModel):
    # "profile" = an EXIF profile matched and yielded one device_id (Mode A).
    # "manual" = no profile matched, the user must pick a site (Mode B).
    mode: str
    device_id: Optional[str] = None
    profile_name: Optional[str] = None
    # Whether that device_id is already a camera in this project. False means
    # the job will auto-create it.
    camera_registered: bool = False
    camera_id: Optional[int] = None
    # Set when the sample resolves more than one camera. The batch must be
    # split per camera (bulk attaches one camera per job).
    multiple_cameras: bool = False
    device_ids: List[str] = Field(default_factory=list)


class FinalizeRequest(BaseModel):
    # How many files this upload sends in total, as planned by the client.
    expected_files: int = Field(ge=1, le=MAX_FILES_PER_JOB)


class ScannedFile(BaseModel):
    """One file of the scanned folder: its path and naive camera clock time."""
    path: str
    captured_at: datetime


class CheckDuplicatesRequest(BaseModel):
    """
    Which scanned files are already in the project. Exactly one of
    `camera_id` (a registered camera) or `site_id` (the placeholder camera
    of that site, for an upload that names none) names the camera to compare
    with.
    """
    camera_id: Optional[int] = None
    site_id: Optional[int] = None
    files: List[ScannedFile] = Field(default_factory=list, max_length=MAX_FILES_PER_JOB)

    @model_validator(mode="after")
    def _exactly_one_target(self) -> "CheckDuplicatesRequest":
        if (self.camera_id is None) == (self.site_id is None):
            raise ValueError("Provide exactly one of camera_id or site_id")
        return self


class CheckDuplicatesResponse(BaseModel):
    # Paths of the scanned files to leave out of the upload.
    skip_paths: List[str]


def missing_files(expected: int, stored: int) -> int:
    """How many planned files are not in staging. Zero means complete."""
    return max(0, expected - stored)


def _staging_prefix(project_id: int, job_uuid: str) -> str:
    """MinIO key prefix that holds every file for one bulk-upload job."""
    return f"{project_id}/{job_uuid}/"


def _gb(num_bytes: int) -> str:
    """Format a byte count as a one-decimal GB string for user messages."""
    return f"{max(num_bytes, 0) / (1024 ** 3):.1f}"


def _check_disk_headroom(upload_bytes: int) -> None:
    """Refuse a bulk job that would not fit on the local data disk.

    The whole import sits on disk before the cold tier can move it off, so
    a job larger than the free space minus the safety reserve would fill
    the volume that Postgres and MinIO share. Fail early with a message
    that tells the user to split the upload instead of letting the disk
    fill and the server fall over.
    """
    # Probe the data-disk mount, falling back to the container root (same
    # disk on a single-VM deploy) so a missing mount cannot 500 every job.
    probe_path = DATA_DISK_PROBE_PATH if os.path.exists(DATA_DISK_PROBE_PATH) else "/"
    free = shutil.disk_usage(probe_path).free
    usable = free - DISK_RESERVE_BYTES
    if upload_bytes > usable:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail=(
                f"This upload is {_gb(upload_bytes)} GB but the server has only "
                f"{_gb(usable)} GB free right now "
                f"(a {_gb(DISK_RESERVE_BYTES)} GB safety reserve is kept aside). "
                "Please upload it in parts. Send about half now, wait until it "
                "finishes processing, then send the rest. Each finished part "
                "frees its space again."
            ),
        )


class PhotoTally(NamedTuple):
    """What an upload's photos in the project say about it."""
    # Photos the pipeline is done with, classified or failed.
    done: int = 0
    # The sites the photos are on today, by name, sorted.
    sites: List[str] = []
    # Some photos have no site.
    without_site: bool = False


NO_PHOTOS = PhotoTally()


async def _photo_tally(db: AsyncSession, job_ids: List[int]) -> Dict[int, PhotoTally]:
    """
    Progress and sites per bulk-upload job, read from its photos in one pass.

    The list is refreshed every 5 s while an upload is open and a project can
    hold 100,000 upload photos, so the photos are scanned once: grouped by
    upload and deployment, and only those few groups are joined to their
    site. A job without photos in the project is not in the result.
    """
    if not job_ids:
        return {}
    groups = (
        select(
            Image.bulk_upload_job_id.label("job_id"),
            Image.deployment_id.label("deployment_id"),
            func.count(Image.id)
            .filter(Image.status.in_(("classified", "failed")))
            .label("done"),
        )
        .where(Image.bulk_upload_job_id.in_(job_ids))
        .group_by(Image.bulk_upload_job_id, Image.deployment_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(groups.c.job_id, groups.c.done, Site.name)
            .outerjoin(Deployment, Deployment.id == groups.c.deployment_id)
            .outerjoin(Site, Site.id == Deployment.site_id)
        )
    ).all()
    tallies: Dict[int, PhotoTally] = {}
    for job_id, done, site_name in rows:
        tally = tallies.get(job_id, NO_PHOTOS)
        tallies[job_id] = PhotoTally(
            done=tally.done + done,
            sites=sorted({*tally.sites, site_name}) if site_name else tally.sites,
            without_site=tally.without_site or site_name is None,
        )
    return tallies


async def _finalise_done_jobs(
    db: AsyncSession, jobs: List[BulkUploadJob], tallies: Dict[int, PhotoTally]
) -> None:
    """Flip 'processing' jobs to 'done' once every queued image is finished."""
    finished_ids: List[int] = []
    for job in jobs:
        if job.status != "processing":
            continue
        processed = tallies.get(job.id, NO_PHOTOS).done
        if processed + job.skipped_files >= job.total_files:
            finished_ids.append(job.id)
    if not finished_ids:
        return
    now = datetime.now(timezone.utc)
    await db.execute(
        update(BulkUploadJob)
        .where(BulkUploadJob.id.in_(finished_ids))
        .values(status="done", finished_at=now)
    )
    await db.commit()
    for job in jobs:
        if job.id in finished_ids:
            job.status = "done"
            job.finished_at = now


def _delete_staging(staged_object_key: str) -> None:
    """Delete every staged file under a job's prefix."""
    if not staged_object_key:
        return
    storage = StorageClient()
    try:
        for key in storage.list_objects(BUCKET_BULK_UPLOAD_STAGING, staged_object_key):
            try:
                storage.delete_object(BUCKET_BULK_UPLOAD_STAGING, key)
            except Exception as exc:
                logger.warning(
                    "Failed to delete staged file",
                    key=key,
                    error=str(exc),
                )
    except Exception as exc:
        logger.warning(
            "Failed to clean staging",
            staged_object_key=staged_object_key,
            error=str(exc),
        )


async def _expire_orphan_jobs(db: AsyncSession, project_id: int) -> None:
    """
    Fail jobs still uploading past UPLOAD_TTL and clean their staging.
    """
    cutoff = datetime.now(timezone.utc) - UPLOAD_TTL
    orphans = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.status == "uploading",
                BulkUploadJob.created_at < cutoff,
            )
        )
    ).scalars().all()
    if not orphans:
        return
    now = datetime.now(timezone.utc)
    for job in orphans:
        _delete_staging(job.staged_object_key)
        job.status = "failed"
        job.error_message = f"Auto-cancelled after {UPLOAD_TTL.days} days waiting on upload"
        job.finished_at = now
    await db.commit()


async def next_upload_number(db: AsyncSession, project_id: int) -> int:
    """
    The number of a project's next upload: one more than its highest.

    Locks the project row until the caller commits, so two uploads created
    at the same moment cannot get the same number. A deleted upload's
    number is not given out again unless it was the highest.
    """
    await db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    highest = (
        await db.execute(
            select(func.max(BulkUploadJob.number)).where(BulkUploadJob.project_id == project_id)
        )
    ).scalar_one()
    return (highest or 0) + 1


async def _queue_positions(db: AsyncSession, project_id: int) -> Dict[int, int]:
    """
    Map of bulk_upload_job.id -> jobs-ahead-in-the-worker-queue, for
    jobs the worker has not finished yet. Position 0 means next to run.
    Only meaningful for status='processing'.
    """
    rows = (
        await db.execute(
            select(BulkUploadJob.id)
            .where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.status == "processing",
            )
            .order_by(BulkUploadJob.id.asc())
        )
    ).all()
    return {row[0]: idx for idx, row in enumerate(rows)}


def _job_to_response(
    job: BulkUploadJob,
    camera_name: Optional[str],
    created_by_email: Optional[str],
    tally: PhotoTally = NO_PHOTOS,
    queue_position: Optional[int] = None,
    *,
    include_file_log: bool = True,
) -> BulkUploadJobResponse:
    # file_log can run to MB at 20k files; the list endpoint polls
    # every 5 s and only needs the summary counts, never the per-file
    # detail. Strip it there. The CSV download endpoint reads
    # manifest.file_log straight off the row, so it doesn't depend on
    # this response shape.
    manifest = job.manifest
    if manifest is not None and not include_file_log and "file_log" in manifest:
        manifest = {k: v for k, v in manifest.items() if k != "file_log"}
    return BulkUploadJobResponse(
        number=job.number,
        uuid=job.uuid,
        project_id=job.project_id,
        camera_id=job.camera_id,
        camera_name=camera_name,
        original_filename=job.original_filename,
        status=job.status,
        total_files=job.total_files,
        processed_files=tally.done,
        skipped_files=job.skipped_files,
        error_message=job.error_message,
        manifest=manifest,
        time_offset_seconds=job.time_offset_seconds,
        queue_position=queue_position if job.status == "processing" else None,
        started_at=job.started_at.isoformat() if job.started_at else None,
        process_started_at=(
            job.process_started_at.isoformat() if job.process_started_at else None
        ),
        finished_at=job.finished_at.isoformat() if job.finished_at else None,
        created_at=job.created_at.isoformat() if job.created_at else "",
        created_by_email=created_by_email,
        sites=tally.sites,
        photos_without_site=tally.without_site,
    )


@router.post("/scan-profile", response_model=ScanProfileResponse)
async def scan_profile(
    project_id: int,
    body: ScanProfileRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Run the same camera-profile hunt as live ingestion against the EXIF the
    client read locally, to decide the upload mode before any byte is sent.

    Path-based profiles (INSTAR) cannot match here, a browser upload has no
    FTPS upload path, so only EXIF profiles resolve. Returns 'profile' mode
    with the device_id when one camera resolves, 'manual' mode (pick a site)
    when none does, and flags a multi-camera sample so the user splits it.
    """
    device_id_to_profile: Dict[str, Any] = {}
    for entry in body.entries:
        exif: Dict[str, Any] = {}
        if entry.make:
            exif["Make"] = entry.make
        if entry.model:
            exif["Model"] = entry.model
        if entry.serial:
            exif["SerialNumber"] = entry.serial
        try:
            profile = identify_camera_profile(
                exif=exif, filename=entry.filename, relative_path=""
            )
        except ValueError:
            continue
        if profile.is_path_based:
            continue
        device_id = profile.get_camera_id(exif, entry.filename)
        if device_id:
            device_id_to_profile[device_id] = profile

    if not device_id_to_profile:
        return ScanProfileResponse(mode="manual")

    device_ids = sorted(device_id_to_profile.keys())
    if len(device_ids) > 1:
        return ScanProfileResponse(
            mode="manual", multiple_cameras=True, device_ids=device_ids
        )

    device_id = device_ids[0]
    camera_id = (
        await db.execute(
            select(Camera.id).where(
                Camera.device_id == device_id,
                Camera.project_id == project_id,
                Camera.retired_at.is_(None),
            )
        )
    ).scalar_one_or_none()

    return ScanProfileResponse(
        mode="profile",
        device_id=device_id,
        profile_name=device_id_to_profile[device_id].name,
        camera_registered=camera_id is not None,
        camera_id=camera_id,
    )


@router.post("/check-duplicates", response_model=CheckDuplicatesResponse)
async def check_duplicates(
    project_id: int,
    body: CheckDuplicatesRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Return the scanned files that are already in the project, so the upload
    leaves them out. The rule is in shared/bulk_dedup.py. Times are naive
    camera clock values, compared as-is with Image.captured_at.

    A camera or site that has no bulk camera yet has no images, so nothing
    is skipped. The worker's byte-hash check stays as the safety net.
    """
    camera_id = (
        await db.execute(
            select(Camera.id).where(
                Camera.id == body.camera_id
                if body.camera_id is not None
                else Camera.device_id == synthetic_device_id(body.site_id),
                Camera.retired_at.is_(None),
                Camera.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if camera_id is None or not body.files:
        return CheckDuplicatesResponse(skip_paths=[])

    # Naive camera clock on both sides; drop a stray offset from the client.
    files = [(f.path, f.captured_at.replace(tzinfo=None)) for f in body.files]
    seconds = {captured_at for _path, captured_at in files}
    existing = (
        await db.execute(
            select(Image.filename, Image.captured_at).where(
                Image.camera_id == camera_id,
                Image.captured_at.in_(seconds),
            )
        )
    ).all()
    skip = files_already_present(files, [(name, at) for name, at in existing])
    return CheckDuplicatesResponse(skip_paths=[files[i][0] for i in skip])


def synthetic_device_id(site_id: int) -> str:
    """Device id of the placeholder camera of a site."""
    return f"bulk-cam-{site_id}"


async def _get_or_create_camera_by_device_id(
    db: AsyncSession, project_id: int, device_id: str, user: Optional[User] = None,
    placeholder: bool = False,
) -> Camera:
    """
    Return the project's camera for this device_id, creating it if needed.

    Unlike live FTPS ingestion (which rejects unknown device_ids because an
    incoming file has no project context), a bulk job already carries its
    project, so it is safe to auto-create the camera here. `user` only serves
    the refusal text when the device is live in another project.
    """
    # A retired camera does not count as registered, so an upload for its
    # device id registers it again, in whichever project the job belongs to.
    camera = (
        await db.execute(
            select(Camera).where(Camera.device_id == device_id, Camera.retired_at.is_(None))
        )
    ).scalar_one_or_none()
    if camera is not None:
        if camera.project_id != project_id:
            raise HTTPException(
                status_code=400,
                detail=await device_id_in_use_detail(db, camera, user, project_id),
            )
        return camera

    camera = Camera(
        device_id=device_id,
        project_id=project_id,
        status="inventory",
        config={},
        is_placeholder=placeholder,
    )
    db.add(camera)
    await db.flush()
    logger.info(
        "Auto-created camera for bulk upload",
        device_id=device_id,
        project_id=project_id,
        camera_id=camera.id,
    )
    return camera


async def _get_or_create_synthetic_camera(
    db: AsyncSession, project_id: int, site_id: int
) -> Camera:
    """
    Return the placeholder camera of a site, for an upload to a chosen site
    that names no camera. The device_id is `bulk-cam-{site_id}`: keying it on
    the site means one per site, reused on later uploads to the same site so
    re-imports never spawn more. Marked `is_placeholder`, so it is no camera
    to the user.
    """
    return await _get_or_create_camera_by_device_id(
        db, project_id, synthetic_device_id(site_id), placeholder=True
    )


async def _camera_for_site_upload(db: AsyncSession, project_id: int, camera_id: int) -> Camera:
    """
    The camera a person chose for an upload to a site. It must be a camera of
    the project that never sent anything itself: status `never_reported`, the
    same rule and the same two values as the camera list, so the form and the
    server offer and accept the same cameras.

    A camera that sends is found from its photos (Mode A) and never needs
    choosing. And the upload states where the camera stood for the days of the
    card, which would overrule what the GPS of a sending camera says.
    A retired camera reads `retired`, so it is refused by the same rule.
    """
    camera = (
        await db.execute(
            select(Camera).where(Camera.id == camera_id, Camera.project_id == project_id)
        )
    ).scalar_one_or_none()
    recency = await fetch_camera_recency(db, [camera_id])
    if (
        camera is None
        or camera.is_placeholder
        or camera_status(
            recency.last_report_arrival.get(camera_id),
            recency.last_image_arrival.get(camera_id),
            retired_at=camera.retired_at,
        ) != "never_reported"
    ):
        raise HTTPException(
            status_code=400,
            detail="Choose a camera of this project with no live signal",
        )
    return camera


async def _record(db: AsyncSession, user: User, action: str, job: BulkUploadJob, **details) -> None:
    """One line in the activity log about a bulk upload: its folder, its
    number on the uploads page, and what else the action says."""
    await record_activity(
        db, user, action, project_id=job.project_id, target=job.original_filename,
        details={"upload": job.number, **details},
    )


@router.post("/jobs", status_code=status.HTTP_201_CREATED, response_model=BulkUploadJobResponse)
async def create_bulk_upload_job(
    project_id: int,
    body: CreateBulkUploadRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Create an empty bulk-upload job. The frontend has already scanned the
    folder, run the pre-flight profile check, and computed the manifest.
    Exactly one of device_id (Mode A) / site_id (Mode B) is set; see
    CreateBulkUploadRequest. Files are then uploaded one at a time to
    /jobs/{uuid}/files and finished with /jobs/{uuid}/finalize.
    """
    # Soft cap on jobs in the worker, so one project cannot fill the queue.
    in_worker = (
        await db.execute(
            select(func.count(BulkUploadJob.id)).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.status == "processing",
            )
        )
    ).scalar_one()
    if in_worker >= MAX_CONCURRENT_JOBS_PER_PROJECT:
        raise HTTPException(
            status_code=429,
            detail=(
                f"This project already has {in_worker} bulk uploads being analysed "
                f"(limit {MAX_CONCURRENT_JOBS_PER_PROJECT}). Wait for one to finish "
                "before starting another."
            ),
        )

    # Refuse the job if the import would not fit on the local data disk.
    _check_disk_headroom(body.total_bytes)

    # Resolve the target camera. Mode A uses the profile-matched device_id (auto
    # -created if new); Mode B pins the site and uses the chosen camera, or the
    # placeholder camera of the site when none was chosen.
    manifest = dict(body.manifest or {})
    if body.device_id:
        camera = await _get_or_create_camera_by_device_id(
            db, project_id, body.device_id, user
        )
    else:
        site_id = (
            await db.execute(
                select(Site.id).where(
                    Site.id == body.site_id,
                    Site.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if site_id is None:
            raise HTTPException(
                status_code=400,
                detail="Site does not belong to this project",
            )
        camera = (
            await _camera_for_site_upload(db, project_id, body.camera_id)
            if body.camera_id is not None
            else await _get_or_create_synthetic_camera(db, project_id, body.site_id)
        )
        # The chosen site rides along in the manifest so the worker can pin the
        # batch to it after the queue hop, without a dedicated column.
        manifest["site_id"] = body.site_id

    job_uuid = str(uuid.uuid4())
    safe_folder_name = safe_basename(body.folder_name) or "upload"

    job = BulkUploadJob(
        uuid=job_uuid,
        project_id=project_id,
        number=await next_upload_number(db, project_id),
        created_by_user_id=user.id,
        camera_id=camera.id,
        original_filename=safe_folder_name,
        staged_object_key=_staging_prefix(project_id, job_uuid),
        status="uploading",
        total_files=body.total_files,
        manifest=manifest or None,
        time_offset_seconds=body.time_offset_seconds,
    )
    db.add(job)
    await _record(db, user, "upload.create", job, camera=camera.device_id, files=body.total_files)
    await db.commit()
    await db.refresh(job)

    logger.info(
        "Created bulk upload job",
        job_uuid=job_uuid,
        project_id=project_id,
        camera_id=camera.id,
        total_files=body.total_files,
        time_offset_seconds=body.time_offset_seconds,
        user_id=user.id,
    )

    return _job_to_response(
        job,
        camera_name=shown_name_of(camera),
        created_by_email=user.email,
    )


@router.post("/jobs/{job_uuid}/files", status_code=status.HTTP_201_CREATED)
async def upload_bulk_file(
    project_id: int,
    job_uuid: str,
    index: int,
    file: UploadFile = File(...),
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Upload one file into a job's staging prefix. The client passes its
    own ordering index so retries write to the same MinIO key
    (idempotent for resume). Module-level semaphore caps the number
    of concurrent uploads handled by this API process so one user
    cannot pin MinIO with hundreds of parallel writes.
    """
    async with _upload_semaphore:
        return await _upload_bulk_file_inner(
            project_id, job_uuid, index, file, user, db,
        )


async def _upload_bulk_file_inner(
    project_id: int,
    job_uuid: str,
    index: int,
    file: UploadFile,
    user: User,
    db: AsyncSession,
):
    if index < 0 or index >= MAX_FILES_PER_JOB:
        raise HTTPException(status_code=400, detail="File index out of range")

    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")
    if job.status != "uploading":
        raise HTTPException(
            status_code=400,
            detail=f"Job is in status '{job.status}', cannot accept more files",
        )

    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    if not file.filename.lower().endswith(BULK_IMAGE_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail="Only JPEG images are supported",
        )
    # Content-type is set by the browser; tolerate octet-stream fallback
    # (Firefox does this for some drag-drop paths) when the extension
    # already vouched for the type.
    if file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES:
        if file.content_type != "application/octet-stream":
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported content type {file.content_type}",
            )

    body = await file.read()
    if len(body) == 0:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(body) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB cap",
        )

    safe_name = safe_basename(file.filename)
    object_key = f"{_staging_prefix(project_id, job_uuid)}{index:06d}_{safe_name}"

    storage = StorageClient()
    storage.upload_fileobj(io.BytesIO(body), BUCKET_BULK_UPLOAD_STAGING, object_key)

    return {"object_key": object_key, "size": len(body)}


@router.post("/jobs/{job_uuid}/finalize", response_model=BulkUploadJobResponse)
async def finalize_bulk_upload(
    project_id: int,
    job_uuid: str,
    body: FinalizeRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Mark a job as finished uploading and hand it to the worker.

    Refuses with 409 while fewer files are stored than the client planned
    to send, so an upload that lost files is never processed incomplete.
    The job stays 'uploading' and can be resumed.
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")
    if job.status != "uploading":
        raise HTTPException(
            status_code=400,
            detail=f"Job is in status '{job.status}', cannot finalize",
        )
    if job.camera_id is None:
        raise HTTPException(
            status_code=400,
            detail="Job has no target camera",
        )
    stored = len(StorageClient().list_objects(BUCKET_BULK_UPLOAD_STAGING, job.staged_object_key))
    missing = missing_files(body.expected_files, stored)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{missing} of {body.expected_files} files are not uploaded yet. Resume the upload to send them.",
        )

    job.total_files = body.expected_files
    job.status = "processing"
    job.started_at = datetime.now(timezone.utc)
    await _record(db, user, "upload.finalize", job, files=job.total_files)
    await db.commit()
    await db.refresh(job)

    queue = RedisQueue(QUEUE_BULK_UPLOAD_JOB_PROCESS)
    queue.publish({"job_uuid": job_uuid})

    camera_name = (
        await db.execute(select(shown_name).where(Camera.id == job.camera_id))
    ).scalar_one_or_none()

    logger.info(
        "Bulk upload finalized",
        job_uuid=job_uuid,
        camera_id=job.camera_id,
        total_files=job.total_files,
        user_id=user.id,
    )
    return _job_to_response(
        job,
        camera_name=camera_name,
        created_by_email=user.email,
    )


@router.post("/jobs/{job_uuid}/cancel", response_model=BulkUploadJobResponse)
async def cancel_bulk_upload(
    project_id: int,
    job_uuid: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Stop a bulk upload. Allowed while uploading and while processing. Marks the job 'cancelled' and clears staging;
    the bulk worker stops its loop and the detection/classification workers skip
    the job's remaining images. Images already imported are kept (use the
    delete-images endpoint to remove them).
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")
    if job.status not in ("uploading", "processing"):
        raise HTTPException(
            status_code=400,
            detail=f"Job is in status '{job.status}', cannot stop",
        )

    # Safe in both phases: pre-processing has no worker touching staging, and a
    # processing job's worker tolerates a missing staged object (per-file skip).
    _delete_staging(job.staged_object_key)

    job.status = "cancelled"
    job.error_message = None
    job.finished_at = datetime.now(timezone.utc)
    await _record(db, user, "upload.cancel", job)
    await db.commit()
    await db.refresh(job)

    camera_name = None
    if job.camera_id:
        camera_name = (
            await db.execute(select(shown_name).where(Camera.id == job.camera_id))
        ).scalar_one_or_none()

    return _job_to_response(
        job,
        camera_name=camera_name,
        created_by_email=user.email,
    )


@router.delete("/jobs/{job_uuid}/images")
async def delete_bulk_upload_images(
    project_id: int,
    job_uuid: str,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Delete every image imported by this job, with its detections,
    classifications, and stored files. The cleanup action offered on a stopped
    job. The job row itself stays; discard it separately. Only meaningful while
    the job exists, since discarding the job unlinks its images.
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")

    image_ids = [
        row[0]
        for row in (
            await db.execute(
                select(Image.id).where(Image.bulk_upload_job_id == job.id)
            )
        ).all()
    ]
    if image_ids:
        # Saved by the commit inside delete_images_by_ids.
        await _record(db, user, "upload.photos_delete", job, count=len(image_ids))
    deleted, files, _emptied_sites = await delete_images_by_ids(db, image_ids)
    background_tasks.add_task(delete_image_files, files)
    logger.info("Deleted bulk upload images", job_uuid=job_uuid, deleted=deleted, user_id=user.id)
    return {"deleted": deleted}


@router.delete("/jobs/{job_uuid}", status_code=status.HTTP_204_NO_CONTENT)
async def discard_bulk_upload_job(
    project_id: int,
    job_uuid: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Remove a bulk-upload job from the list. Cleans staging while it is
    still uploading. Refuses while the worker is mid-pipeline so
    we don't leak half-deleted state.
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")
    if job.status == "processing":
        raise HTTPException(
            status_code=400,
            detail="Cannot discard a job that is currently processing",
        )

    if job.status == "uploading":
        _delete_staging(job.staged_object_key)

    await db.delete(job)
    await _record(db, user, "upload.discard", job)
    await db.commit()
    logger.info(
        "Discarded bulk upload job",
        job_uuid=job_uuid,
        prior_status=job.status,
        user_id=user.id,
    )


@router.get("/jobs", response_model=List[BulkUploadJobResponse])
async def list_bulk_upload_jobs(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """List bulk-upload jobs for this project, most recent first."""
    await _expire_orphan_jobs(db, project_id)
    rows = (
        await db.execute(
            select(BulkUploadJob, shown_name, User.email)
            .outerjoin(Camera, BulkUploadJob.camera_id == Camera.id)
            .join(User, BulkUploadJob.created_by_user_id == User.id)
            .where(BulkUploadJob.project_id == project_id)
            .order_by(BulkUploadJob.created_at.desc())
            .limit(100)
        )
    ).all()
    jobs = [job for job, _, _ in rows]
    tallies = await _photo_tally(db, [j.id for j in jobs])
    await _finalise_done_jobs(db, jobs, tallies)
    positions = await _queue_positions(db, project_id)
    return [
        _job_to_response(
            job,
            camera_name=cam_name,
            created_by_email=email,
            tally=tallies.get(job.id, NO_PHOTOS),
            queue_position=positions.get(job.id),
            # The list endpoint polls every 5 s and only needs the
            # summary. Per-file detail can run to MB at 20k-image
            # jobs and is only used by the CSV download.
            include_file_log=False,
        )
        for job, cam_name, email in rows
    ]


@router.get("/jobs/{job_uuid}/uploaded-indexes")
async def get_uploaded_indexes(
    project_id: int,
    job_uuid: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Return the list of file indexes already in the job's staging
    prefix. The client uses this on resume to skip files that landed
    before the previous tab closed.
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")
    if job.status != "uploading":
        raise HTTPException(
            status_code=400,
            detail=f"Job is in status '{job.status}', cannot list staged uploads",
        )
    if not job.staged_object_key or not job.staged_object_key.endswith("/"):
        # Legacy single-zip job, has no per-file indexes by design.
        return {"indexes": []}

    storage = StorageClient()
    indexes: List[int] = []
    for key in storage.list_objects(BUCKET_BULK_UPLOAD_STAGING, job.staged_object_key):
        tail = key.rsplit("/", 1)[-1]
        prefix = tail.split("_", 1)[0] if "_" in tail else tail
        try:
            indexes.append(int(prefix))
        except ValueError:
            continue
    indexes.sort()
    return {"indexes": indexes}


@router.get("/jobs/{job_uuid}/log.csv")
async def get_bulk_upload_log(
    project_id: int,
    job_uuid: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Stream a per-file CSV log of what happened to every file in this
    job. One row per source file, columns filename, outcome, reason,
    image_uuid, existing_uuid. Built from the manifest.file_log the
    worker writes at the end of processing; empty rows result when
    the job is still running or never finished.
    """
    job = (
        await db.execute(
            select(BulkUploadJob).where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk upload job not found")

    columns = ["filename", "outcome", "reason", "image_uuid", "existing_uuid"]
    manifest = job.manifest or {}
    rows = [
        [entry.get(column, "") for column in columns]
        for entry in manifest.get("file_log") or []
    ]

    def stream() -> Any:
        buf = io.StringIO()
        writer = SafeCsvWriter(buf)
        for row in [columns, *rows]:
            writer.writerow(row)
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    download_name = f"bulk-upload-{job_uuid[:8]}.csv"
    return StreamingResponse(
        stream(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )


@router.get("/jobs/{job_uuid}", response_model=BulkUploadJobResponse)
async def get_bulk_upload_job(
    project_id: int,
    job_uuid: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Single job, used by the frontend for live progress polling."""
    row = (
        await db.execute(
            select(BulkUploadJob, shown_name, User.email)
            .outerjoin(Camera, BulkUploadJob.camera_id == Camera.id)
            .join(User, BulkUploadJob.created_by_user_id == User.id)
            .where(
                BulkUploadJob.project_id == project_id,
                BulkUploadJob.uuid == job_uuid,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bulk upload job not found",
        )
    job, cam_name, email = row
    tallies = await _photo_tally(db, [job.id])
    await _finalise_done_jobs(db, [job], tallies)
    positions = await _queue_positions(db, project_id)
    return _job_to_response(
        job,
        camera_name=cam_name,
        created_by_email=email,
        tally=tallies.get(job.id, NO_PHOTOS),
        queue_position=positions.get(job.id),
    )
