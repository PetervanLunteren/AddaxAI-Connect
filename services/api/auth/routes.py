"""
Authentication routes.

Provides endpoints for:
- Login
- Registration
- Email verification
- Password reset
- Invitation token validation

Login is our own route, not the one from FastAPI-Users, so that the
two-factor step can sit between the password check and the token. The
password check itself is still the library's (`user_manager.authenticate`).
There is no logout route: a login is a bearer token that the browser drops.
"""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from fastapi_users.router.common import ErrorCode
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from .users import (
    bearer_transport,
    current_active_user,
    current_verified_user,
    fastapi_users,
    get_jwt_strategy,
    may_renew,
)
from .rate_limit import client_ip, count_login_failure, login_attempt_allowed, login_rate_limit
from .stamps import now_stamp
from . import two_factor
from .two_factor_routes import router as two_factor_router
from .schemas import UserRead, UserCreate
from .user_manager import UserManager, get_user_manager
from shared.models import User, UserInvitation, Project
from shared.database import get_async_session
from shared.logger import get_logger

logger = get_logger("api.auth")


class ChangePasswordRequest(BaseModel):
    """Request body for changing password"""
    current_password: str
    new_password: str


class InviteTokenValidationResponse(BaseModel):
    """Response for invite token validation"""
    email: str
    role: str
    project_name: str | None = None
    # Number of sites a restricted viewer invitation is limited to,
    # null when the invitation is unrestricted
    restricted_site_count: int | None = None


def get_auth_router() -> APIRouter:
    """
    Get authentication router with all auth endpoints.

    Returns:
        APIRouter with auth routes
    """
    router = APIRouter()

    @router.post("/auth/login", tags=["auth"], dependencies=[Depends(login_rate_limit)])
    async def login(
        request: Request,
        credentials: OAuth2PasswordRequestForm = Depends(),
        user_manager: UserManager = Depends(get_user_manager),
        db: AsyncSession = Depends(get_async_session),
    ):
        """
        Log in with email and password.

        Same form fields and the same 400 error as the FastAPI-Users route
        this replaces. For an account without two-factor login the answer is
        the same too: an access token.

        With two-factor login the answer is no token yet, but
        {"two_factor": "code_required" | "setup_required", "pending_token"}.
        The pending token proves the password was right and is traded for the
        access token by POST /auth/login/two-factor, or by a setup when a
        project requires two-factor and the account has none (see
        auth/two_factor.py).
        """
        await login_attempt_allowed(credentials.username)
        user = await user_manager.authenticate(credentials)
        if user is None or not user.is_active:
            await count_login_failure(credentials.username)
            # The one line that says who tried which account. Never the
            # password.
            logger.warning(
                "Login failed",
                email=credentials.username,
                ip=client_ip(request),
                event="login_failed",
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorCode.LOGIN_BAD_CREDENTIALS,
            )

        outcome = two_factor.login_outcome(
            enabled=user.two_factor_enabled,
            required=await two_factor.two_factor_required(user, db),
            remembered=two_factor.browser_is_remembered(
                request.cookies.get(two_factor.REMEMBER_COOKIE), user,
            ),
        )
        if outcome != two_factor.TOKEN:
            return {
                "two_factor": outcome,
                "pending_token": two_factor.write_pending_token(user),
            }

        token = await get_jwt_strategy().write_token(user)
        return {"access_token": token, "token_type": "bearer"}

    @router.post("/auth/refresh", tags=["auth"])
    async def refresh(
        token: str = Depends(bearer_transport.scheme),
        user: User = Depends(current_active_user),
    ):
        """
        Hand a logged-in session a fresh access token, so an open app (a long
        bulk upload, for one) is not logged out after an hour.

        The new token keeps the old one's `auth_time`, so renewing stops
        MAX_SESSION after the password was typed. It skips the two-factor
        gate on purpose, like change-password: the session already passed
        it. A token from before a password change is refused by the user
        dependency, so it cannot renew. Refused with 403, not 401: the
        frontend sends every 401 to the login page, while the current token
        may still have half an hour left.
        """
        strategy = get_jwt_strategy()
        auth_time = strategy.session_start(token)
        if auth_time is None or not may_renew(auth_time, datetime.now(timezone.utc)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Log in again to continue",
            )
        new_token = await strategy.write_token(user, auth_time=auth_time)
        return {"access_token": new_token, "token_type": "bearer"}

    # The code step, setup, enable and disable
    router.include_router(two_factor_router)

    # Registration route (POST /auth/register)
    router.include_router(
        fastapi_users.get_register_router(UserRead, UserCreate),
        prefix="/auth",
        tags=["auth"],
    )

    # Email verification routes (POST /auth/request-verify-token, POST /auth/verify)
    router.include_router(
        fastapi_users.get_verify_router(UserRead),
        prefix="/auth",
        tags=["auth"],
    )

    # Password reset routes (POST /auth/forgot-password, POST /auth/reset-password)
    router.include_router(
        fastapi_users.get_reset_password_router(),
        prefix="/auth",
        tags=["auth"],
    )

    # Custom change password endpoint
    @router.post("/auth/change-password", tags=["auth"])
    async def change_password(
        request_body: ChangePasswordRequest,
        user: User = Depends(current_verified_user),
        user_manager: UserManager = Depends(get_user_manager),
    ):
        """
        Change password for authenticated user.

        Requires the current password for verification before setting a new one.
        """
        # Verify current password
        verified, _ = user_manager.password_helper.verify_and_update(
            request_body.current_password, user.hashed_password
        )
        if not verified:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect current password",
            )

        # A "change" to the same password would only hand out a fresh token.
        # With that, a session could be kept alive for ever without passing
        # the two-factor step that a new login asks for.
        if request_body.new_password == request_body.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The new password must be different from the current one",
            )

        # Validate new password
        try:
            await user_manager.validate_password(request_body.new_password, user)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=e.reason if hasattr(e, "reason") else str(e),
            )

        # Hash, stamp password_changed_at, and persist. The stamp is what
        # the JWT strategy compares against to invalidate every other open
        # session. Stamped server-side so the timestamp is monotonic, and in
        # whole seconds so the fresh token below is not older than the stamp
        # (see auth/stamps.py).
        hashed = user_manager.password_helper.hash(request_body.new_password)
        now_utc = now_stamp()
        updated_user = await user_manager.user_db.update(
            user,
            {"hashed_password": hashed, "password_changed_at": now_utc},
        )

        # Issue a fresh token so the caller's CURRENT session keeps working.
        # Without this the user would be logged out of the very tab they
        # just used to change their password (its old token has iat <
        # password_changed_at). Every OTHER session still gets invalidated
        # because their tokens were issued before now_utc.
        new_token = await get_jwt_strategy().write_token(updated_user)

        logger.info(
            "Password changed successfully",
            user_id=user.id,
            email=user.email,
        )

        return {
            "message": "Password changed",
            "access_token": new_token,
            "token_type": "bearer",
        }

    # Custom invitation token validation endpoint
    @router.get(
        "/auth/invite/validate",
        response_model=InviteTokenValidationResponse,
        tags=["auth"],
    )
    async def validate_invite_token(
        token: str,
        db: AsyncSession = Depends(get_async_session),
    ):
        """
        Validate invitation token and return associated email and role.

        This endpoint checks if an invitation token is valid (exists, not expired, not used)
        and returns the associated email address and role. Used by the registration page
        to pre-fill the email field and verify the invitation is valid.

        Args:
            token: Invitation token from email link
            db: Database session

        Returns:
            Email address, role, and project name associated with the token

        Raises:
            HTTPException 404: Token not found
            HTTPException 410: Token expired or already used
        """
        logger.info(
            "Validating invitation token",
            token_length=len(token) if token else 0
        )

        # Look up invitation by token
        result = await db.execute(
            select(UserInvitation).where(UserInvitation.token == token)
        )
        invitation = result.scalar_one_or_none()

        if not invitation:
            logger.warning(
                "Invitation token not found",
                token_length=len(token) if token else 0
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid invitation token"
            )

        # Check if token has already been used
        if invitation.used:
            logger.warning(
                "Invitation token already used",
                email=invitation.email
            )
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This invitation has already been used"
            )

        # Check if token has expired
        if invitation.expires_at and invitation.expires_at < datetime.now(timezone.utc):
            logger.warning(
                "Invitation token expired",
                email=invitation.email,
                expired_at=invitation.expires_at.isoformat()
            )
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This invitation has expired. Please request a new one."
            )

        # Get project name if this is a project invitation
        project_name = None
        if invitation.project_id:
            project_result = await db.execute(
                select(Project).where(Project.id == invitation.project_id)
            )
            project = project_result.scalar_one_or_none()
            if project:
                project_name = project.name

        logger.info(
            "Invitation token validated successfully",
            email=invitation.email,
            role=invitation.role,
            project_name=project_name
        )

        return InviteTokenValidationResponse(
            email=invitation.email,
            role=invitation.role,
            project_name=project_name,
            restricted_site_count=len(invitation.site_ids) if invitation.site_ids else None,
        )

    return router
