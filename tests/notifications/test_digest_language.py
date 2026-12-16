"""
The scheduled emails of a project follow the language of their receiver.

Each job runs as a whole, with the database and the queue stubbed. The
queued email is checked in the fake language (tests/conftest.py), so a text
that skips the translate function fails here, in the subject and in the body.
"""
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import email_report
import excessive_images
import project_inactivity
import reminders
import scheduled_species_reports as species_reports
import sim_expiry
from shared import i18n
from text_format import report_period

PROJECT = "Namibia"
JOBS = (email_report, excessive_images, project_inactivity, reminders, species_reports, sim_expiry)


class Rows:
    """Answers any query with the same rows."""
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *_):
        return self

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def commit(self):
        pass

    def rollback(self):
        raise AssertionError("the job failed, see the log")


@pytest.fixture
def outbox(monkeypatch):
    """Stub the database and the queue of every job. `outbox.rows` is what the
    database answers, `outbox.sent` the queued emails, `outbox.logged` what
    was stored about them."""
    box = SimpleNamespace(rows=[], sent=[], logged=[])

    class Queue:
        def __init__(self, _name):
            pass

        def publish(self, message):
            box.sent.append(message)

    @contextmanager
    def session():
        yield Rows(box.rows)

    for job in JOBS:
        monkeypatch.setattr(job, "RedisQueue", Queue)
        monkeypatch.setattr(job, "get_sync_session", session)
        monkeypatch.setattr(job, "create_notification_log", lambda **kw: box.logged.append(kw) or 1)
        monkeypatch.setattr(job, "get_server_timezone", lambda db: ZoneInfo("UTC"), raising=False)
    return box


def _user(language):
    return SimpleNamespace(
        id=7, email="ranger@example.org", is_superuser=True, language=language,
    )


def _project():
    return SimpleNamespace(
        id=4, name=PROJECT, classification_model="SPECIESNET-v4-0-1-A-v1", label_language="original",
        independence_interval_minutes=30,
    )


def _reminder(box, language, monkeypatch):
    monkeypatch.setattr(reminders, "has_project_access", lambda *_: True)
    reminder = SimpleNamespace(id=1, send_on=date(2026, 8, 9), message="861943", sent_at=None)
    box.rows = [(reminder, _user(language), _project())]
    reminders.send_due_reminders()


def _inactivity(box, language, monkeypatch):
    monkeypatch.setattr(project_inactivity, "is_project_admin", lambda *_: True)
    monkeypatch.setattr(project_inactivity, "_project_received_images", lambda *_: False)
    preference = SimpleNamespace(notification_channels={"project_inactivity": {"enabled": True}})
    box.rows = [(preference, _user(language), _project())]
    project_inactivity.send_project_inactivity_alerts()


def _excessive(box, language, monkeypatch):
    monkeypatch.setattr(excessive_images, "_get_cameras_over_threshold", lambda *_: [dict(
        id=7, site_name="861943", device_id="861943", notes=None, image_count=60,
        first_image="03:04", last_image="14:11", lat=None, lon=None,
    )])
    preference = SimpleNamespace(notification_channels={"excessive_images": {"enabled": True}})
    box.rows = [(preference, _user(language), _project(), "project-admin", None)]
    excessive_images.send_excessive_image_alerts()


def _sim(box, language, monkeypatch):
    camera = SimpleNamespace(id=1, device_id="861943", sim_expiry_date=date(2020, 1, 1), notes=None)
    monkeypatch.setattr(
        sim_expiry, "_load_eligible_admins",
        lambda db: [(7, "ranger@example.org", language, 4, PROJECT)],
    )
    box.rows = [camera]
    sim_expiry.send_sim_expiry_alerts()


def _report(box, language, monkeypatch):
    monkeypatch.setattr(email_report, "get_overview_stats", lambda *_: dict(new_images=10, total_species=1))
    monkeypatch.setattr(email_report, "get_activity_summary", lambda *_: dict(total_detections=10))
    monkeypatch.setattr(email_report, "get_species_distribution", lambda *_, **__: [])
    monkeypatch.setattr(email_report, "get_camera_health_summary", lambda *_: dict(
        total=1, inactive=0, never_reported=0, low_battery_count=0, high_sd_count=0, avg_battery=80, avg_sd=40,
    ))
    preference = SimpleNamespace(notification_channels={"email_report": {"enabled": True, "frequency": "weekly"}})
    box.rows = [(preference, _user(language), _project(), "project-admin", None)]
    email_report.send_weekly_reports()


def _species_report(box, language, monkeypatch):
    monkeypatch.setattr(species_reports, "due_frequencies", lambda today: {"monthly"})
    monkeypatch.setattr(species_reports, "compute_period", lambda *_: (date(2026, 7, 1), date(2026, 7, 31)))
    monkeypatch.setattr(species_reports, "get_site_effort", lambda *_: [
        dict(site_id=1, site_name="861943", trap_nights=31),
    ])
    monkeypatch.setattr(species_reports, "get_site_species_counts", lambda *_: [
        dict(site_id=1, species="861943", count=3),
    ])
    rule = SimpleNamespace(id=3, species=["861943"], frequency="monthly")
    box.rows = [(rule, _user(language), _project(), "project-admin", None)]
    species_reports.send_scheduled_species_reports()


SCHEDULED = [_reminder, _inactivity, _excessive, _sim, _report, _species_report]


@pytest.mark.parametrize("run", SCHEDULED)
def test_every_text_is_translated(run, outbox, fake_language, words_outside, monkeypatch):
    # Dates are not translated texts. Digits here, so any word that is left
    # over is a forgotten one.
    run(outbox, fake_language, monkeypatch)
    (email,) = outbox.sent
    months_and_days = [
        name for context in ("format", "stand-alone")
        for names in (i18n._locale("en").months[context], i18n._locale("en").days[context])
        for width in ("wide", "abbreviated") for name in names[width].values()
    ]
    for text in (email["subject"], email["body_text"]):
        assert words_outside(text, PROJECT, *months_and_days) == []


@pytest.mark.parametrize("run, subject", [
    (_reminder, "Namibia: reminder"),
    (_inactivity, "Namibia - No images received in 48 hours"),
    (_excessive, "Namibia - Excessive image alert ("),
    (_sim, "Namibia - 1 SIM card expiring soon"),
    (_report, "Namibia - Weekly report ("),
    (_species_report, "Namibia - Monthly species report (July 2026)"),
])
def test_english_subject(run, subject, outbox, monkeypatch):
    run(outbox, "en", monkeypatch)
    assert outbox.sent[0]["subject"].startswith(subject)


@pytest.mark.parametrize("run", [_report, _species_report])
def test_the_stored_period_is_english(run, outbox, monkeypatch):
    run(outbox, "nl", monkeypatch)
    stored = outbox.logged[0]["trigger_data"]
    start, end = (date.fromisoformat(stored[key]) for key in ("start_date", "end_date"))
    assert stored["period_label"] == report_period("en", stored["frequency"], start, end)


class TestReportPeriod:
    def test_one_form_per_length(self):
        start, end = date(2026, 1, 1), date(2026, 3, 31)
        assert report_period("en", "daily", start, start) == "Thu, Jan 1, 2026"
        assert report_period("en", "monthly", start, date(2026, 1, 31)) == "January 2026"
        assert report_period("en", "quarterly", start, end) == i18n.format_period(start, end, "en")
        assert report_period("nl", "monthly", start, end) == "januari 2026"
