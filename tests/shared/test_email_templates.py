"""
Every email template, with sample values.

A new template needs a sample here. Each sample is rendered in English, and in
the fake language (tests/conftest.py) to find text that does not go through
the translate function. A template with branches has a sample per branch.
"""
from datetime import date

import pytest

from shared.email_renderer import TEMPLATE_DIR, render_email
from shared.i18n import format_date

URL = "https://connect.example.org/x"
DAY = date(2026, 8, 9)

# Names and messages from users, which are never translated. One string per
# value, so `words_outside` can take them out again.
PROJECT = "Namibia <north>"
EMAIL = "ranger@example.org"
SITE = "Waterhole"
CAMERA = "861943071"
NOTE = "bring tape"

# (template, values)
SAMPLES = [
    ("detection_alert.html", dict(
        project_name=PROJECT, species_display="Wolf", site_label=SITE, time_label="14:30:00",
        date_label="Sun", count=2, confidence_label="90%", images_url=URL, settings_url=URL,
    )),
    ("email_verification.html", dict(verification_url=URL, expiry_hours=24)),
    ("password_reset.html", dict(reset_url=URL, expiry_hours=1)),
    ("project_invitation.html", dict(
        project_name=PROJECT, role="Wolf", inviter_email=EMAIL, registration_url=URL,
        expiry_days=7, restricted_site_names=[SITE, CAMERA],
    )),
    ("project_assignment.html", dict(
        project_name=PROJECT, role="Wolf", inviter_email=EMAIL, login_url=URL,
        restricted_site_names=[SITE],
    )),
    ("project_role_change.html", dict(
        project_name=PROJECT, old_role="Wolf", new_role="Wolf", changer_email=EMAIL, login_url=URL,
    )),
    ("server_admin_invitation.html", dict(inviter_email=EMAIL, registration_url=URL, expiry_days=7)),
    ("server_admin_promotion.html", dict(promoter_email=EMAIL, login_url=URL)),
    # The worker writes the texts that Telegram shows too: "Wolf" stands for
    # them here, see tests/notifications for the texts themselves
    ("camera_alert.html", dict(
        project_name=PROJECT, headline="Wolf", run_date=DAY, cameras_url=URL, settings_url=URL,
        cameras=[dict(site=SITE, name=CAMERA, value_label="14%")],
    )),
    ("theft_watch_person.html", dict(
        project_name=PROJECT, site_label=SITE, time_label="14:30:00", date_label="Sun", reason="Wolf",
        images_url=URL, settings_url=URL,
    )),
    ("theft_watch_silence.html", dict(
        project_name=PROJECT, headline="Wolf", images_url=URL, settings_url=URL,
        cameras=[dict(site=SITE, name=CAMERA, value_label="Wolf", nearby_label="Wolf")],
    )),
    # The mailer translates these two, see tests/api/test_mailer_language.py
    ("two_factor_notice.html", dict(heading="Wolf", message="Wolf", login_url=URL)),
    ("labels_removed.html", dict(
        project_name=PROJECT, labels=["Wolf"], rules_updated=1, rules_deleted=2, notifications_url=URL,
    )),
    ("service_tasks_assigned.html", dict(
        project_name=PROJECT, assigner_email=EMAIL, service_url=URL, tasks=[
            dict(site_name=SITE, camera_label=CAMERA, actions=["Cleaning", "Repair"], due_date=DAY, note=NOTE),
            dict(site_name=None, camera_label=CAMERA, actions=["Other"], due_date=None, note=None),
        ],
    )),
]
IDS = [f"{name}-{index}" for index, (name, _) in enumerate(SAMPLES)]


# Templates that are still English. Empty when phase 4 of the translations is done.
NOT_CONVERTED = {
    "disk_usage_alert.html", "email_report.html", "excessive_images_alert.html",
    "infra_alert.html", "project_inactivity_alert.html", "project_reminder.html",
    "scheduled_species_report.html", "sim_expiry_alert.html",
}


def test_every_template_has_a_sample():
    names = {path.name for path in TEMPLATE_DIR.glob("*.html")}
    assert names - {"base_email.html", "_macros.html"} - NOT_CONVERTED == {name for name, _ in SAMPLES}


@pytest.mark.parametrize("name, values", SAMPLES, ids=IDS)
def test_english(name, values):
    html, text = render_email(name, language="en", **values)
    assert "AddaxAI Connect" in text
    # A placeholder or a Python value that ended up in the text
    for leftover in ("%(", "{{", "None", "Markup", "&lt;strong"):
        assert leftover not in html


@pytest.mark.parametrize("name, values", SAMPLES, ids=IDS)
def test_every_text_goes_through_the_translate_function(name, values, fake_language, words_outside):
    html, text = render_email(name, language=fake_language, **values)
    title = html.split("<title>")[1].split("</title>")[0].replace("&lt;", "<").replace("&gt;", ">")
    names = (PROJECT, EMAIL, SITE, NOTE, "Wolf", format_date(DAY, fake_language), "Sun")
    assert words_outside(text, *names) == []
    assert words_outside(title, *names) == []
