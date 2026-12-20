"""
Camera reference image upload / delete endpoints.

Fieldworkers attach a phone photo of the install site (the tree, the
mounting post, a nearby landmark) to each camera so anyone revisiting
weeks later can find the exact spot. Mirrors the project image flow:
multipart upload, 512px thumbnail, local filesystem. The photo shows where a
camera hangs, so it is served here, to who may see the camera, and never as
a static file.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select

from shared.models import User, Camera
from shared.database import get_async_session
from auth.users import current_verified_user
from auth.permissions import can_admin_project
from auth.project_access import get_accessible_project_ids
from utils.activity import record_activity
from utils.image_processing import (
    REFERENCE_IMAGES_DIR,
    delete_uploaded_images,
    save_uploaded_image,
    stored_image_response,
)
from routers.cameras import camera_detail_response, load_visible_camera, CameraResponse

router = APIRouter(prefix="/api/cameras", tags=["camera-reference-images"])


@router.get("/{camera_id}/reference-image")
async def get_camera_reference_image(
    camera_id: int,
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """The reference photo of a camera, for who may see the camera."""
    camera, _ = await load_visible_camera(db, current_user, camera_id, accessible_project_ids)
    return await stored_image_response(REFERENCE_IMAGES_DIR, camera.reference_image_path)


@router.get("/{camera_id}/reference-image/thumbnail")
async def get_camera_reference_thumbnail(
    camera_id: int,
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """The small copy of the reference photo, same rule as the photo."""
    camera, _ = await load_visible_camera(db, current_user, camera_id, accessible_project_ids)
    return await stored_image_response(REFERENCE_IMAGES_DIR, camera.reference_thumbnail_path)


@router.post(
    "/{camera_id}/reference-image",
    response_model=CameraResponse,
)
async def upload_camera_reference_image(
    camera_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Upload a reference image for a camera (project admin or server admin).

    Validates JPEG/PNG, max 5MB. Stores the photo as a JPEG plus a 512px
    thumbnail. Replaces any existing reference image for the same camera.
    """
    result = await db.execute(select(Camera).where(Camera.id == camera_id))
    camera = result.scalar_one_or_none()

    if not camera:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera with ID {camera_id} not found",
        )

    if camera.project_id is None or not await can_admin_project(current_user, camera.project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project admin access required",
        )

    try:
        image_path, thumbnail_path = save_uploaded_image(
            file, REFERENCE_IMAGES_DIR, f"camera_{camera_id}",
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    # After the save, so a refused upload leaves the current photo alone. The
    # new files have the names of the old ones and replaced them. Only a
    # photo stored under an older name is left to remove.
    delete_uploaded_images(REFERENCE_IMAGES_DIR, *(
        name for name in (camera.reference_image_path, camera.reference_thumbnail_path)
        if name not in (image_path, thumbnail_path)
    ))

    camera.reference_image_path = image_path
    camera.reference_thumbnail_path = thumbnail_path
    # A new photo can get the name of the old one, and then no column changes.
    # Set it by hand, the photo's URL carries it (version_suffix).
    camera.updated_at = func.now()
    await record_activity(
        db, current_user, "camera.reference_add", project_id=camera.project_id, target=camera.device_id,
    )
    await db.commit()
    await db.refresh(camera)

    return await camera_detail_response(db, camera)


@router.delete(
    "/{camera_id}/reference-image",
    response_model=CameraResponse,
)
async def delete_camera_reference_image(
    camera_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Delete a camera's reference image (project admin or server admin).
    """
    result = await db.execute(select(Camera).where(Camera.id == camera_id))
    camera = result.scalar_one_or_none()

    if not camera:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera with ID {camera_id} not found",
        )

    if camera.project_id is None or not await can_admin_project(current_user, camera.project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project admin access required",
        )

    delete_uploaded_images(
        REFERENCE_IMAGES_DIR, camera.reference_image_path, camera.reference_thumbnail_path,
    )

    camera.reference_image_path = None
    camera.reference_thumbnail_path = None
    await record_activity(
        db, current_user, "camera.reference_delete", project_id=camera.project_id, target=camera.device_id,
    )
    await db.commit()
    await db.refresh(camera)

    return await camera_detail_response(db, camera)
