"""
Project endpoints for managing study areas and species configurations.
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete as sql_delete
from pydantic import BaseModel, EmailStr, Field

from shared.classification_models import CLASSIFICATION_MODELS, SPECIESNET
from shared.label_names import ORIGINAL, label_names, languages
from shared.models import User, Project, Camera, ProjectMembership, UserInvitation, ServerSettings, Site
from shared.taxonomy import stale_labels
from shared.database import get_async_session
from shared.storage import StorageClient, BUCKET_PROJECT_DOCUMENTS
from shared.logger import get_logger
from auth.users import current_verified_user
from utils.activity import changed, changes, record_activity, snapshot
from auth.invitations import create_invitation, invitation_message, told_by_email_message
from auth.two_factor_routes import reset_two_factor
from auth.permissions import (
    Role,
    require_server_admin,
    require_any_project_admin,
    can_admin_project,
)
from auth.project_access import get_accessible_project_ids, check_site_scope_or_400
from utils.language import get_server_language
from utils.model_availability import check_model
from utils.project_labels import ProjectLabelFields, label_fields
from utils.taxonomy_csv import parse_taxonomy_csv, replace_project_taxonomy
from utils.label_changes import (
    clean_gone_labels,
    confirm_or_refuse,
    fixed_model_labels,
    project_labels,
    send_label_change_emails,
)
from routers.cameras import (
    CameraDeletePreviewItem,
    _assert_no_live_bulk_jobs,
    _delete_camera_cascade,
    camera_delete_counts,
    delete_reference_files,
)
from utils.image_processing import PROJECT_IMAGES_DIR, delete_uploaded_images, version_suffix
from utils.image_delete import delete_image_files
from mailer.sender import send_best_effort


router = APIRouter(prefix="/api/projects", tags=["projects"])
logger = get_logger("api.projects")


def build_project_image_urls(project: Project) -> tuple[str | None, str | None]:
    """
    Build image URLs for project.

    The routes in routers/project_images.py serve them, to members only.

    Args:
        project: Project model instance

    Returns:
        Tuple of (image_url, thumbnail_url)
    """
    image_url = None
    thumbnail_url = None
    version = version_suffix(project.updated_at)

    if project.image_path:
        image_url = f"/api/projects/{project.id}/image{version}"

    if project.thumbnail_path:
        thumbnail_url = f"/api/projects/{project.id}/image/thumbnail{version}"

    return (image_url, thumbnail_url)


class ProjectCreate(BaseModel):
    """Request body for creating a project"""
    # pattern: at least one character that is not a space. The UI trims the
    # name; a direct API call must not create a project named "   ".
    name: str = Field(min_length=1, max_length=255, pattern=r"\S")
    description: Optional[str] = None
    included_species: Optional[List[str]] = None
    # The classification model, a key of shared.classification_models.
    # Locked after creation: it is not in ProjectUpdate.
    classification_model: str
    # The SpeciesNet taxonomy mapping CSV, as text. Required for a
    # SpeciesNet project and refused for any other model (checked in
    # create_project), so a project never exists without its label list.
    taxonomy_csv: Optional[str] = Field(default=None, max_length=1_000_000)


class ProjectUpdate(BaseModel):
    """Request body for updating a project"""
    name: Optional[str] = Field(default=None, min_length=1, max_length=255, pattern=r"\S")
    description: Optional[str] = None
    included_species: Optional[List[str]] = None
    detection_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    classification_thresholds: Optional[Dict[str, Any]] = None
    blur_people: Optional[bool] = None
    blur_vehicles: Optional[bool] = None
    delete_people: Optional[bool] = None
    delete_vehicles: Optional[bool] = None
    independence_interval_minutes: Optional[int] = None
    # Everyone who can open the project must have two-factor login. Takes
    # effect at each user's next login (auth/two_factor.py).
    require_two_factor: Optional[bool] = None
    # The language of the species names: 'original' or one the project's
    # model has (shared/label_names.py).
    label_language: Optional[str] = None
    # Narrowing the species list of a fixed-class project removes the gone
    # labels from rules and thresholds. Without this flag such a request is
    # refused with 409 and the impact (utils/label_changes.py).
    confirm_label_changes: bool = False


class ProjectDeleteResponse(BaseModel):
    """Response for project deletion with cascaded counts"""
    deleted_cameras: int
    deleted_images: int
    deleted_detections: int
    deleted_classifications: int


class ProjectResponse(ProjectLabelFields):
    """Project response"""
    id: int
    name: str
    description: Optional[str] = None
    included_species: Optional[List[str]] = None
    detection_threshold: float
    classification_thresholds: Optional[Dict[str, Any]] = None
    blur_people: bool
    blur_vehicles: bool
    delete_people: bool
    delete_vehicles: bool
    independence_interval_minutes: int
    require_two_factor: bool
    classification_model: str
    image_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None

    class Config:
        from_attributes = True


class ProjectUserInfo(BaseModel):
    """User information in project context"""
    user_id: Optional[int] = None  # None for pending invitations
    invitation_id: Optional[int] = None  # Set for pending invitations, None for registered users
    email: str
    role: str
    site_ids: Optional[List[int]] = None  # Viewer site scope, null = all sites
    is_registered: bool  # True for registered users, False for pending invitations
    is_active: bool
    is_verified: bool
    two_factor_enabled: bool  # Always false for a pending invitation
    added_at: str


class ProjectUserListResponse(BaseModel):
    """Response for listing users in a project"""
    users: List[ProjectUserInfo]


class UpdateProjectUserRoleRequest(BaseModel):
    """Request to update user's role in project.

    site_ids is the full new scope, not a partial update; the client
    always sends the complete state. Omitted means unrestricted."""
    role: str  # 'project-admin' or 'project-viewer'
    site_ids: Optional[List[int]] = None  # Viewer site scope, null = all sites


async def _resolve_site_names(
    db: AsyncSession, project_id: int, site_ids: Optional[List[int]]
) -> Optional[List[str]]:
    """Site names for a viewer scope, sorted, or None when unrestricted.

    Used to name the sites in the invitation and assignment emails so a
    restricted viewer learns which zones they can see."""
    if not site_ids:
        return None
    rows = await db.execute(
        select(Site.name).where(
            Site.id.in_(site_ids),
            Site.project_id == project_id,
        )
    )
    return sorted(name for (name,) in rows.all())


async def _access(db: AsyncSession, project_id: int, role: str, site_ids: Optional[List[int]]) -> dict:
    """The role and the sites of a member or an invitation, for the activity
    log. The sites by name, None when the user sees every site."""
    return {"role": role, "sites": await _resolve_site_names(db, project_id, site_ids)}


@router.get(
    "",
    response_model=List[ProjectResponse],
)
async def list_projects(
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
):
    """
    List projects the current user is a member of

    Returns list of accessible projects with their excluded species configurations.
    """
    query = select(Project).where(Project.id.in_(accessible_project_ids))
    result = await db.execute(query)
    projects = result.scalars().all()

    responses = []
    for project in projects:
        image_url, thumbnail_url = build_project_image_urls(project)
        responses.append(ProjectResponse(
            id=project.id,
            name=project.name,
            description=project.description,
            included_species=project.included_species,
            detection_threshold=project.detection_threshold,
            classification_thresholds=project.classification_thresholds,
            blur_people=project.blur_people,
            blur_vehicles=project.blur_vehicles,
            delete_people=project.delete_people,
            delete_vehicles=project.delete_vehicles,
            independence_interval_minutes=project.independence_interval_minutes,
            require_two_factor=project.require_two_factor,
            classification_model=project.classification_model,
            **label_fields(project),
            image_url=image_url,
            thumbnail_url=thumbnail_url,
            created_at=project.created_at.isoformat(),
            updated_at=project.updated_at.isoformat() if project.updated_at else None,
        ))

    return responses


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
)
async def get_project(
    project_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
):
    """
    Get single project by ID

    Args:
        project_id: Project ID

    Returns:
        Project details with excluded species configuration

    Raises:
        HTTPException: If project not found or the user is not a member
    """
    if project_id not in accessible_project_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No access to this project",
        )

    query = select(Project).where(Project.id == project_id)
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    image_url, thumbnail_url = build_project_image_urls(project)

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        included_species=project.included_species,
        detection_threshold=project.detection_threshold,
        classification_thresholds=project.classification_thresholds,
        blur_people=project.blur_people,
        blur_vehicles=project.blur_vehicles,
        delete_people=project.delete_people,
        delete_vehicles=project.delete_vehicles,
        independence_interval_minutes=project.independence_interval_minutes,
        require_two_factor=project.require_two_factor,
        classification_model=project.classification_model,
        **label_fields(project),
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        created_at=project.created_at.isoformat(),
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
    )


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    project_data: ProjectCreate,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_any_project_admin),
):
    """
    Create a new project.

    Open to server admins and to anyone who is project admin in at least
    one project; a non-server-admin creator becomes project admin of the
    new project. Deleting a project stays server admin only.

    Requires the server timezone to be configured. The model and, for
    SpeciesNet, the taxonomy mapping CSV come with the request and
    are stored in the same commit as the project. The model must be in the
    catalog and fit the server's memory (utils.model_availability).
    """
    result = await db.execute(select(ServerSettings).limit(1))
    server_settings = result.scalar_one_or_none()
    if not server_settings or not server_settings.timezone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Server setup incomplete. Configure timezone in server settings before creating a project.",
        )

    model = CLASSIFICATION_MODELS.get(project_data.classification_model)
    if model is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown classification model")
    reason = check_model(model)
    if reason:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    taxonomy_rows = None
    if model.kind == SPECIESNET:
        if not project_data.taxonomy_csv:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A taxonomy mapping CSV is required for a SpeciesNet project",
            )
        try:
            taxonomy_rows = parse_taxonomy_csv(project_data.taxonomy_csv)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    elif project_data.taxonomy_csv is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A taxonomy mapping CSV is only used by SpeciesNet projects",
        )

    project = Project(
        name=project_data.name,
        description=project_data.description,
        included_species=project_data.included_species,
        classification_model=model.id,
    )

    db.add(project)
    await db.flush()

    if taxonomy_rows is not None:
        await replace_project_taxonomy(db, project.id, taxonomy_rows)

    # Server admins reach every project implicitly and never get membership
    # rows. Anyone else needs one, or they lose access to their own project
    # the moment it exists.
    if not current_user.is_superuser:
        db.add(ProjectMembership(
            user_id=current_user.id,
            project_id=project.id,
            role=Role.PROJECT_ADMIN.value,
            added_by_user_id=current_user.id,
        ))

    await record_activity(
        db, current_user, "project.create", project_id=project.id, target=project.name,
        details={"model": model.name},
    )
    await db.commit()
    await db.refresh(project)

    image_url, thumbnail_url = build_project_image_urls(project)

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        included_species=project.included_species,
        detection_threshold=project.detection_threshold,
        classification_thresholds=project.classification_thresholds,
        blur_people=project.blur_people,
        blur_vehicles=project.blur_vehicles,
        delete_people=project.delete_people,
        delete_vehicles=project.delete_vehicles,
        independence_interval_minutes=project.independence_interval_minutes,
        require_two_factor=project.require_two_factor,
        classification_model=project.classification_model,
        **label_fields(project),
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        created_at=project.created_at.isoformat(),
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
    )


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
)
async def update_project(
    project_id: int,
    project_data: ProjectUpdate,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Update an existing project (project admin or server admin)

    Args:
        project_id: Project ID to update
        project_data: Fields to update

    A species list that drops a label which rules or thresholds use is
    refused with 409 and the impact, until the body confirms it. Then the
    label is removed from those rules and thresholds in the same commit, and
    the other affected users get an email (utils/label_changes.py).

    Returns:
        Updated project

    Raises:
        HTTPException: If project not found or insufficient permissions
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Fetch existing project
    query = select(Project).where(Project.id == project_id)
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    before = snapshot(project)

    # A new species list changes the labels of a fixed-class project. A
    # SpeciesNet project takes its labels from its CSV and ignores the list.
    new_labels = None
    if project_data.included_species is not None and CLASSIFICATION_MODELS[project.classification_model].kind != SPECIESNET:
        new_labels = fixed_model_labels(project.classification_model, project_data.included_species)
        await confirm_or_refuse(
            db, project, new_labels, current_user, confirmed=project_data.confirm_label_changes
        )

    # Update fields if provided
    if project_data.name is not None:
        project.name = project_data.name
    if project_data.description is not None:
        project.description = project_data.description
    if project_data.included_species is not None:
        project.included_species = project_data.included_species
    if project_data.blur_people is not None:
        project.blur_people = project_data.blur_people
    if project_data.blur_vehicles is not None:
        project.blur_vehicles = project_data.blur_vehicles
    if project_data.delete_people is not None:
        project.delete_people = project_data.delete_people
    if project_data.delete_vehicles is not None:
        project.delete_vehicles = project_data.delete_vehicles
    # Delete implies blur: photos stored before the switch stay and must at
    # least be blurred. Enforced on the stored pair, whatever the body sent,
    # so a partial update cannot turn blur off while delete stays on.
    if project.delete_people:
        project.blur_people = True
    if project.delete_vehicles:
        project.blur_vehicles = True
    if project_data.require_two_factor is not None:
        project.require_two_factor = project_data.require_two_factor
    if project_data.label_language is not None:
        if project_data.label_language not in (ORIGINAL, *languages(project.classification_model)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The model of this project has no species names in that language",
            )
        project.label_language = project_data.label_language
    if project_data.independence_interval_minutes is not None:
        if not (0 <= project_data.independence_interval_minutes <= 1440):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Independence interval must be between 0 and 1440 minutes",
            )
        project.independence_interval_minutes = project_data.independence_interval_minutes
    if project_data.detection_threshold is not None:
        project.detection_threshold = project_data.detection_threshold
    if project_data.classification_thresholds is not None:
        # Validate the dict shape: a "default" float in [0, 1] and an
        # "overrides" dict whose values are also floats in [0, 1].
        ct = project_data.classification_thresholds
        default = ct.get("default", 0.0)
        overrides = ct.get("overrides", {}) or {}
        if not isinstance(default, (int, float)) or not (0.0 <= default <= 1.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="classification_thresholds.default must be between 0.0 and 1.0",
            )
        if not isinstance(overrides, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="classification_thresholds.overrides must be an object",
            )
        for species, value in overrides.items():
            if not isinstance(value, (int, float)) or not (0.0 <= value <= 1.0):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"classification_thresholds.overrides['{species}'] must be between 0.0 and 1.0",
                )
        # A threshold only exists for a label of the project, so a threshold
        # save that runs next to a species save cannot put a gone label back.
        labels = new_labels if new_labels is not None else await project_labels(db, project)
        gone = stale_labels(overrides, labels)
        overrides = {label: value for label, value in overrides.items() if label not in gone}
        project.classification_thresholds = {"default": default, "overrides": overrides}

    recipients = []
    if new_labels is not None:
        _, recipients = await clean_gone_labels(db, project, new_labels, current_user, apply=True)

    await record_activity(
        db, current_user, "project.update", project_id=project.id, target=project.name,
        details=changed(before, project),
    )
    await db.commit()
    await db.refresh(project)
    await send_label_change_emails(
        project.id, project.name,
        label_names(project.classification_model, project.label_language), recipients,
    )

    image_url, thumbnail_url = build_project_image_urls(project)

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        included_species=project.included_species,
        detection_threshold=project.detection_threshold,
        classification_thresholds=project.classification_thresholds,
        blur_people=project.blur_people,
        blur_vehicles=project.blur_vehicles,
        delete_people=project.delete_people,
        delete_vehicles=project.delete_vehicles,
        independence_interval_minutes=project.independence_interval_minutes,
        require_two_factor=project.require_two_factor,
        classification_model=project.classification_model,
        **label_fields(project),
        image_url=image_url,
        thumbnail_url=thumbnail_url,
        created_at=project.created_at.isoformat(),
        updated_at=project.updated_at.isoformat() if project.updated_at else None,
    )


@router.get(
    "/{project_id}/delete-preview",
    response_model=List[CameraDeletePreviewItem],
)
async def delete_project_preview(
    project_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_server_admin),
):
    """What deleting this project would destroy, per camera.

    Same counts and same helper as the camera delete preview, so the two
    dialogs can never disagree about what a camera holds."""
    cameras = (
        await db.execute(select(Camera).where(Camera.project_id == project_id))
    ).scalars().all()
    return await camera_delete_counts(db, list(cameras))


@router.delete(
    "/{project_id}",
    response_model=ProjectDeleteResponse,
    status_code=status.HTTP_200_OK,
)
async def delete_project(
    project_id: int,
    background_tasks: BackgroundTasks,
    confirm: str = Query(..., description="Project name to confirm deletion"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_server_admin),
):
    """
    Delete a project with cascade deletion (server admin only)

    Deletes project and all associated data:
    - All cameras belonging to project
    - All images from those cameras
    - All detections from those images
    - All classifications from those detections
    - All MinIO files (raw-images, crops, thumbnails)
    - Project images

    Args:
        project_id: Project ID to delete
        confirm: Project name for confirmation (must match exactly)

    Returns:
        Deletion counts for all cascaded entities

    Raises:
        HTTPException 404: Project not found
        HTTPException 400: Confirmation name doesn't match
        HTTPException 409: A camera still has a bulk upload running
    """
    logger.info("Project deletion requested", project_id=project_id, user_id=current_user.id)

    # Check if project exists
    query = select(Project).where(Project.id == project_id)
    result = await db.execute(query)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found"
        )

    # Verify confirmation
    if confirm != project.name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Confirmation failed. Please type the exact project name: {project.name}"
        )

    # Step 1: Get all cameras for this project
    cameras_query = select(Camera).where(Camera.project_id == project_id)
    cameras_result = await db.execute(cameras_query)
    cameras = list(cameras_result.scalars().all())

    logger.info("Found cameras for project", project_id=project_id, camera_count=len(cameras))

    # A running bulk upload blocks the delete, same rule as deleting a single
    # camera. Checked before anything is removed so a refusal changes nothing.
    await _assert_no_live_bulk_jobs(db, cameras)

    # Step 2: For each camera, cascade delete all data. Storage is untouched
    # until the transaction commits, see _delete_camera_cascade.
    deleted_images = 0
    deleted_detections = 0
    deleted_classifications = 0
    files = []

    for camera in cameras:
        counts, camera_files = await _delete_camera_cascade(db, camera)
        deleted_images += counts["images"]
        deleted_detections += counts["detections"]
        deleted_classifications += counts["classifications"]
        files.extend(camera_files)

    deleted_cameras = len(cameras)

    # The cascade removes each camera with an ORM delete, and the session runs
    # with autoflush off, so those DELETEs are still pending here. The project
    # delete below is Core SQL and goes straight to the database, so without
    # this flush it hits cameras.project_id, which has no ON DELETE rule.
    await db.flush()

    # The log keeps the line: it points at no project row.
    await record_activity(
        db, current_user, "project.delete", project_id=project_id, target=project.name,
        details={"cameras": deleted_cameras, "photos": deleted_images},
    )

    # Step 3: Delete the project itself. Memberships, invitations, reminders,
    # rules and any remaining bulk-upload jobs cascade at the DB level.
    await db.execute(sql_delete(Project).where(Project.id == project_id))
    await db.commit()

    # Step 4: Storage cleanup, only now that the transaction has committed.
    # Object storage cannot roll back, so anything deleted before the commit
    # would be gone for good if the commit failed. The photo files go after
    # the answer, see utils/image_delete.py.
    background_tasks.add_task(delete_image_files, files)

    delete_reference_files(cameras)
    delete_uploaded_images(PROJECT_IMAGES_DIR, project.image_path, project.thumbnail_path)

    try:
        storage = StorageClient()
        for obj_name in storage.list_objects(BUCKET_PROJECT_DOCUMENTS, prefix=f"{project_id}/"):
            storage.delete_object(BUCKET_PROJECT_DOCUMENTS, obj_name)
    except Exception as e:
        logger.error("Failed to delete project documents from MinIO", project_id=project_id, error=str(e))

    logger.info(
        "Project deleted successfully",
        project_id=project_id,
        project_name=project.name,
        deleted_cameras=deleted_cameras,
        deleted_images=deleted_images,
        deleted_detections=deleted_detections,
        deleted_classifications=deleted_classifications,
    )

    return ProjectDeleteResponse(
        deleted_cameras=deleted_cameras,
        deleted_images=deleted_images,
        deleted_detections=deleted_detections,
        deleted_classifications=deleted_classifications,
    )


@router.get(
    "/{project_id}/users",
    response_model=ProjectUserListResponse,
)
async def list_project_users(
    project_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    List all users in a project (project admin or server admin)

    Args:
        project_id: Project ID

    Returns:
        List of users with their roles in the project

    Raises:
        HTTPException: If project not found or insufficient permissions
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Verify project exists
    project_query = select(Project).where(Project.id == project_id)
    project_result = await db.execute(project_query)
    project = project_result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found",
        )

    # Get all project memberships with user details (registered users)
    query = (
        select(ProjectMembership, User)
        .join(User, ProjectMembership.user_id == User.id)
        .where(ProjectMembership.project_id == project_id)
    )
    result = await db.execute(query)
    memberships = result.all()

    users = []
    for membership, user in memberships:
        users.append(
            ProjectUserInfo(
                user_id=user.id,
                email=user.email,
                role=membership.role,
                site_ids=membership.site_ids,
                is_registered=True,
                is_active=user.is_active,
                is_verified=user.is_verified,
                two_factor_enabled=user.two_factor_enabled,
                added_at=membership.created_at.isoformat(),
            )
        )

    # Get pending invitations for this project (only unused ones to avoid duplicates)
    invitation_query = select(UserInvitation).where(
        UserInvitation.project_id == project_id,
        UserInvitation.used == False
    )
    invitation_result = await db.execute(invitation_query)
    invitations = invitation_result.scalars().all()

    for invitation in invitations:
        users.append(
            ProjectUserInfo(
                user_id=None,  # No user_id yet - not registered
                invitation_id=invitation.id,
                email=invitation.email,
                role=invitation.role,
                site_ids=invitation.site_ids,
                is_registered=False,
                is_active=False,
                is_verified=False,
                two_factor_enabled=False,
                added_at=invitation.created_at.isoformat(),
            )
        )

    return ProjectUserListResponse(users=users)


@router.patch(
    "/{project_id}/users/{user_id}",
)
async def update_project_user_role(
    project_id: int,
    user_id: int,
    request: UpdateProjectUserRoleRequest,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Update a user's role in a project (project admin or server admin)

    Args:
        project_id: Project ID
        user_id: User ID
        request: New role to assign

    Returns:
        Success message

    Raises:
        HTTPException: If project/user not found, insufficient permissions, or user not in project
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Validate role
    valid_roles = ["project-admin", "project-viewer"]
    if request.role not in valid_roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}",
        )

    # Verify project exists
    project_query = select(Project).where(Project.id == project_id)
    project_result = await db.execute(project_query)
    project = project_result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found",
        )

    # Verify user exists
    user_query = select(User).where(User.id == user_id)
    user_result = await db.execute(user_query)
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found",
        )

    # Find membership
    membership_query = select(ProjectMembership).where(
        ProjectMembership.user_id == user_id,
        ProjectMembership.project_id == project_id,
    )
    membership_result = await db.execute(membership_query)
    membership = membership_result.scalar_one_or_none()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user.email} is not a member of project {project.name}",
        )

    await check_site_scope_or_400(db, project_id, request.role, request.site_ids)

    # Update role and site scope
    old_role = membership.role
    was = await _access(db, project_id, membership.role, membership.site_ids)
    membership.role = request.role
    membership.site_ids = request.site_ids
    await record_activity(
        db, current_user, "member.role", project_id=project_id, target=user.email,
        details=changes(was, await _access(db, project_id, membership.role, membership.site_ids)),
    )
    await db.commit()

    logger.info(
        "Project user role updated",
        user_id=user_id,
        project_id=project_id,
        old_role=old_role,
        new_role=request.role,
        updated_by=current_user.id,
    )

    # Send role change email if role actually changed
    if old_role != request.role:
        await send_best_effort(
            lambda sender: sender.send_project_role_change_email(
                email=user.email,
                project_name=project.name,
                old_role=old_role,
                new_role=request.role,
                changer_email=current_user.email,
                language=user.language,
            ),
            "role change",
            user_email=user.email,
            project_id=project_id,
        )

    return {
        "message": f"User {user.email} role in project {project.name} updated from {old_role} to {request.role}",
    }


def membership_outside_admin_scope(user_id: int, admin_id: int):
    """Query for one membership of a user in a project that an admin does not
    administer. No row means the admin administers every project the user is in.
    """
    administered = select(ProjectMembership.project_id).where(
        ProjectMembership.user_id == admin_id,
        ProjectMembership.role == Role.PROJECT_ADMIN.value,
    )
    return (
        select(ProjectMembership.id)
        .where(
            ProjectMembership.user_id == user_id,
            ProjectMembership.project_id.notin_(administered),
        )
        .limit(1)
    )


@router.post("/{project_id}/users/{user_id}/reset-two-factor")
async def reset_project_user_two_factor(
    project_id: int,
    user_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Switch two-factor login off for a member of the project, for example
    after a lost phone (project admin or server admin).

    A project admin can do this for members of their own project, but never
    for a server admin: that account opens every project on the server. Nobody
    can do it for themselves, see reset_two_factor.

    A project admin can also only do it for a user whose projects they all
    administer. Adding someone to a project needs no consent, so "a member of
    my project" alone would mean "anyone": an admin could pull a user in and
    drop the two-factor that another project requires. A user who is in other
    projects too is reset by a server admin.

    Raises:
        HTTPException: If the caller is no admin of the project, the user is
            not a member of it, is a server admin, or is also in a project the
            caller does not administer
    """
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    result = await db.execute(
        select(User)
        .join(ProjectMembership, ProjectMembership.user_id == User.id)
        .where(ProjectMembership.project_id == project_id, User.id == user_id)
    )
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User is not a member of this project",
        )
    if target.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a server admin can reset the two-factor login of a server admin",
        )
    if not current_user.is_superuser and await db.scalar(
        membership_outside_admin_scope(user_id, current_user.id)
    ) is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This user is also in a project you do not manage. Ask a server admin to reset their two-factor login",
        )

    user = await reset_two_factor(db, user_id, current_user, background_tasks, project_id=project_id)
    return {"message": f"Two-factor login of {user.email} is reset"}


@router.delete(
    "/{project_id}/users/{user_id}",
    status_code=status.HTTP_200_OK,
)
async def remove_user_from_project(
    project_id: int,
    user_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Remove a user from a project (project admin or server admin)

    Args:
        project_id: Project ID
        user_id: User ID to remove

    Returns:
        Success message

    Raises:
        HTTPException: If project/user not found, insufficient permissions, or user not in project
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Verify project exists
    project_query = select(Project).where(Project.id == project_id)
    project_result = await db.execute(project_query)
    project = project_result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found",
        )

    # Verify user exists
    user_query = select(User).where(User.id == user_id)
    user_result = await db.execute(user_query)
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found",
        )

    # Find and delete membership
    membership_query = select(ProjectMembership).where(
        ProjectMembership.user_id == user_id,
        ProjectMembership.project_id == project_id,
    )
    membership_result = await db.execute(membership_query)
    membership = membership_result.scalar_one_or_none()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user.email} is not a member of project {project.name}",
        )

    await db.delete(membership)
    await record_activity(
        db, current_user, "member.remove", project_id=project_id, target=user.email,
        details=await _access(db, project_id, membership.role, membership.site_ids),
    )
    await db.commit()

    logger.info(
        "User removed from project",
        user_id=user_id,
        project_id=project_id,
        removed_by=current_user.id,
    )

    return {
        "message": f"User {user.email} removed from project {project.name}",
    }


@router.delete(
    "/{project_id}/invitations/{invitation_id}",
    status_code=status.HTTP_200_OK,
)
async def cancel_project_invitation(
    project_id: int,
    invitation_id: int,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Cancel a pending invitation for a project (project admin or server admin).

    Verifies the invitation belongs to the specified project before deleting.
    """
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    result = await db.execute(
        select(UserInvitation).where(
            UserInvitation.id == invitation_id,
            UserInvitation.project_id == project_id,
        )
    )
    invitation = result.scalar_one_or_none()

    if not invitation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found in this project",
        )

    if invitation.used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invitation for {invitation.email} has already been used",
        )

    email = invitation.email
    await db.delete(invitation)
    await record_activity(db, current_user, "member.invitation_cancel", project_id=project_id, target=email)
    await db.commit()

    logger.info(
        "Project invitation cancelled",
        invitation_id=invitation_id,
        email=email,
        project_id=project_id,
        cancelled_by=current_user.id,
    )

    return {"message": f"Invitation for {email} cancelled"}


class UpdateProjectInvitationRequest(BaseModel):
    """Request to change a pending invitation's role and site scope.

    site_ids is the full new scope, not a partial update; omitted means
    unrestricted."""
    role: str  # 'project-admin' or 'project-viewer'
    site_ids: Optional[List[int]] = None  # Viewer site scope, null = all sites


@router.patch(
    "/{project_id}/invitations/{invitation_id}",
)
async def update_project_invitation(
    project_id: int,
    invitation_id: int,
    request: UpdateProjectInvitationRequest,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Change a pending invitation's role and site scope (project admin or
    server admin), so a restricted viewer's sites can be adjusted before
    they register. Mirrors the registered-user role update.
    """
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    valid_roles = ["project-admin", "project-viewer"]
    if request.role not in valid_roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}",
        )

    result = await db.execute(
        select(UserInvitation).where(
            UserInvitation.id == invitation_id,
            UserInvitation.project_id == project_id,
        )
    )
    invitation = result.scalar_one_or_none()

    if not invitation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found in this project",
        )
    if invitation.used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invitation for {invitation.email} has already been used",
        )

    await check_site_scope_or_400(db, project_id, request.role, request.site_ids)

    was = await _access(db, project_id, invitation.role, invitation.site_ids)
    invitation.role = request.role
    invitation.site_ids = request.site_ids
    await record_activity(
        db, current_user, "member.invitation_update", project_id=project_id, target=invitation.email,
        details=changes(was, await _access(db, project_id, invitation.role, invitation.site_ids)),
    )
    await db.commit()

    logger.info(
        "Project invitation updated",
        invitation_id=invitation_id,
        email=invitation.email,
        project_id=project_id,
        role=request.role,
        updated_by=current_user.id,
    )

    return {"message": f"Invitation for {invitation.email} updated"}


# Project User Invitation

class AddProjectUserByEmailRequest(BaseModel):
    """Request to add a user to project by email (unified add/invite)"""
    email: EmailStr
    role: str  # 'project-admin' or 'project-viewer'
    site_ids: Optional[List[int]] = None  # Viewer site scope, null = all sites


class AddProjectUserByEmailResponse(BaseModel):
    """Response for unified add/invite"""
    email: str
    role: str
    was_invited: bool  # True if invitation created, False if existing user added
    email_sent: bool  # False when the email to this address did not leave
    message: str  # Shown to the admin as it is


@router.post(
    "/{project_id}/users/add",
    response_model=AddProjectUserByEmailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_project_user_by_email(
    project_id: int,
    data: AddProjectUserByEmailRequest,
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Unified endpoint to add user by email (project admin or server admin)

    Automatically handles both cases:
    - If user exists: Adds them to project immediately
    - If user doesn't exist: Creates invitation for registration

    Args:
        project_id: Project ID
        data: Email and role

    Returns:
        Success with indication of whether user was added or invited

    Raises:
        HTTPException: If insufficient permissions, invalid role, or conflicts
    """
    # Check project admin access
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    # Validate role
    valid_roles = ['project-admin', 'project-viewer']
    if data.role not in valid_roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}"
        )

    # Verify project exists
    project_result = await db.execute(
        select(Project).where(Project.id == project_id)
    )
    project = project_result.scalar_one_or_none()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID {project_id} not found"
        )

    # Check if user exists
    existing_user_result = await db.execute(
        select(User).where(User.email == data.email)
    )
    existing_user = existing_user_result.scalar_one_or_none()

    if existing_user:
        # User exists - add them to project

        # Check if user is already in project
        existing_membership = await db.execute(
            select(ProjectMembership).where(
                ProjectMembership.user_id == existing_user.id,
                ProjectMembership.project_id == project_id,
            )
        )
        if existing_membership.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User {data.email} is already a member of this project"
            )

        await check_site_scope_or_400(db, project_id, data.role, data.site_ids)

        # Create membership
        membership = ProjectMembership(
            user_id=existing_user.id,
            project_id=project_id,
            role=data.role,
            site_ids=data.site_ids,
            added_by_user_id=current_user.id,
        )
        db.add(membership)
        await record_activity(
            db, current_user, "member.add", project_id=project_id, target=data.email,
            details=await _access(db, project_id, data.role, data.site_ids),
        )
        await db.commit()

        logger.info(
            "Existing user added to project",
            user_id=existing_user.id,
            email=data.email,
            project_id=project_id,
            role=data.role,
            added_by=current_user.id,
        )

        site_names = await _resolve_site_names(db, project_id, data.site_ids)
        email_sent = await send_best_effort(
            lambda sender: sender.send_project_assignment_email(
                email=data.email,
                project_name=project.name,
                role=data.role,
                inviter_name=current_user.email,  # Using email as name for now
                inviter_email=current_user.email,
                language=existing_user.language,
                restricted_site_names=site_names,
            ),
            "project assignment",
            email=data.email,
            project_id=project_id,
        )

        return AddProjectUserByEmailResponse(
            email=data.email,
            role=data.role,
            was_invited=False,
            email_sent=email_sent,
            message=told_by_email_message(f"{data.email} added to the project", email_sent),
        )

    else:
        # User doesn't exist - create invitation

        # Check if invitation already exists for this project
        existing_invitation = await db.execute(
            select(UserInvitation).where(
                UserInvitation.email == data.email,
                UserInvitation.project_id == project_id
            )
        )
        if existing_invitation.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Invitation already sent to {data.email} for this project"
            )

        # Check if user has invitation for a different project
        existing_other_invitation = await db.execute(
            select(UserInvitation).where(UserInvitation.email == data.email)
        )
        if existing_other_invitation.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User {data.email} already has a pending invitation for another project"
            )

        await check_site_scope_or_400(db, project_id, data.role, data.site_ids)

        invitation = create_invitation(
            db,
            email=data.email,
            role=data.role,
            invited_by_user_id=current_user.id,
            project_id=project_id,
            site_ids=data.site_ids,
        )
        invite_token = invitation.token
        expires_at = invitation.expires_at
        await record_activity(
            db, current_user, "member.invite", project_id=project_id, target=data.email,
            details=await _access(db, project_id, data.role, data.site_ids),
        )
        await db.commit()

        logger.info(
            "User invited to project with secure token",
            email=data.email,
            project_id=project_id,
            role=data.role,
            invited_by=current_user.id,
            expires_at=expires_at.isoformat(),
            token_length=len(invite_token)
        )

        site_names = await _resolve_site_names(db, project_id, data.site_ids)
        server_language = await get_server_language(db)
        email_sent = await send_best_effort(
            lambda sender: sender.send_invitation_email(
                email=data.email,
                token=invite_token,
                project_name=project.name,
                role=data.role,
                inviter_name=current_user.email,  # Using email as name for now
                inviter_email=current_user.email,
                language=server_language,  # no account yet, so no choice
                restricted_site_names=site_names,
            ),
            "invitation",
            email=data.email,
            project_id=project_id,
        )

        return AddProjectUserByEmailResponse(
            email=data.email,
            role=data.role,
            was_invited=True,
            email_sent=email_sent,
            message=invitation_message(data.email, email_sent),
        )
