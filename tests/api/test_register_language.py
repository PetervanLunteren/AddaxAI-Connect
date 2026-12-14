"""
A registration starts with the language of the device (POST /auth/register).

UserManager.create runs for real, with a stub database behind it, so the test
sees the exact values that go to the users row.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")))

from auth.schemas import UserCreate  # noqa: E402
from auth.user_manager import MIN_PASSWORD_LENGTH, UserManager  # noqa: E402
from shared.i18n import LANGUAGES  # noqa: E402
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

    async def commit(self):
        pass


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


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_offered_language_is_stored(language):
    assert _register(language=language)["language"] == language


@pytest.mark.parametrize("language", ["pjt", "NL", "", None, 5, ["nl"]])
def test_an_unknown_language_does_not_block_and_leaves_the_default(language):
    assert "language" not in _register(language=language)


def test_without_a_language_the_default_applies():
    assert "language" not in _register()


def test_nothing_else_comes_in_with_it():
    row = _register(
        language="nl", is_superuser=True, id=99, two_factor_enabled=True, password_changed_at="2020-01-01",
    )
    assert set(row) == {"email", "hashed_password", "is_active", "is_superuser", "is_verified", "language"}
    assert row["is_superuser"] is False
