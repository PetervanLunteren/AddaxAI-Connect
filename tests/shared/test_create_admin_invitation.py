"""The email step of scripts/create_admin_invitation.py, without a database.

The printed registration URL is the result, the email is a convenience: a
server without mail, or one whose mail server refuses, must still end well.
"""
import importlib.util
import os
import smtplib

import pytest

_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "scripts", "create_admin_invitation.py"
)
_spec = importlib.util.spec_from_file_location("create_admin_invitation", _PATH)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

URL = "https://cam.example.org/register?token=abc"
MAIL_VARS = ("MAIL_SERVER", "MAIL_PORT", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_FROM")


@pytest.fixture
def mail_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in MAIL_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _send() -> None:
    script.send_admin_invitation_email("admin@example.org", URL, "cam.example.org")


def _no_smtp(*args: object, **kwargs: object) -> None:
    raise AssertionError("no connection may be made")


def test_no_mail_settings_sends_nothing(mail_env, capsys):
    mail_env.setattr(smtplib, "SMTP", _no_smtp)
    _send()
    assert "No email sent" in capsys.readouterr().out


def test_empty_mail_settings_count_as_none(mail_env, capsys):
    # The playbook passes every variable, empty when the host has none.
    for name in MAIL_VARS:
        mail_env.setenv(name, "")
    mail_env.setenv("MAIL_PORT", "587")
    mail_env.setattr(smtplib, "SMTP", _no_smtp)
    _send()
    assert "No email sent" in capsys.readouterr().out


@pytest.mark.parametrize(
    "error",
    [
        smtplib.SMTPRecipientsRefused({}),
        ConnectionRefusedError("refused"),
        TimeoutError("timed out"),
    ],
)
def test_refusing_mail_server_does_not_stop_the_script(mail_env, capsys, error):
    mail_env.setenv("MAIL_SERVER", "smtp.example.org")
    mail_env.setenv("MAIL_FROM", "noreply@example.org")

    def refuse(*args: object, **kwargs: object) -> None:
        raise error

    mail_env.setattr(smtplib, "SMTP", refuse)
    _send()
    out = capsys.readouterr().out
    assert "No email sent" in out
    assert "Invitation email sent" not in out


def test_username_without_password_still_stops(mail_env):
    mail_env.setenv("MAIL_SERVER", "smtp.example.org")
    mail_env.setenv("MAIL_FROM", "noreply@example.org")
    mail_env.setenv("MAIL_USERNAME", "noreply@example.org")
    with pytest.raises(ValueError):
        _send()
