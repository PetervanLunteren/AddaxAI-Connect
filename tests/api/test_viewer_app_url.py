"""
Where the links in the account emails go (Settings.app_url).

A server can have a separate app for project viewers, VIEWER_APP_URL. Their
emails then link to that app, and a password email links to the app it was
asked in. Everyone else, and every server without the setting, keeps the links
to the web app.
"""
import os
import sys
from types import SimpleNamespace

import pytest

_API = os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
if _API not in sys.path:
    sys.path.insert(0, _API)

from fastapi import Request  # noqa: E402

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


@pytest.mark.asyncio
@pytest.mark.parametrize("viewer_app_url, host, viewer", [
    (VIEWER_APP, "gardens.example.org", True),
    (VIEWER_APP, "connect.example.org", False),
    (VIEWER_APP, "evil.example.org", False),
    ("", "connect.example.org", False),
])
async def test_a_new_password_is_set_in_the_app_it_was_asked_in(monkeypatch, viewer_app_url, host, viewer):
    sent = []

    async def send(email, token, language, viewer):
        sent.append(viewer)

    async def allowed(user_id):
        return True

    monkeypatch.setattr(user_manager_module, "reset_mail_allowed", allowed)
    monkeypatch.setattr(user_manager_module.settings, "viewer_app_url", viewer_app_url)
    monkeypatch.setattr(
        user_manager_module, "get_email_sender", lambda: SimpleNamespace(send_password_reset_email=send),
    )
    request = Request({"type": "http", "scheme": "http", "path": "/", "server": ("x", 80),
                       "query_string": b"", "headers": [(b"host", host.encode())]})
    user = SimpleNamespace(id=1, email="b@example.org", language="nl")
    await user_manager_module.UserManager(None).on_after_forgot_password(user, "t", request)
    assert sent == [viewer]
