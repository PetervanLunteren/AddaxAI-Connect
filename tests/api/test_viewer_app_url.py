"""
Where the links in the account emails go (Settings.viewer_url).

A server can have a separate app for project viewers, VIEWER_APP_URL. Their
emails then link to that app. Everyone else, and every server without the
setting, keeps the links to the web app.
"""
import os
import sys
from types import SimpleNamespace

import pytest

_API = os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
if _API not in sys.path:
    sys.path.insert(0, _API)

from auth import user_manager as user_manager_module  # noqa: E402
from mailer.sender import EmailSender  # noqa: E402
from shared.config import Settings  # noqa: E402

WEB = "https://connect.example.org"
VIEWER_APP = "https://gardens.example.org"
VIEWER, ADMIN = "project-viewer", "project-admin"


def _invitation(role):
    return "send_invitation_email", dict(
        token="t", project_name="P", role=role, inviter_name="a", inviter_email="a@example.org",
    ), "/register?token=t"


def _assignment(role):
    return "send_project_assignment_email", dict(
        project_name="P", role=role, inviter_name="a", inviter_email="a@example.org",
    ), "/login"


def _role_change(old, new):
    return "send_project_role_change_email", dict(
        project_name="P", old_role=old, new_role=new, changer_email="a@example.org",
    ), "/login"


def _reset(viewer):
    return "send_password_reset_email", dict(token="t", viewer=viewer), "/reset-password?token=t"


TO_VIEWERS = [_invitation(VIEWER), _assignment(VIEWER), _role_change(ADMIN, VIEWER), _reset(True)]
TO_ADMINS = [_invitation(ADMIN), _assignment(ADMIN), _role_change(VIEWER, ADMIN), _reset(False)]


async def _text_of(monkeypatch, viewer_app_url, method, values) -> str:
    texts = []

    async def send_email(self, to_email, subject, body_text, body_html=None):
        texts.append(body_text)
        return True

    monkeypatch.setattr(EmailSender, "send_email", send_email)
    sender = EmailSender()
    sender.settings = Settings(domain_name="connect.example.org", enable_ssl=True, viewer_app_url=viewer_app_url)
    await getattr(sender, method)(email="b@example.org", language="en", **values)
    return texts[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("method, values, path", TO_VIEWERS)
async def test_a_viewer_gets_the_viewer_app(monkeypatch, method, values, path):
    text = await _text_of(monkeypatch, VIEWER_APP + "/", method, values)
    assert VIEWER_APP + path in text
    assert WEB not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("method, values, path", TO_ADMINS)
async def test_an_admin_keeps_the_web_app(monkeypatch, method, values, path):
    text = await _text_of(monkeypatch, VIEWER_APP, method, values)
    assert WEB + path in text
    assert VIEWER_APP not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("method, values, path", TO_VIEWERS + TO_ADMINS)
async def test_without_the_setting_everyone_gets_the_web_app(monkeypatch, method, values, path):
    assert WEB + path in await _text_of(monkeypatch, "", method, values)


class _Memberships:
    """Stands in for the database: the admin membership the query finds, if any."""

    def __init__(self, admin_membership):
        self.admin_membership = admin_membership
        self.asked = 0

    async def execute(self, _query):
        self.asked += 1
        return SimpleNamespace(first=lambda: self.admin_membership)


@pytest.mark.asyncio
@pytest.mark.parametrize("viewer_app_url, is_superuser, admin_membership, viewer, asked", [
    (VIEWER_APP, False, None, True, 1),
    (VIEWER_APP, False, (7,), False, 1),  # admin of one project, viewer of another
    (VIEWER_APP, True, None, False, 0),
    ("", False, None, False, 0),
])
async def test_who_counts_as_only_a_viewer(
    monkeypatch, viewer_app_url, is_superuser, admin_membership, viewer, asked,
):
    monkeypatch.setattr(user_manager_module.settings, "viewer_app_url", viewer_app_url)
    session = _Memberships(admin_membership)
    manager = user_manager_module.UserManager(SimpleNamespace(session=session))
    assert await manager._only_a_viewer(SimpleNamespace(id=1, is_superuser=is_superuser)) is viewer
    assert session.asked == asked
