"""A text that is too long for Telegram is cut, so the alert still arrives.

Telegram refuses a caption over 1024 and a message over 4096 characters. An
alert that is refused is not sent again, and a translation can be a quarter
longer than the English.
"""
import os
import sys

import pytest

_TELEGRAM = os.path.join(
    os.path.dirname(__file__), "..", "..", "services", "notifications-telegram"
)
if _TELEGRAM not in sys.path:
    sys.path.insert(0, _TELEGRAM)

import telegram_client  # noqa: E402

# Lines as in a real alert, with a bold part that must stay whole
LONG = "*99 cameras silent*\n" + "\n".join(f"*Site {i}* · 86194307{i}" for i in range(400))


class _Answer:
    def raise_for_status(self):
        pass


@pytest.fixture
def sent(monkeypatch):
    """What goes to Telegram, instead of sending it."""
    calls = []
    monkeypatch.setattr(
        telegram_client._session, "post",
        lambda url, **kwargs: calls.append(kwargs.get("json") or kwargs["data"]) or _Answer(),
    )
    return calls


def _send(text, photo=None):
    client = telegram_client.TelegramClient.__new__(telegram_client.TelegramClient)
    client.base_url = "https://api.telegram.org/bot1:test"
    client.send_message("123456", text, photo_bytes=photo)


@pytest.mark.parametrize("photo, field, limit", [(b"jpeg", "caption", 1024), (None, "text", 4096)])
def test_a_long_text_is_cut_after_a_whole_line(sent, photo, field, limit):
    _send(LONG, photo)
    text = sent[0][field]
    assert limit - 40 < len(text) <= limit
    *lines, end = text.split("\n")
    assert end == "…"
    assert lines == LONG.split("\n")[:len(lines)]
    assert text.count("*") % 2 == 0


@pytest.mark.parametrize("photo, field, limit", [(b"jpeg", "caption", 1024), (None, "text", 4096)])
def test_a_text_that_fits_is_left_alone(sent, photo, field, limit):
    text = "a" * limit
    _send(text, photo)
    assert sent[0][field] == text
