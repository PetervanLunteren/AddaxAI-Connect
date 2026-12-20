"""
A new account starts with the language of the server (POST /auth/register).

UserManager.create runs for real, with a stub database behind it, so the test
sees the exact values that go to the users row.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")))

from auth import user_manager as user_manager_module  # noqa: E402
from auth.schemas import UserCreate  # noqa: E402
from auth.user_manager import MIN_PASSWORD_LENGTH, UserManager  # noqa: E402
from shared.models import User  # noqa: E402


class _UserDb:
    """Keeps the values of the new row"""

    row = None

    async def get_by_email(self, email):
        return None

    async def create(self, values):
        self.row = values
        return User(id=1, **values)


class _Db:
    """Answers the one query with an invitation"""

    def __init__(self, role):
        self.invitation = SimpleNamespace(
            email="new@example.org", role=role, used=False, expires_at=None,
            project_id=None, site_ids=None, invited_by_user_id=1,
        )

    async def execute(self, query):
        return SimpleNamespace(scalar_one_or_none=lambda: self.invitation)

    def add(self, row):
        """The membership and the activity log line."""

    async def commit(self):
        pass


@pytest.fixture(autouse=True)
def dutch_server(monkeypatch):
    async def server_language(db):
        return "nl"

    monkeypatch.setattr(user_manager_module, "get_server_language", server_language)


def _register(role="project-viewer", **extra):
    """The values of the users row after a registration with this body"""
    body = UserCreate.model_validate({
        "email": "new@example.org", "password": "x" * MIN_PASSWORD_LENGTH, "token": "t", **extra,
    })
    user_db = _UserDb()
    request = SimpleNamespace(state=SimpleNamespace(db=_Db(role)))
    hasher = SimpleNamespace(hash=lambda password: "hashed")
    asyncio.run(UserManager(user_db, hasher).create(body, safe=True, request=request))
    return user_db.row


def test_a_new_account_has_the_language_of_the_server():
    assert _register()["language"] == "nl"


def test_the_request_does_not_decide_the_language():
    assert _register(language="de")["language"] == "nl"


def test_nothing_else_comes_in_with_the_request():
    row = _register(
        is_superuser=True, id=99, two_factor_enabled=True, password_changed_at="2020-01-01", language_chosen=True,
    )
    assert set(row) == {"email", "hashed_password", "is_active", "is_superuser", "is_verified", "language"}
    assert row["is_superuser"] is False
