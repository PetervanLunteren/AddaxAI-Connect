"""
FastAPI-Users configuration.

Sets up authentication backend with JWT bearer tokens.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, Request
from fastapi_users import FastAPIUsers, models
from fastapi_users.authentication import (
    AuthenticationBackend,
    BearerTransport,
    JWTStrategy,
)
from fastapi_users.db import SQLAlchemyUserDatabase
from fastapi_users.jwt import decode_jwt, generate_jwt
from fastapi_users.manager import BaseUserManager
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import User
from shared.database import get_async_session
from shared.config import get_settings
from shared.logger import set_user_id
from .user_manager import get_user_manager


settings = get_settings()

# The shared account behind "Log in as demo visitor" on a demo server
DEMO_USER_EMAIL = "demo@email.com"

# An access token lasts an hour. While the app is open it renews itself
# (POST /auth/refresh), for at most this long after the password was typed.
# A closed tab still runs out within the hour.
ACCESS_TOKEN_LIFETIME_SECONDS = 3600
MAX_SESSION = timedelta(hours=24)


# Ensure JWT secret is configured
if not settings.jwt_secret:
    raise ValueError("JWT_SECRET must be set in environment variables")


async def get_user_db(session: AsyncSession = Depends(get_async_session)):
    """
    Get user database adapter.

    Args:
        session: Database session

    Yields:
        SQLAlchemyUserDatabase instance
    """
    yield SQLAlchemyUserDatabase(session, User)


class PasswordChangeAwareJWTStrategy(JWTStrategy[models.UP, models.ID]):
    """
    JWTStrategy that includes an `iat` (issued-at) claim and rejects any
    token issued strictly before the user's `password_changed_at`. Other
    sessions are invalidated automatically the moment a user changes
    their password.

    The default fastapi-users JWTStrategy does not stamp `iat`, so we
    override `write_token` to add it. `read_token` re-decodes the token
    to read the `iat` and compares against `user.password_changed_at`.

    Tokens minted by the previous strategy (no `iat` claim) are accepted
    until they expire naturally, so the migration is graceful.

    Every token also carries `auth_time`, the moment the password was typed.
    A renewed token keeps it, which is what limits a session to MAX_SESSION.
    """

    async def write_token(self, user, auth_time: Optional[int] = None) -> str:
        now = datetime.now(timezone.utc)
        data = {
            "sub": str(user.id),
            "aud": self.token_audience,
            "iat": now,
            "auth_time": auth_time if auth_time is not None else int(now.timestamp()),
        }
        return generate_jwt(
            data, self.encode_key, self.lifetime_seconds, algorithm=self.algorithm,
        )

    def session_start(self, token: str) -> Optional[int]:
        """
        The `auth_time` of a token, as a Unix timestamp. A token from before
        renewal existed has none; its `iat` is its login time.
        """
        try:
            data = decode_jwt(
                token, self.decode_key, self.token_audience, algorithms=[self.algorithm],
            )
        except jwt.PyJWTError:
            return None
        try:
            return int(data.get("auth_time", data["iat"]))
        except (KeyError, TypeError, ValueError):
            return None

    async def read_token(
        self,
        token: Optional[str],
        user_manager: BaseUserManager[models.UP, models.ID],
    ):
        user = await super().read_token(token, user_manager)
        if user is None or token is None:
            return user

        try:
            data = decode_jwt(
                token, self.decode_key, self.token_audience, algorithms=[self.algorithm],
            )
        except jwt.PyJWTError:
            return None

        iat_raw = data.get("iat")
        if iat_raw is None:
            # Pre-rollout token without iat. The 1 h expiration handles
            # the worst case so we let it through rather than logging
            # everyone out at deploy time.
            return user

        try:
            iat_dt = datetime.fromtimestamp(int(iat_raw), tz=timezone.utc)
        except (TypeError, ValueError):
            return None

        password_changed_at = getattr(user, "password_changed_at", None)
        if password_changed_at is not None and iat_dt < password_changed_at:
            return None
        return user


def get_jwt_strategy() -> PasswordChangeAwareJWTStrategy:
    """
    Get JWT authentication strategy.

    Returns:
        PasswordChangeAwareJWTStrategy with 1 hour expiration. The strategy
        rejects tokens issued before the user's last password change.
    """
    return PasswordChangeAwareJWTStrategy(
        secret=settings.jwt_secret,
        lifetime_seconds=ACCESS_TOKEN_LIFETIME_SECONDS,
    )


def may_renew(auth_time: int, now: datetime) -> bool:
    """True while a session is younger than MAX_SESSION."""
    return now - datetime.fromtimestamp(auth_time, tz=timezone.utc) < MAX_SESSION


# Bearer token transport (Authorization: Bearer <token>)
bearer_transport = BearerTransport(tokenUrl="auth/login")

# Authentication backend
auth_backend = AuthenticationBackend(
    name="jwt",
    transport=bearer_transport,
    get_strategy=get_jwt_strategy,
)

# FastAPI-Users instance
fastapi_users = FastAPIUsers[User, int](
    get_user_manager,
    [auth_backend],
)

def logged_in(**rules):
    """A dependency that checks the login, as fastapi_users.current_user with
    these rules, and puts the user's id on the request for the log.

    The request log writes "Outgoing response" after the route has run
    (middleware/logging.py). A context variable set in a dependency does not
    reach that line, the request's state does. The context variable is set
    too, for the log lines the route writes itself.
    """
    check = fastapi_users.current_user(**rules)

    async def user(request: Request, user: Optional[User] = Depends(check)) -> Optional[User]:
        if user is not None:
            request.state.user_id = user.id
            set_user_id(str(user.id))
        return user

    return user


# Dependencies for protected routes
current_active_user = logged_in(active=True)
current_verified_user = logged_in(active=True, verified=True)

# Optional authentication dependency (allows both authenticated and anonymous requests)
optional_current_user = logged_in(active=True, verified=True, optional=True)

# Note: current_superuser removed - use require_server_admin from permissions.py instead
# Old code used: current_superuser = fastapi_users.current_user(active=True, superuser=True)
# New code uses: from auth.permissions import require_server_admin
