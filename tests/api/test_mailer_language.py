"""
The emails of the API follow the language of their receiver (mailer/sender.py).

The bodies are checked per template in tests/shared/test_email_templates.py.
Here: the subject and the words the mailer passes to a template, and that the
callers pass the right person's language.
"""
import os
import re
import sys
from types import SimpleNamespace

import pytest

_API = os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
if _API not in sys.path:
    sys.path.insert(0, _API)

from auth import user_manager as user_manager_module  # noqa: E402
from mailer.sender import ROLE_NAMES, TWO_FACTOR_NOTICES, EmailSender  # noqa: E402

EMAIL = "ranger@example.org"
ADMIN = "admin@example.org"
PROJECT = "Namibia"

# method, its arguments
EMAILS = [
    ("send_verification_email", dict(token="t")),
    ("send_password_reset_email", dict(token="t")),
    ("send_invitation_email", dict(
        token="t", project_name=PROJECT, role="project-viewer", inviter_name=ADMIN, inviter_email=ADMIN,
    )),
    ("send_project_assignment_email", dict(
        project_name=PROJECT, role="project-admin", inviter_name=ADMIN, inviter_email=ADMIN,
    )),
    ("send_server_admin_promotion_email", dict(promoter_email=ADMIN)),
    ("send_server_admin_invitation_email", dict(token="t", inviter_email=ADMIN)),
    ("send_project_role_change_email", dict(
        project_name=PROJECT, old_role="project-viewer", new_role="project-admin", changer_email=ADMIN,
    )),
    ("send_service_tasks_email", dict(
        project_id=4, context=dict(project_name=PROJECT, assigner_email=ADMIN, tasks=[]),
    )),
    ("send_labels_removed_email", dict(
        project_id=4, project_name=PROJECT, labels=["Wolf"], rules_updated=1, rules_deleted=0,
    )),
    *(("send_two_factor_notice_email", dict(event=event)) for event in TWO_FACTOR_NOTICES),
]


@pytest.fixture
def sent(monkeypatch):
    """The (subject, plain text) of every email, instead of sending it."""
    emails = []

    async def send_email(self, to_email, subject, body_text, body_html=None):
        emails.append((subject, body_text))
        return True

    monkeypatch.setattr(EmailSender, "send_email", send_email)
    return emails


def test_every_email_is_in_the_list():
    methods = {name for name in vars(EmailSender) if name.startswith("send_")} - {"send_email"}
    assert methods == {name for name, _ in EMAILS}


@pytest.mark.asyncio
@pytest.mark.parametrize("method, values", EMAILS)
async def test_every_text_is_translated(method, values, sent, fake_language, words_outside):
    await getattr(EmailSender(), method)(email=EMAIL, language=fake_language, **values)
    (subject, text), = sent
    assert words_outside(subject, PROJECT) == []
    assert words_outside(text, PROJECT, ADMIN, "Wolf") == []


@pytest.mark.asyncio
async def test_english_names_the_role_as_the_web_app_does(sent):
    await EmailSender().send_project_role_change_email(
        EMAIL, PROJECT, "project-viewer", "project-admin", ADMIN, "en",
    )
    subject, text = sent[0]
    assert subject == "Your role in Namibia has been updated"
    assert "Previous role: project viewer" in text and "New role: project admin" in text


def test_every_role_of_a_project_has_a_name():
    assert set(ROLE_NAMES) == {"project-admin", "project-viewer"}


@pytest.mark.asyncio
async def test_login_emails_use_the_language_of_the_user(monkeypatch):
    calls = []

    class Sender:
        async def send_password_reset_email(self, *args):
            calls.append(args)
            return True

        async def send_verification_email(self, *args):
            calls.append(args)

    monkeypatch.setattr(user_manager_module, "get_email_sender", lambda: Sender())
    user = SimpleNamespace(id=1, email=EMAIL, language="nl")
    manager = user_manager_module.UserManager(None)
    await manager.on_after_forgot_password(user, "token")
    await manager.on_after_request_verify(user, "token")
    assert [call[:3] for call in calls] == [(EMAIL, "token", "nl")] * 2


@pytest.mark.parametrize("left, level, message", [
    (True, "info", "Password reset email sent"),
    (False, "warning", "Password reset email was not sent"),
])
@pytest.mark.asyncio
async def test_the_log_says_whether_the_reset_email_left(monkeypatch, left, level, message):
    """A blocked or refused reset email used to be logged as sent."""
    class Sender:
        async def send_password_reset_email(self, *args):
            return left

    written = []
    monkeypatch.setattr(user_manager_module, "get_email_sender", lambda: Sender())
    for name in ("info", "warning"):
        monkeypatch.setattr(
            user_manager_module.logger, name,
            lambda text, _name=name, **fields: written.append((_name, text)),
        )
    user = SimpleNamespace(id=1, email=EMAIL, language="nl")

    await user_manager_module.UserManager(None).on_after_forgot_password(user, "token")

    assert written[-1] == (level, message)


@pytest.mark.parametrize("module, call, language", [
    # The receiver has an account
    ("projects", "send_project_assignment_email", "existing_user.language"),
    ("projects", "send_project_role_change_email", "user.language"),
    ("admin", "send_server_admin_promotion_email", "existing_user.language"),
    # The receiver has no account yet, so the server's language
    ("projects", "send_invitation_email", "server_language"),
    ("admin", "send_server_admin_invitation_email", "server_language"),
])
def test_whose_language_a_route_passes(module, call, language):
    with open(os.path.join(_API, "routers", f"{module}.py"), encoding="utf-8") as handle:
        source = handle.read()
    arguments = source.split(f"sender.{call}(")[1].split("\n            ),")[0]
    assert re.search(r"language=([\w.]+)", arguments).group(1) == language
