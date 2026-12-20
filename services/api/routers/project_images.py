"""
Project image upload/delete endpoints

Handles uploading, serving and deleting project images and thumbnails. A
cover is served here, to the members of its project, and never as a static
file.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select

from shared.models import User, Project
from shared.database import get_async_session
from shared.config import get_settings
from auth.users import current_verified_user
from auth.permissions import can_admin_project
from auth.project_access import get_accessible_project_ids
from utils.activity import record_activity
from utils.image_processing import (
    PROJECT_IMAGES_DIR,
    delete_uploaded_images,
    save_uploaded_image,
    stored_image_response,
)
from routers.projects import build_project_image_urls

router = APIRouter(prefix="/api/projects", tags=["project-images"])
settings = get_settings()


async def _load_visible_project(
    db: AsyncSession, project_id: int, accessible_project_ids: List[int],
) -> Project:
    """The project, when this user is a member of it. Same rule as get_project."""
    if project_id not in accessible_project_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No access to this project",
        )
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.get("/{project_id}/image")
async def get_project_image(
    project_id: int,
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """The cover image of a project, for its members."""
    project = await _load_visible_project(db, project_id, accessible_project_ids)
    return await stored_image_response(PROJECT_IMAGES_DIR, project.image_path)


@router.get("/{project_id}/image/thumbnail")
async def get_project_thumbnail(
    project_id: int,
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """The small copy of the cover image, same rule as the image."""
    project = await _load_visible_project(db, project_id, accessible_project_ids)
    return await stored_image_response(PROJECT_IMAGES_DIR, project.thumbnail_path)


@router.post(
    "/{project_id}/image",
    status_code=status.HTTP_200_OK,
)
async def upload_project_image(
    project_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Upload project image (project admin or server admin)

    Stores the image as a JPEG plus a 512px thumbnail.
    Validates file format (JPEG/PNG) and size (max 5MB).

    Args:
        project_id: Project ID
        file: Image file (JPEG or PNG, max 5MB)

    Returns:
        Updated project with image URLs

    Raises:
        HTTPException 404: Project not found
        HTTPException 400: Invalid file format or size
        HTTPException 403: Insufficient permissions
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Check if project exists
    query = select(Project).where(Project.id == project_id)
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found"
        )

    try:
        image_path, thumbnail_path = save_uploaded_image(
            file, PROJECT_IMAGES_DIR, f"project_{project_id}",
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    # After the save, see upload_camera_reference_image.
    delete_uploaded_images(PROJECT_IMAGES_DIR, *(
        name for name in (project.image_path, project.thumbnail_path)
        if name not in (image_path, thumbnail_path)
    ))

    # Update project record
    project.image_path = image_path
    project.thumbnail_path = thumbnail_path
    # A new image can get the name of the old one, and then no column changes.
    # Set it by hand, the image's URL carries it (version_suffix).
    project.updated_at = func.now()
    await record_activity(db, current_user, "project.image_add", project_id=project_id, target=file.filename)
    await db.commit()
    await db.refresh(project)

    image_url, thumbnail_url = build_project_image_urls(project)

    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "included_species": project.included_species,
        "image_url": image_url,
        "thumbnail_url": thumbnail_url,
        "created_at": project.created_at.isoformat(),
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
    }


@router.delete(
    "/{project_id}/image",
    status_code=status.HTTP_200_OK,
)
async def delete_project_image(
    project_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Delete project image (project admin or server admin)

    Removes both the image and its thumbnail, from disk and from the database.

    Args:
        project_id: Project ID

    Returns:
        Updated project without images

    Raises:
        HTTPException 404: Project not found
        HTTPException 403: Insufficient permissions
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Check if project exists
    query = select(Project).where(Project.id == project_id)
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found"
        )

    delete_uploaded_images(PROJECT_IMAGES_DIR, project.image_path, project.thumbnail_path)

    # Update project record
    project.image_path = None
    project.thumbnail_path = None
    await record_activity(db, current_user, "project.image_delete", project_id=project_id)
    await db.commit()
    await db.refresh(project)

    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "included_species": project.included_species,
        "image_url": None,
        "thumbnail_url": None,
        "created_at": project.created_at.isoformat(),
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
    }
