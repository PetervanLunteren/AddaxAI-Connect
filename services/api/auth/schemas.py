"""
Pydantic schemas for FastAPI-Users.

Defines request/response models for user authentication.
"""
from fastapi_users import schemas

from shared.i18n import ENGLISH


class UserRead(schemas.BaseUser[int]):
    """
    Schema for reading user data (response).

    Note: role and project_id removed - now handled via project_memberships table.
    Use /users/me/projects endpoint to get user's project memberships.
    """
    is_superuser: bool  # Server admin flag
    two_factor_enabled: bool  # Read from the User.two_factor_enabled property
    language: str  # BCP 47 tag, one of shared.i18n.LANGUAGES


class UserCreate(schemas.BaseUserCreate):
    """
    Schema for creating a new user (request).

    Requires invitation token for secure registration.
    is_superuser and language are set internally by UserManager, from the
    invitation and the server settings. What a request says is ignored.
    """
    token: str  # Required invitation token (from email link)
    is_superuser: bool = False  # Default to False, will be overridden by invitation
    language: str = ENGLISH  # Will be overridden by the server's language
