"""
Admin endpoints for image management (hide, unhide, delete, download).

Allows project admins to manage images: hide from analysis, restore hidden images,
permanently delete images and their associated data, or download them as a zip.
"""
from typing import Iterator, List, Optional, Tuple
from datetime import datetime, timedelta, timezone
import asyncio
import json
import os
import re
import secrets
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc, asc, update, delete as sql_delete, cast, Float
from sqlalchemy.orm import selectinload
from pydantic import BaseModel

from shared.models import User, Image, Camera, Detection, Classification, Project, HumanObservation, Deployment, Site, BulkUploadJob
from shared.database import AsyncSessionLocal, get_async_session
from shared.storage import StorageClient, StorageObjectNotFound, BUCKET_RAW_IMAGES, BUCKET_CROPS, BUCKET_THUMBNAILS
from shared.privacy import replace_with_placeholder, shown_categories
from shared.logger import get_logger
from shared.classification_threshold import classification_passes_threshold
from auth.users import current_verified_user
from auth.permissions import can_admin_project
from routers.images import blur_regions_for_images, needs_full_blur, removed_suffix
from utils.deployment_edits import rebuild, site_is_used
from utils.site_scope import image_site_filter
from utils.image_processing import apply_privacy_blur, blur_whole_image
from utils.redis_client import redis_client
from utils.server_time import get_server_timezone
from utils.zip_stream import ZipMember, stream_zip

# A zip holds at most this many photos, the same number as one bulk upload.
# The zip is written while it is sent, so memory is not what limits it. A
# dropped connection means starting over, and the queries below pass the ids
# as parameters, of which the database driver takes 32,767.
DOWNLOAD_MAX_IMAGES = 20000

# How long a download ticket can wait to be used, see create_download_ticket.
# Long enough to read the confirmation window before clicking Download.
DOWNLOAD_TICKET_SECONDS = 600

# How many photos of a selection are weighed to estimate the size of its zip.
DOWNLOAD_SIZE_SAMPLE = 20

# Cap per delete request so one request always finishes inside nginx's 60 s
# proxy window (the MinIO object deletes dominate, ~30 ms per image, so 500
# is ~15 s). The curation UI loops requests until everything is gone; a
# 2,174-image delete measured 68 s uncapped and 504'd while the server
# finished anyway, telling the user it failed.
BULK_DELETE_MAX_IMAGES = 500

router = APIRouter(prefix="/api/admin/images", tags=["image-admin"])
logger = get_logger("api.image_admin")


async def rebuild_after_delete(
    db: AsyncSession, camera_ids: set[int]
) -> List["EmptiedSite"]:
    """
    Rebuild the deployments of the cameras whose photos were just deleted. A
    deployment that lost all its photos goes, unless a statement placed the
    camera there: a person's word stands without photos. Returns the sites
    that are now without deployments and statements, so the curation UI can
    offer to delete them; the site rows themselves are never touched here,
    they hold user data (name, tags, notes).
    """
    if not camera_ids:
        return []

    # The session runs autoflush=False, so image rows the caller removed with
    # db.delete() are still pending here. Without this flush the rebuild sees
    # them all.
    await db.flush()
    site_ids = set((
        await db.execute(
            select(Deployment.site_id).where(
                Deployment.camera_id.in_(camera_ids), Deployment.site_id.isnot(None),
            )
        )
    ).scalars().all())
    await rebuild(db, camera_ids)

    emptied = []
    for site_id in sorted(site_ids):
        if not await site_is_used(db, site_id):
            name = (await db.execute(select(Site.name).where(Site.id == site_id))).scalar_one()
            emptied.append(EmptiedSite(id=site_id, name=name))
    return emptied


class AdminImageListItemResponse(BaseModel):
    uuid: str
    filename: str
    camera_id: int
    camera_name: str
    site_name: Optional[str] = None  # place the image was taken, via its deployment
    captured_at: str
    status: str
    detection_count: int
    top_species: Optional[str] = None
    max_confidence: Optional[float] = None
    thumbnail_url: Optional[str] = None
    detections: list = []
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    is_verified: bool = False
    is_hidden: bool = False
    observed_species: list = []

    class Config:
        from_attributes = True


class AdminPaginatedImagesResponse(BaseModel):
    items: List[AdminImageListItemResponse]
    total: int
    page: int
    limit: int
    pages: int


class AdminImageFilterParams(BaseModel):
    """
    Filter parameters mirroring the curation list endpoint. Used by the
    bulk actions to operate on "every image matching these filters",
    not just a hand-picked uuid list.
    """
    camera_id: Optional[int] = None
    site_id: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    species: Optional[str] = None
    verified: Optional[str] = None
    hidden: Optional[str] = None
    search: Optional[str] = None
    tags: Optional[str] = None
    liked: Optional[str] = None
    needs_review: Optional[str] = None
    # Image source: 'live' (FTPS) or 'bulk' (bulk upload).
    origin: Optional[str] = None
    # Scope to one bulk-upload job (its uuid). Used by the "Review in curation"
    # link so a wrong import can be reviewed and deleted on its own.
    bulk_upload_job: Optional[str] = None
    min_detection_confidence: Optional[float] = None
    max_detection_confidence: Optional[float] = None
    min_classification_confidence: Optional[float] = None
    max_classification_confidence: Optional[float] = None


class BulkImageActionRequest(BaseModel):
    """
    Bulk action target. Provide exactly one of:
    - `image_uuids`: explicit uuid list (per-page selection).
    - `filters`: every image matching these filters (select-all-matching).
    """
    image_uuids: Optional[List[str]] = None
    filters: Optional[AdminImageFilterParams] = None
    # Delete only: replace the photo files with the privacy placeholder and
    # keep the rows (see shared/privacy.py), instead of deleting everything.
    keep_records: bool = False


class EmptiedSite(BaseModel):
    """A site a delete left without deployments, offered for deletion in the UI."""
    id: int
    name: str


class BulkImageActionResponse(BaseModel):
    success_count: int
    failed_count: int
    errors: List[str] = []
    # Only the delete endpoint fills this; hide and unhide never empty a site.
    emptied_sites: List[EmptiedSite] = []


async def _build_filter_clauses(
    db: AsyncSession,
    project_id: int,
    *,
    camera_id: Optional[int] = None,
    site_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    species: Optional[str] = None,
    verified: Optional[str] = None,
    hidden: Optional[str] = None,
    search: Optional[str] = None,
    tags: Optional[str] = None,
    liked: Optional[str] = None,
    needs_review: Optional[str] = None,
    origin: Optional[str] = None,
    bulk_upload_job: Optional[str] = None,
    min_detection_confidence: Optional[float] = None,
    max_detection_confidence: Optional[float] = None,
    min_classification_confidence: Optional[float] = None,
    max_classification_confidence: Optional[float] = None,
) -> list:
    """Build the SQLAlchemy filter clauses for curation list and bulk actions."""
    filters = [
        Camera.project_id == project_id,
        Image.status == "classified",
    ]

    # Image source: 'live' (FTPS) or 'bulk' (bulk upload).
    if origin:
        filters.append(Image.origin == origin)

    # Scope to a single bulk-upload job by its uuid. Scalar subquery so the same
    # clause serves both the list and the select-all-matching bulk delete; the
    # project_id clause above already keeps a foreign uuid from matching.
    if bulk_upload_job:
        filters.append(
            Image.bulk_upload_job_id
            == select(BulkUploadJob.id)
            .where(BulkUploadJob.uuid == bulk_upload_job)
            .scalar_subquery()
        )

    if camera_id is not None:
        filters.append(Image.camera_id == camera_id)

    # Photos at these sites, or without a site ("none"), as on the Images
    # page. A project admin has no site restriction, hence None.
    site_clause = image_site_filter(None, site_id)
    if site_clause is not None:
        filters.append(site_clause)

    if hidden is not None:
        if hidden.lower() == "true":
            filters.append(Image.is_hidden == True)
        elif hidden.lower() == "false":
            filters.append(Image.is_hidden == False)

    if verified is not None:
        if verified.lower() == "true":
            filters.append(Image.is_verified == True)
        elif verified.lower() == "false":
            filters.append(Image.is_verified == False)

    if liked is not None:
        if liked.lower() == "true":
            filters.append(Image.is_liked == True)
        elif liked.lower() == "false":
            filters.append(Image.is_liked == False)

    if needs_review is not None:
        if needs_review.lower() == "true":
            filters.append(Image.needs_review == True)
        elif needs_review.lower() == "false":
            filters.append(Image.needs_review == False)

    if start_date:
        try:
            start_dt = datetime.fromisoformat(start_date)
            filters.append(Image.captured_at >= start_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format")

    if end_date:
        try:
            # A date-only input includes the entire end day; see images.py
            # for the rationale. Datetime input is taken literally.
            if len(end_date) == 10:
                end_dt = datetime.fromisoformat(end_date) + timedelta(days=1)
                filters.append(Image.captured_at < end_dt)
            else:
                end_dt = datetime.fromisoformat(end_date)
                filters.append(Image.captured_at <= end_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format")

    if search:
        filters.append(Image.filename.ilike(f"%{search}%"))

    if tags:
        from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TEXT as PG_TEXT
        tag_list = [t.strip().lower() for t in tags.split(',') if t.strip()]
        if tag_list:
            # Tags describe the place, so they live on the Site. An image matches
            # when its deployment's site carries any of the given tags.
            filters.append(
                Image.deployment_id.in_(
                    select(Deployment.id)
                    .join(Site, Deployment.site_id == Site.id)
                    .where(
                        Site.tags.isnot(None),
                        cast(Site.tags, JSONB).has_any(cast(tag_list, ARRAY(PG_TEXT))),
                    )
                )
            )

    if species:
        species_list = [s.strip() for s in species.split(',') if s.strip()]
        if species_list:
            filters.append(
                or_(
                    Image.id.in_(
                        select(Detection.image_id)
                        .join(Classification)
                        .where(Classification.species.in_(species_list))
                        .distinct()
                    ),
                    # person and vehicle are detector categories with no
                    # classification row. The species dropdown offers them,
                    # and the Images page matches them the same way: at or
                    # above the project threshold, so a sub-threshold box
                    # cannot pull a photo into a bulk action.
                    Image.id.in_(
                        select(Detection.image_id)
                        .join(Image, Detection.image_id == Image.id)
                        .join(Camera, Image.camera_id == Camera.id)
                        .join(Project, Camera.project_id == Project.id)
                        .where(
                            Detection.category.in_(species_list),
                            Detection.confidence >= Project.detection_threshold,
                        )
                        .distinct()
                    ),
                    Image.id.in_(
                        select(HumanObservation.image_id)
                        .where(HumanObservation.species.in_(species_list))
                        .distinct()
                    ),
                )
            )

    # Confidence-range filter mirrors the same shape as in images.py:
    # restrict to AI predictions, exclude verified images once narrowed.
    det_active = (
        min_detection_confidence is not None
        or max_detection_confidence is not None
    )
    cls_active = (
        min_classification_confidence is not None
        or max_classification_confidence is not None
    )
    if det_active or cls_active:
        filters.append(Image.is_verified == False)

        animal_match = (
            select(Detection.image_id)
            .join(Classification, Classification.detection_id == Detection.id)
            .join(Image, Detection.image_id == Image.id)
            .join(Camera, Image.camera_id == Camera.id)
            .join(Project, Camera.project_id == Project.id)
            .where(
                Detection.category == "animal",
                Detection.confidence >= Project.detection_threshold,
                classification_passes_threshold(),
            )
        )
        if min_detection_confidence is not None:
            animal_match = animal_match.where(
                Detection.confidence >= min_detection_confidence
            )
        if max_detection_confidence is not None:
            animal_match = animal_match.where(
                Detection.confidence <= max_detection_confidence
            )
        if min_classification_confidence is not None:
            animal_match = animal_match.where(
                Classification.confidence >= min_classification_confidence
            )
        if max_classification_confidence is not None:
            animal_match = animal_match.where(
                Classification.confidence <= max_classification_confidence
            )

        if cls_active:
            filters.append(Image.id.in_(animal_match))
        else:
            pv_match = (
                select(Detection.image_id)
                .join(Image, Detection.image_id == Image.id)
                .join(Camera, Image.camera_id == Camera.id)
                .join(Project, Camera.project_id == Project.id)
                .where(
                    Detection.category.in_(["person", "vehicle"]),
                    Detection.confidence >= Project.detection_threshold,
                )
            )
            if min_detection_confidence is not None:
                pv_match = pv_match.where(
                    Detection.confidence >= min_detection_confidence
                )
            if max_detection_confidence is not None:
                pv_match = pv_match.where(
                    Detection.confidence <= max_detection_confidence
                )
            filters.append(
                or_(Image.id.in_(animal_match), Image.id.in_(pv_match))
            )

    return filters


async def _resolve_target_image_ids(
    db: AsyncSession,
    project_id: int,
    body: BulkImageActionRequest,
    *,
    classified_only: bool = False,
    limit: Optional[int] = None,
) -> Tuple[List[int], List[str], List[str]]:
    """
    Resolve a BulkImageActionRequest to a concrete set of image rows.

    `limit` stops reading there, for a caller that refuses a larger selection
    anyway and must not load a whole project to find that out.

    Returns (image_ids, valid_uuids, errors). `errors` lists uuids that
    were sent explicitly but did not match the project. For the filter
    path, errors is always empty.

    `classified_only` matches the filter path's own `status == "classified"`
    clause on the uuid path as well. Off by default: hide, unhide and delete
    must keep working on a pending or failed image, that is how a stuck import
    gets cleaned up. The download turns it on, see bulk_download_images.
    """
    if body.image_uuids is None and body.filters is None:
        raise HTTPException(
            status_code=400,
            detail="Provide either image_uuids or filters",
        )
    if body.image_uuids is not None and body.filters is not None:
        raise HTTPException(
            status_code=400,
            detail="Provide either image_uuids or filters, not both",
        )

    if body.image_uuids is not None:
        if not body.image_uuids:
            return [], [], []
        uuid_clauses = [
            Image.uuid.in_(body.image_uuids),
            Camera.project_id == project_id,
        ]
        if classified_only:
            uuid_clauses.append(Image.status == "classified")
        result = await db.execute(
            select(Image.id, Image.uuid)
            .join(Camera, Image.camera_id == Camera.id)
            .where(*uuid_clauses)
            .limit(limit)
        )
        rows = result.all()
        valid_uuids = {row.uuid for row in rows}
        image_ids = [row.id for row in rows]
        errors = [
            f"Image {uuid} not found in project"
            for uuid in body.image_uuids
            if uuid not in valid_uuids
        ]
        return image_ids, list(valid_uuids), errors

    # Filter-based selection.
    clauses = await _build_filter_clauses(
        db,
        project_id,
        **body.filters.model_dump(),
    )
    result = await db.execute(
        select(Image.id, Image.uuid)
        .join(Camera, Image.camera_id == Camera.id)
        .where(and_(*clauses))
        .limit(limit)
    )
    rows = result.all()
    return [row.id for row in rows], [row.uuid for row in rows], []


@router.get(
    "",
    response_model=AdminPaginatedImagesResponse,
)
async def list_all_images(
    project_id: int = Query(..., description="Project ID (required)"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    camera_id: Optional[int] = None,
    site_id: Optional[str] = Query(None, description="Comma-separated site IDs; 'none' for photos without a site"),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    species: Optional[str] = None,
    verified: Optional[str] = Query(None),
    hidden: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    tags: Optional[str] = Query(None, description="Comma-separated site tags"),
    liked: Optional[str] = Query(None),
    needs_review: Optional[str] = Query(None),
    origin: Optional[str] = Query(None),
    bulk_upload_job: Optional[str] = Query(None),
    min_detection_confidence: Optional[float] = Query(None, ge=0, le=1),
    max_detection_confidence: Optional[float] = Query(None, ge=0, le=1),
    min_classification_confidence: Optional[float] = Query(None, ge=0, le=1),
    max_classification_confidence: Optional[float] = Query(None, ge=0, le=1),
    sort_by: Optional[str] = Query("captured_at"),
    sort_dir: Optional[str] = Query("desc"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """List all images (including hidden) for admin management."""
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project admin access required",
        )

    filters = await _build_filter_clauses(
        db,
        project_id,
        camera_id=camera_id,
        site_id=site_id,
        start_date=start_date,
        end_date=end_date,
        species=species,
        verified=verified,
        hidden=hidden,
        search=search,
        tags=tags,
        liked=liked,
        needs_review=needs_review,
        origin=origin,
        bulk_upload_job=bulk_upload_job,
        min_detection_confidence=min_detection_confidence,
        max_detection_confidence=max_detection_confidence,
        min_classification_confidence=min_classification_confidence,
        max_classification_confidence=max_classification_confidence,
    )

    # Count query
    count_query = (
        select(func.count(Image.id))
        .join(Camera, Image.camera_id == Camera.id)
        .where(and_(*filters))
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar_one()

    # Sorting
    sort_column_map = {
        "captured_at": Image.captured_at,
        "filename": Image.filename,
        "camera_name": Camera.device_id,
    }
    sort_col = sort_column_map.get(sort_by, Image.captured_at)
    order = desc(sort_col) if sort_dir == "desc" else asc(sort_col)

    # Data query
    offset = (page - 1) * limit
    data_query = (
        select(Image, Camera.device_id.label("camera_name"))
        .join(Camera, Image.camera_id == Camera.id)
        .where(and_(*filters))
        .order_by(order)
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(data_query)
    rows = result.all()

    # Get image IDs for batch detection queries
    image_ids = [row.Image.id for row in rows]

    # Batch site names for the page's deployments, so the table can show place.
    site_name_by_deployment: dict = {}
    deployment_ids = {row.Image.deployment_id for row in rows if row.Image.deployment_id}
    if deployment_ids:
        site_rows = await db.execute(
            select(Deployment.id, Site.name)
            .join(Site, Deployment.site_id == Site.id)
            .where(Deployment.id.in_(deployment_ids))
        )
        site_name_by_deployment = {dep_id: name for dep_id, name in site_rows.all()}

    # Batch query: detection counts and top species per image
    detection_info = {}
    if image_ids:
        det_query = (
            select(
                Detection.image_id,
                func.count(Detection.id).label('det_count'),
            )
            .where(Detection.image_id.in_(image_ids))
            .group_by(Detection.image_id)
        )
        det_result = await db.execute(det_query)
        for row in det_result.all():
            detection_info[row.image_id] = row.det_count

        # Top species per image (from classifications)
        species_query = (
            select(
                Detection.image_id,
                Classification.species,
                Classification.confidence,
            )
            .join(Classification)
            .where(Detection.image_id.in_(image_ids))
            .order_by(Classification.confidence.desc())
        )
        species_result = await db.execute(species_query)
        top_species_map = {}
        top_confidence_map = {}
        for row in species_result.all():
            if row.image_id not in top_species_map:
                top_species_map[row.image_id] = row.species
                top_confidence_map[row.image_id] = row.confidence

    # Build response
    from shared.config import get_settings
    settings = get_settings()

    items = []
    for row in rows:
        image = row.Image
        camera_name = row.camera_name

        thumbnail_url = None
        if image.storage_path:
            thumbnail_url = f"/api/images/{image.uuid}/thumbnail{removed_suffix(image)}"

        items.append(AdminImageListItemResponse(
            uuid=image.uuid,
            filename=image.filename,
            camera_id=image.camera_id,
            camera_name=camera_name,
            site_name=site_name_by_deployment.get(image.deployment_id),
            captured_at=image.captured_at.isoformat() if image.captured_at else "",
            status=image.status,
            detection_count=detection_info.get(image.id, 0),
            top_species=top_species_map.get(image.id) if image_ids else None,
            max_confidence=top_confidence_map.get(image.id) if image_ids else None,
            thumbnail_url=thumbnail_url,
            is_verified=image.is_verified,
            is_hidden=image.is_hidden,
        ))

    pages = (total + limit - 1) // limit if total > 0 else 1

    return AdminPaginatedImagesResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        pages=pages,
    )


@router.post(
    "/hide",
    response_model=BulkImageActionResponse,
)
async def bulk_hide_images(
    body: BulkImageActionRequest,
    project_id: int = Query(..., description="Project ID"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """Bulk hide images from analysis."""
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(status_code=403, detail="Project admin access required")

    _, valid_uuids, errors = await _resolve_target_image_ids(db, project_id, body)
    requested_count = (
        len(body.image_uuids) if body.image_uuids is not None else len(valid_uuids)
    )

    if valid_uuids:
        # No deployment pruning here, on purpose. Hide must be reversible,
        # and pruning a deployment sets its images' deployment_id to NULL
        # (FK), which unhide cannot restore. Pruning happens on delete only.
        await db.execute(
            update(Image)
            .where(Image.uuid.in_(valid_uuids))
            .values(is_hidden=True)
        )
        await db.commit()

    return BulkImageActionResponse(
        success_count=len(valid_uuids),
        failed_count=requested_count - len(valid_uuids),
        errors=errors,
    )


@router.post(
    "/unhide",
    response_model=BulkImageActionResponse,
)
async def bulk_unhide_images(
    body: BulkImageActionRequest,
    project_id: int = Query(..., description="Project ID"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """Bulk unhide images, restoring them to analysis."""
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(status_code=403, detail="Project admin access required")

    _, valid_uuids, errors = await _resolve_target_image_ids(db, project_id, body)
    requested_count = (
        len(body.image_uuids) if body.image_uuids is not None else len(valid_uuids)
    )

    if valid_uuids:
        await db.execute(
            update(Image)
            .where(Image.uuid.in_(valid_uuids))
            .values(is_hidden=False)
        )
        await db.commit()

    return BulkImageActionResponse(
        success_count=len(valid_uuids),
        failed_count=requested_count - len(valid_uuids),
        errors=errors,
    )


async def delete_images_by_ids(
    db: AsyncSession, image_ids: List[int]
) -> Tuple[int, List[str], List[EmptiedSite]]:
    """
    Permanently delete the given images and everything tied to them
    (detections, classifications, human observations, and the raw/thumbnail/crop
    MinIO objects), rebuild the cameras' deployments, and commit.

    Returns (success_count, errors, emptied_sites), where emptied_sites are
    the sites the delete left without deployments. Shared by the curation
    bulk-delete endpoint and the bulk-upload "delete imported images"
    cleanup, so the rules stay in one place.
    """
    errors: List[str] = []
    if not image_ids:
        return 0, errors, []

    images = (
        await db.execute(select(Image).where(Image.id.in_(image_ids)))
    ).scalars().all()
    affected_camera_ids = {img.camera_id for img in images}

    success_count = 0
    for image in images:
        try:
            # Delete classifications via detections
            detections = (
                await db.execute(
                    select(Detection).where(Detection.image_id == image.id)
                )
            ).scalars().all()

            for detection in detections:
                await db.execute(
                    sql_delete(Classification).where(Classification.detection_id == detection.id)
                )

            # Delete detections
            await db.execute(
                sql_delete(Detection).where(Detection.image_id == image.id)
            )

            # Delete human observations
            await db.execute(
                sql_delete(HumanObservation).where(HumanObservation.image_id == image.id)
            )

            # Delete image record
            await db.delete(image)

            # Delete MinIO files. The raw bucket is versioned, so a plain
            # delete would keep the bytes as a previous version on servers
            # without the cold-tier expiry rule; delete every version.
            try:
                storage = StorageClient()
                if image.storage_path:
                    storage.delete_object_versions(BUCKET_RAW_IMAGES, image.storage_path)
                if image.thumbnail_path:
                    storage.delete_object(BUCKET_THUMBNAILS, image.thumbnail_path)
                # Delete crops (named {image_uuid}_{idx}.jpg)
                crop_objects = storage.list_objects(BUCKET_CROPS, prefix=f"{image.uuid}_")
                for obj_name in crop_objects:
                    storage.delete_object(BUCKET_CROPS, obj_name)
            except Exception as e:
                logger.error(
                    "Failed to delete some MinIO files for image",
                    image_uuid=image.uuid,
                    error=str(e),
                )

            success_count += 1
        except Exception as e:
            errors.append(f"Failed to delete image {image.uuid}: {str(e)}")
            logger.error("Failed to delete image", image_uuid=image.uuid, error=str(e))

    emptied_sites = await rebuild_after_delete(db, affected_camera_ids)
    await db.commit()
    return success_count, errors, emptied_sites


async def replace_images_by_ids(
    db: AsyncSession, image_ids: List[int], project: Project
) -> Tuple[int, List[str]]:
    """
    Replace the photo files of the given images with the privacy placeholder
    and keep the rows, their detections and their observations. The curation
    side of the automatic removal in the classifiers, through the same helper
    (shared/privacy.py), so the two paths cannot drift. The caller skips rows
    that were replaced before. Returns (success_count, errors).
    """
    errors: List[str] = []
    if not image_ids:
        return 0, errors

    images = (
        await db.execute(
            select(Image)
            .where(Image.id.in_(image_ids))
            .options(selectinload(Image.detections))
        )
    ).scalars().all()

    storage = StorageClient()
    now = datetime.now(timezone.utc)
    success_count = 0
    for image in images:
        try:
            # Objects first, stamp second, same order as the classifier.
            categories = shown_categories(image.detections, project.detection_threshold)
            replace_with_placeholder(storage, image, categories)
            image.privacy_removed_at = now
            success_count += 1
        except Exception as e:
            errors.append(f"Failed to replace image {image.uuid}: {str(e)}")
            logger.error("Failed to replace image with placeholder", image_uuid=image.uuid, error=str(e))

    await db.commit()
    return success_count, errors


@router.post(
    "/delete",
    response_model=BulkImageActionResponse,
)
async def bulk_delete_images(
    body: BulkImageActionRequest,
    project_id: int = Query(..., description="Project ID"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """Permanently delete images and all associated data (detections, classifications, files).

    With `keep_records` only the photo files go: they are replaced by the
    privacy placeholder and the rows stay, see shared/privacy.py.
    """
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(status_code=403, detail="Project admin access required")

    image_ids, valid_uuids, errors = await _resolve_target_image_ids(db, project_id, body)
    requested_count = (
        len(body.image_uuids) if body.image_uuids is not None else len(valid_uuids)
    )

    if body.keep_records and image_ids:
        # Rows replaced before drop out here, so a filters target stops
        # matching after one pass and the UI loop ends, the same way deleted
        # rows stop matching for the full delete.
        image_ids = list((await db.execute(
            select(Image.id).where(Image.id.in_(image_ids), Image.privacy_removed_at.is_(None))
        )).scalars().all())
        requested_count = len(image_ids)

    if not image_ids:
        return BulkImageActionResponse(
            success_count=0,
            failed_count=requested_count,
            errors=errors,
        )

    # Delete at most BULK_DELETE_MAX_IMAGES per request, so the request stays
    # inside the proxy timeout. The UI repeats the call until a response
    # deletes fewer than the cap; with a filters target the already-deleted
    # images simply stop matching. failed_count must not count the images a
    # later request will handle.
    if len(image_ids) > BULK_DELETE_MAX_IMAGES:
        image_ids = image_ids[:BULK_DELETE_MAX_IMAGES]
        requested_count = len(image_ids)

    if body.keep_records:
        project = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one()
        success_count, delete_errors = await replace_images_by_ids(db, image_ids, project)
        emptied_sites: List[EmptiedSite] = []
    else:
        success_count, delete_errors, emptied_sites = await delete_images_by_ids(db, image_ids)
    return BulkImageActionResponse(
        success_count=success_count,
        failed_count=requested_count - success_count,
        errors=errors + delete_errors,
        emptied_sites=emptied_sites,
    )


# ----- Download as a zip -----
#
# Two requests. The page asks for a ticket with its normal login, then lets
# the browser download the zip with that ticket. A download the browser does
# by itself cannot send the login token, and fetching the zip through the
# API client would hold all of it in the browser's memory.

NOT_INCLUDED_FILE = "not-included.txt"

# What a file or folder name cannot hold, on any of the three desktop systems.
_UNSAFE_IN_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


class DownloadTicketResponse(BaseModel):
    ticket: str
    # How many photos the zip will hold.
    count: int
    # About how large the zip will be, or None when no photo could be weighed.
    estimated_bytes: Optional[int]


def _ticket_key(ticket: str) -> str:
    return f"download-ticket:{ticket}"


def _zip_member_path(
    site_name: Optional[str], captured_at: Optional[datetime], filename: str, used: set[str],
) -> str:
    """
    Where a photo goes in the zip: a folder per site, the file named by its
    capture time and its own name. Site names keep their letters and
    accents; only what a file system cannot hold is replaced. A path that is
    taken gets a number before the extension, so the file type stays.

    The camera-clock time is used as it is, it only names the file.
    """
    def clean(text: str) -> str:
        return _UNSAFE_IN_NAMES.sub("_", text).strip(" ._") or "unknown"

    folder = clean(site_name) if site_name else "No site"
    taken = captured_at.strftime("%Y-%m-%d_%H-%M-%S") if captured_at else "unknown-time"
    stem, extension = os.path.splitext(clean(filename))
    path = f"{folder}/{taken}_{stem}{extension}"
    number = 2
    while path in used:
        path = f"{folder}/{taken}_{stem}_{number}{extension}"
        number += 1
    used.add(path)
    return path


def _photo_members(
    rows: list, blur_regions: dict, full_blur: set[int], storage: StorageClient, top: str,
) -> Iterator[ZipMember]:
    """
    The photos of a download, one at a time, blurred the same way the app
    shows them, all in one folder `top` with a folder per site inside.

    One top folder, named like the zip, so unpacking always gives the same:
    macOS puts a zip with a single item at the top straight into the
    downloads folder and wraps one with several in a folder, Windows always
    wraps. GitHub's source zips and Google Takeout do the same.

    A photo that is missing in storage, or that cannot be read to blur it, is
    left out and listed in a text file at the end of the zip: the download is
    already running, so there is no other way to say it. It is never written
    in unblurred. Any other storage error is not caught. It breaks the
    download, which the browser shows as failed, instead of handing over a
    zip that silently lacks most of its photos.
    """
    used: set[str] = set()
    left_out: list[str] = []
    for row in rows:
        path = _zip_member_path(row.site_name, row.captured_at, row.filename, used)
        try:
            data = storage.download_fileobj(BUCKET_RAW_IMAGES, row.storage_path)
        except StorageObjectNotFound:
            left_out.append(f"{path}: the file is missing in storage")
            continue
        try:
            # Same rule as every other serve path. full_blur is empty for
            # analysed photos, which is all a download holds, but it is asked
            # anyway: if that ever changes, the download must fail closed.
            if row.id in full_blur:
                data = blur_whole_image(data)
            elif row.id in blur_regions:
                data = apply_privacy_blur(data, blur_regions[row.id])
        except Exception as exc:
            logger.warning(
                "Leaving out a photo that could not be blurred",
                image_uuid=row.uuid,
                storage_path=row.storage_path,
                error=str(exc),
            )
            left_out.append(f"{path}: the photo could not be read")
            continue
        yield f"{top}/{path}", data, row.captured_at

    if left_out:
        text = "These photos are not in this zip.\n\n" + "\n".join(left_out) + "\n"
        yield f"{top}/{NOT_INCLUDED_FILE}", text.encode("utf-8"), None
    logger.info("Photo download sent", photos=len(rows), left_out=len(left_out))


async def _estimated_zip_bytes(db: AsyncSession, image_ids: list[int]) -> Optional[int]:
    """
    About how large the zip of these photos will be: the average size of a
    few photos spread over the selection, times the number of photos. The
    database does not keep file sizes, and asking storage for all of them
    would take as long as a small download. Blurred photos are saved again
    and change size a little, so the zip's size is an estimate anyway.

    None when none of the weighed photos is in storage.
    """
    step = max(1, len(image_ids) // DOWNLOAD_SIZE_SAMPLE)
    sample = image_ids[::step][:DOWNLOAD_SIZE_SAMPLE]
    paths = (await db.execute(select(Image.storage_path).where(Image.id.in_(sample)))).scalars().all()

    def weigh() -> list[int]:
        storage = StorageClient()
        sizes = []
        for path in paths:
            try:
                sizes.append(storage.object_size(BUCKET_RAW_IMAGES, path))
            except StorageObjectNotFound:
                continue
        return sizes

    sizes = await asyncio.to_thread(weigh)
    if not sizes:
        return None
    return round(sum(sizes) / len(sizes) * len(image_ids))


def _photo_zip(rows: list, blur_regions: dict, full_blur: set[int], top: str) -> Iterator[bytes]:
    """The bytes of the zip. Runs in a worker thread while the response is sent."""
    yield from stream_zip(_photo_members(rows, blur_regions, full_blur, StorageClient(), top))


@router.post("/download-ticket", response_model=DownloadTicketResponse)
async def create_download_ticket(
    body: BulkImageActionRequest,
    project_id: int = Query(..., description="Project ID"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Check a download and hand out a ticket for it.

    The ticket is a random id that works once, within ten minutes, for
    exactly the photos counted here. It is all the download request needs,
    so the browser can fetch the zip as a normal file. Everything that can be
    refused is refused here, where the page can still show why. The count
    and the estimated size go back to the page, which asks the user to
    confirm before the download starts.

    Only analysed photos: a photo the detector has not seen has no detection
    rows, so the blur could not be placed on it. There is no bulk reveal: an
    admin who needs to identify somebody opens that one image and uses the
    reveal in the detail view, which is logged per image.
    """
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(status_code=403, detail="Project admin access required")

    image_ids, _valid_uuids, _errors = await _resolve_target_image_ids(
        db, project_id, body, classified_only=True, limit=DOWNLOAD_MAX_IMAGES + 1,
    )
    if not image_ids:
        raise HTTPException(status_code=400, detail="No photos match the selection")
    if len(image_ids) > DOWNLOAD_MAX_IMAGES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"The maximum number of images in a download zip is {DOWNLOAD_MAX_IMAGES:,} "
                "and your selection has more. "
                "Narrow the filters, for example to one site or a shorter period, and try again."
            ),
        )

    ticket = secrets.token_urlsafe(32)
    try:
        await redis_client().set(
            _ticket_key(ticket),
            json.dumps({"user_id": current_user.id, "project_id": project_id, "image_ids": image_ids}),
            ex=DOWNLOAD_TICKET_SECONDS,
        )
    except RedisError as exc:
        # No ticket, no download: nothing else can say who may have this zip.
        logger.error("Could not store a download ticket", error=str(exc))
        raise HTTPException(status_code=503, detail="The download could not be prepared. Try again in a moment.")

    logger.info(
        "Download ticket issued", project_id=project_id, user_id=current_user.id, photos=len(image_ids),
    )
    return DownloadTicketResponse(
        ticket=ticket, count=len(image_ids), estimated_bytes=await _estimated_zip_bytes(db, image_ids),
    )


@router.get("/download/{ticket}")
async def download_photos(ticket: str):
    """
    Send the zip a ticket stands for, written while it is sent.

    No login on this request: the ticket is the proof, and taking it removes
    it, so the address works once. Everything is read from the database
    before the first byte goes out and the session is closed again, so a
    download of hours holds no connection. The zip itself is built photo by
    photo in _photo_zip.
    """
    try:
        stored = await redis_client().getdel(_ticket_key(ticket))
    except RedisError as exc:
        logger.error("Could not read a download ticket", error=str(exc))
        raise HTTPException(status_code=503, detail="The download could not be started. Try again in a moment.")
    if stored is None:
        raise HTTPException(
            status_code=404,
            detail="This download link was already used or is too old. Click Download zip again.",
        )
    request = json.loads(stored)
    project_id = request["project_id"]

    async with AsyncSessionLocal() as db:
        # The ticket was given to an admin of the project ten minutes ago at
        # most. Asked again, the same as a login is on every request: the
        # account can be switched off or lose the project in between.
        user = await db.get(User, request["user_id"])
        if (
            user is None or not user.is_active or not user.is_verified
            or not await can_admin_project(user, project_id, db)
        ):
            raise HTTPException(status_code=403, detail="Project admin access required")
        project = await db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        # Plain columns, not Image objects: they are read in another thread
        # after this session is gone. A photo's site is its deployment's site.
        rows = (
            await db.execute(
                select(
                    Image.id, Image.uuid, Image.filename, Image.captured_at,
                    Image.storage_path, Image.status, Site.name.label("site_name"),
                )
                .join(Camera, Image.camera_id == Camera.id)
                .outerjoin(Deployment, Image.deployment_id == Deployment.id)
                .outerjoin(Site, Deployment.site_id == Site.id)
                .where(
                    Image.id.in_(request["image_ids"]),
                    Camera.project_id == project_id,
                    Image.status == "classified",
                )
                .order_by(Site.name.asc().nulls_last(), Image.captured_at.asc(), Image.id.asc())
            )
        ).all()
        if not rows:
            raise HTTPException(status_code=404, detail="These photos are no longer in the project")

        # One query for the whole selection, not one per photo.
        blur_regions = await blur_regions_for_images(db, [row.id for row in rows], project)
        full_blur = {row.id for row in rows if needs_full_blur(row, project)}
        server_timezone = ZoneInfo(await get_server_timezone(db))

    # Named by the moment it was asked for, in the server's time, so the
    # downloads of one day do not all get the same name. The zip holds one
    # folder of the same name, with a folder per site inside.
    name = f"photos-{datetime.now(server_timezone):%Y-%m-%d-%H%M}"
    logger.info(
        "Photo download started", project_id=project_id, user_id=request["user_id"], photos=len(rows),
    )
    return StreamingResponse(
        _photo_zip(rows, blur_regions, full_blur, name),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.zip"',
            # Pass the stream on as it comes. Without this nginx spools up to
            # a gigabyte of it to a temp file on the server's disk.
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-store",
        },
    )
