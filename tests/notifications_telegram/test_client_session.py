"""Every call to Telegram goes over one connection that stays open.

The worker polls Telegram about 360 times an hour. With a new connection per
call, about 1 in 40 was refused ("Connection reset by peer"), on every
server. On a connection kept open none was. So the client has one session,
shared by every client object, because the polling loop makes a new client
each round.
"""
import os
import sys

_TELEGRAM = os.path.join(
    os.path.dirname(__file__), "..", "..", "services", "notifications-telegram"
)
if _TELEGRAM not in sys.path:
    sys.path.insert(0, _TELEGRAM)

import telegram_client  # noqa: E402


class _Answer:
    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True, "result": []}


def _client() -> telegram_client.TelegramClient:
    """A client without the database lookup of the bot token."""
    client = telegram_client.TelegramClient.__new__(telegram_client.TelegramClient)
    client.base_url = "https://api.telegram.org/bot1:test"
    return client


def test_every_call_goes_through_the_shared_session(monkeypatch):
    calls = []
    for method in ("get", "post"):
        monkeypatch.setattr(
            telegram_client._session, method,
            lambda url, method=method, **kwargs: calls.append((method, url.rsplit("/", 1)[1])) or _Answer(),
        )

    # Two client objects, as two rounds of the polling loop make them.
    _client().get_updates(timeout=5)
    other = _client()
    other.check_health()
    other.send_reply("123456", "hello")
    other.send_message("123456", "hello")
    other.send_message("123456", "hello", photo_bytes=b"jpeg")

    assert calls == [
        ("get", "getUpdates"), ("get", "getMe"), ("post", "sendMessage"),
        ("post", "sendMessage"), ("post", "sendPhoto"),
    ]


def test_a_dropped_poll_is_tried_again_and_a_message_is_never_sent_twice():
    retry = telegram_client._session.get_adapter("https://api.telegram.org/").max_retries

    assert (retry.connect, retry.read) == (2, 2)
    # A poll is a GET, a message a POST: only the poll is repeated after a
    # connection broke, when the request may already have arrived.
    assert "GET" in retry.allowed_methods
    assert "POST" not in retry.allowed_methods
    # An answer from Telegram itself (429, 502) is not tried again here.
    assert retry.status == 0
