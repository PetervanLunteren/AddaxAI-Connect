"""
User endpoints for accessing user-specific data.

Provides endpoints for users to:
- Get their own account
- Get their own project memberships with roles
- Choose their language

The FastAPI-Users users router is not mounted on purpose. Its PATCH /users/me
changes the email address and the password without asking for the current
password, and its /users/{id} routes are not used by anything. Passwords are
changed through POST /auth/change-password.
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from shared.models import User, Project, ProjectMembership
from shared.database import get_async_session
from shared.i18n import LANGUAGES
from auth.schemas import UserRead
from auth.users import current_active_user, current_verified_user
from routers.projects import build_project_image_urls
from utils.project_labels import ProjectLabelFields, label_fields


router = APIRouter(prefix="/users", tags=["users"])


class ProjectWithRole(ProjectLabelFields):
    """Project information with user's role"""
    id: int
    name: str
    description: str | None = None
    role: str
    site_ids: List[int] | None = None  # Viewer site scope, null = all sites
    included_species: List[str] | None = None
    detection_threshold: float
    classification_thresholds: dict | None = None
    blur_people: bool
    blur_vehicles: bool
    delete_people: bool
    delete_vehicles: bool
    independence_interval_minutes: int
    require_two_factor: bool
    image_url: str | None = None
    thumbnail_url: str | None = None
    created_at: str
    updated_at: str | None = None


class UserProjectsResponse(BaseModel):
    """Response for user's project memberships"""
    projects: List[ProjectWithRole]


@router.get("/me", response_model=UserRead)
async def get_me(current_user: User = Depends(current_active_user)):
    """Get the account that is logged in"""
    return current_user


class LanguageUpdate(BaseModel):
    language: str


@router.put("/me/language", response_model=UserRead)
async def set_my_language(
    body: LanguageUpdate,
    current_user: User = Depends(current_active_user),
    db: AsyncSession = Depends(get_async_session),
):
    """Choose the language of the web app, the emails and the Telegram
    messages for the account that is logged in."""
    if body.language not in LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown language '{body.language}'",
        )
    current_user.language = body.language
    await db.commit()
    return current_user


@router.get(
    "/me/projects",
    response_model=UserProjectsResponse,
)
async def get_my_projects(
    current_user: User = Depends(current_verified_user),
    db: AsyncSession = Depends(get_async_session),
):
    """
    Get current user's project memberships with roles

    Returns list of projects the user has access to along with their role in each project.
    Server admins receive all projects with 'server-admin' role.

    Args:
        current_user: Current authenticated user
        db: Database session

    Returns:
        List of projects with user's role in each
    """
    projects_with_roles = []

    if current_user.is_superuser:
        # Server admins get all projects with server-admin role
        result = await db.execute(select(Project))
        projects = result.scalars().all()

        for project in projects:
            image_url, thumbnail_url = build_project_image_urls(project)
            projects_with_roles.append(
                ProjectWithRole(
                    id=project.id,
                    name=project.name,
                    description=project.description,
                    role="server-admin",
                    included_species=project.included_species,
                    detection_threshold=project.detection_threshold,
                    classification_thresholds=project.classification_thresholds,
                    blur_people=project.blur_people,
                    blur_vehicles=project.blur_vehicles,
                    delete_people=project.delete_people,
                    delete_vehicles=project.delete_vehicles,
                    independence_interval_minutes=project.independence_interval_minutes,
                    require_two_factor=project.require_two_factor,
                    **label_fields(project),
                    image_url=image_url,
                    thumbnail_url=thumbnail_url,
                    created_at=project.created_at.isoformat(),
                    updated_at=project.updated_at.isoformat() if project.updated_at else None,
                )
            )
    else:
        # Regular users: get projects from memberships
        query = (
            select(ProjectMembership, Project)
            .join(Project, ProjectMembership.project_id == Project.id)
            .where(ProjectMembership.user_id == current_user.id)
        )
        result = await db.execute(query)
        memberships = result.all()

        for membership, project in memberships:
            image_url, thumbnail_url = build_project_image_urls(project)
            projects_with_roles.append(
                ProjectWithRole(
                    id=project.id,
                    name=project.name,
                    description=project.description,
                    role=membership.role,
                    site_ids=membership.site_ids,
                    included_species=project.included_species,
                    detection_threshold=project.detection_threshold,
                    classification_thresholds=project.classification_thresholds,
                    blur_people=project.blur_people,
                    blur_vehicles=project.blur_vehicles,
                    delete_people=project.delete_people,
                    delete_vehicles=project.delete_vehicles,
                    independence_interval_minutes=project.independence_interval_minutes,
                    require_two_factor=project.require_two_factor,
                    **label_fields(project),
                    image_url=image_url,
                    thumbnail_url=thumbnail_url,
                    created_at=project.created_at.isoformat(),
                    updated_at=project.updated_at.isoformat() if project.updated_at else None,
                )
            )

    return UserProjectsResponse(projects=projects_with_roles)
