"""Tests for the emails that a committed change does not wait on.

send_best_effort tells its caller whether the email left, so the admin who
invited someone hears it when it did not. A development server that blocks
an address counts as not sent.
"""
import os
import sys
from types import SimpleNamespace

import pytest

_api = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
)
if _api not in sys.path:
    sys.path.insert(0, _api)

from auth.invitations import invitation_message, told_by_email_message  # noqa: E402
from mailer import sender as mailer  # noqa: E402


class FakeSender:
    """Stands in for EmailSender. `result` is what the send method does."""

    def __init__(self, result):
        self.result = result
        self.sent_to = []

    async def send_invitation_email(self, email: str) -> bool:
        self.sent_to.append(email)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


async def invite(monkeypatch, result) -> bool:
    monkeypatch.setattr(mailer, "get_email_sender", lambda: FakeSender(result))
    return await mailer.send_best_effort(
        lambda sender: sender.send_invitation_email("new@example.org"),
        "invitation",
        email="new@example.org",
    )


class TestSendBestEffort:
    @pytest.mark.asyncio
    async def test_an_email_that_left_is_sent(self, monkeypatch):
        assert await invite(monkeypatch, True) is True

    @pytest.mark.asyncio
    async def test_a_mail_server_problem_is_not_raised_and_not_sent(self, monkeypatch):
        assert await invite(monkeypatch, ConnectionError("smtp is down")) is False

    @pytest.mark.asyncio
    async def test_a_server_without_mail_set_up_is_not_sent(self, monkeypatch):
        # What EmailSender raises when the mail settings are incomplete.
        assert await invite(monkeypatch, ValueError("Email configuration incomplete")) is False

    @pytest.mark.asyncio
    async def test_an_address_blocked_on_a_development_server_is_not_sent(self, monkeypatch):
        assert await invite(monkeypatch, False) is False

    @pytest.mark.asyncio
    async def test_a_sender_that_cannot_be_made_is_not_raised(self, monkeypatch):
        def broken():
            raise ValueError("no settings")

        monkeypatch.setattr(mailer, "get_email_sender", broken)
        sent = await mailer.send_best_effort(lambda sender: sender.send_invitation_email("x"), "invitation")
        assert sent is False


def make_sender() -> mailer.EmailSender:
    """An EmailSender with its configuration already checked."""
    email_sender = mailer.EmailSender.__new__(mailer.EmailSender)
    email_sender.settings = SimpleNamespace(
        mail_from="noreply@example.org", mail_server="smtp.example.org", mail_port=587,
    )
    email_sender._smtp_kwargs = {}
    return email_sender


class TestSendEmailResult:
    @pytest.mark.asyncio
    async def test_true_when_the_email_left(self, monkeypatch):
        handed_over = []

        async def fake_send(message, **kwargs):
            handed_over.append(message["To"])

        monkeypatch.setattr(mailer, "email_allowed", lambda to: (True, ""))
        monkeypatch.setattr(mailer.aiosmtplib, "send", fake_send)

        assert await make_sender().send_email("new@example.org", "Hi", "text") is True
        assert handed_over == ["new@example.org"]

    @pytest.mark.asyncio
    async def test_false_when_a_development_server_blocks_the_address(self, monkeypatch):
        async def must_not_send(message, **kwargs):
            raise AssertionError("a blocked address must never reach the mail server")

        monkeypatch.setattr(mailer, "email_allowed", lambda to: (False, "development server"))
        monkeypatch.setattr(mailer.aiosmtplib, "send", must_not_send)

        assert await make_sender().send_email("real.person@example.org", "Hi", "text") is False


class TestAdminMessages:
    def test_an_invitation_that_left(self):
        assert invitation_message("new@example.org", True) == "Invitation sent to new@example.org."

    def test_an_invitation_that_did_not_leave_says_what_to_do(self):
        message = invitation_message("new@example.org", False)
        assert "could not be sent" in message and "Cancel the invitation" in message
        assert "Invitation sent" not in message

    def test_a_change_to_an_existing_user(self):
        done = "ranger@example.org added to the project"
        assert told_by_email_message(done, True) == f"{done}."
        assert told_by_email_message(done, False) == f"{done}, but the email to tell them could not be sent."
