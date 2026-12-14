"""
The server admin alerts are written per admin, in the admin's language. The
error itself stays English (infra_alert.py).
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import delivery_liveness
import disk_usage_alert
import infra_alert

HOST = "861943"
ERROR = "pg_dump exited with 1"
GB = 1024 ** 3


@pytest.fixture
def two_admins(monkeypatch, fake_language):
    """One English admin and one who reads the fake language."""
    box = SimpleNamespace(sent=[])

    class Queue:
        def __init__(self, _name):
            pass

        def publish(self, message):
            box.sent.append(message)

    admins = [(1, "en@example.org", "en"), (2, "fake@example.org", fake_language)]
    for module in (infra_alert, disk_usage_alert, delivery_liveness):
        monkeypatch.setattr(module, "RedisQueue", Queue)
        monkeypatch.setattr(module, "create_notification_log", lambda **_: 1)
        monkeypatch.setattr(module, "_alert_recipients", lambda: admins)
    monkeypatch.setattr(
        delivery_liveness, "_admin_telegram_chats",
        lambda: [(1, "11", "en"), (2, "22", fake_language)],
    )
    return box


def test_infra_alert(two_admins, monkeypatch, words_outside):
    monkeypatch.setenv("BACKUP_ENABLED", "true")
    monkeypatch.setattr(infra_alert, "_load_status", lambda *_: {
        "status": "error", "timestamp": "2026-08-09", "duration_s": 12, "error": ERROR,
    })
    infra_alert._check_backup(None, HOST, True)
    english, fake = two_admins.sent
    assert english["subject"] == f"{HOST} - Automated backup failed"
    assert "Failure: Automated backup" in english["body_text"]
    assert words_outside(fake["subject"]) == []
    assert words_outside(fake["body_text"], ERROR, " s\n") == []


def test_disk_usage(two_admins, monkeypatch, words_outside):
    monkeypatch.setattr(disk_usage_alert, "_disk_pct_used", lambda: (81.25, 100 * GB, 81 * GB, 19 * GB))
    monkeypatch.setattr(disk_usage_alert, "_load_last_level", lambda _: 0)
    monkeypatch.setattr(disk_usage_alert.redis, "from_url", lambda *_, **__: SimpleNamespace(set=lambda *_: None))
    monkeypatch.setattr(disk_usage_alert.settings, "domain_name", HOST)
    disk_usage_alert.check_disk_usage_and_alert()
    english, fake = two_admins.sent
    assert english["subject"] == f"{HOST} - Disk usage alert (80% crossed)"
    assert words_outside(fake["subject"]) == []
    assert words_outside(fake["body_text"], "GB") == []


@pytest.mark.parametrize("worker", delivery_liveness.WORKERS, ids=lambda worker: worker.name)
def test_worker_down(worker, two_admins, words_outside):
    last_seen = datetime(2026, 8, 9, tzinfo=timezone.utc)
    reason = "no heartbeat"
    delivery_liveness._send_alerts(worker, reason, last_seen, 431, HOST)
    english, fake, english_chat, fake_chat = two_admins.sent
    assert english["subject"] == f"{HOST} - {worker.label} failed"
    assert english_chat["message_text"].startswith(f"*{HOST}: {worker.label} down*\nNo heartbeat.")
    values = (worker.queue or "", reason, "No heartbeat", last_seen.isoformat(), " min")
    assert words_outside(fake["subject"]) == []
    assert words_outside(fake["body_text"], *values) == []
    assert words_outside(fake_chat["message_text"], *values) == []
    assert words_outside(fake_chat["reply_markup"]["inline_keyboard"][0][0]["text"]) == []
