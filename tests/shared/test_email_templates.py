"""
Every email template, with sample values.

A new template needs a sample here. Each sample is rendered in English, and in
the fake language (tests/conftest.py) to find text that does not go through
the translate function. A template with branches has a sample per branch.
"""
import re
from datetime import date

import pytest

from shared import colors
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



def report_cameras(problems):
    """The camera part of a project report, healthy or with every problem."""
    names = [dict(name=CAMERA, battery=12, sd_percent=96)] * problems
    return dict(
        total=1200, inactive=problems, avg_battery=80, avg_sd=40, never_reported=problems,
        low_battery_count=problems, high_sd_count=problems,
        low_battery_cameras=names, high_sd_cameras=names, inactive_cameras=names,
        never_reported_cameras=names,
    )


def species_block(**changes):
    return {**dict(
        label="Wolf", total=12, delta=3, sites_detected=1, active_sites=2, unassigned_count=2,
        zero_sites=1, zero_sites_trap_nights=1400,
        rows=[
            dict(site_name=SITE, count=10, trap_nights=7, rate_per_100=142.9),
            dict(site_name=SITE, count=2, trap_nights=0, rate_per_100=None),
        ],
    ), **changes}


def species_report(interval_minutes, no_prior_effort):
    return dict(
        project_name=PROJECT, project_url=URL, settings_url=URL, title="Wolf", period="Sun",
        active_sites=2, combined=dict(total=12, delta=None if no_prior_effort else -3),
        species_blocks=[
            species_block(),
            species_block(rows=[], zero_sites=2, delta=None),
            species_block(active_sites=0),
        ],
        methods=dict(
            interval_minutes=interval_minutes, trap_nights_total=1400, prev_trap_nights_total=700,
            effort_change_pct=12.5, effort_warning=not no_prior_effort,
            no_prior_effort=no_prior_effort, inactive_sites=1,
        ),
    )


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
    *(("email_report.html", dict(
        project_name=PROJECT, project_url=URL, settings_url=URL, title="Wolf", period="Sun",
        stats=dict(new_images=1234, detections=56, species_count=7),
        species=[dict(species="Wolf", count=1234)], cameras=report_cameras(problems),
    )) for problems in (0, 4)),
    ("scheduled_species_report.html", species_report(30, False)),
    ("scheduled_species_report.html", species_report(0, True)),
    ("excessive_images_alert.html", dict(
        project_name=PROJECT, day=DAY, camera_count=1, threshold=50, images_url=URL, settings_url=URL,
        cameras=[dict(
            id=7, site_name=SITE, device_id=CAMERA, notes=NOTE, image_count=1234,
            first_image="03:04", last_image="14:11", lat=1.5, lon=2.5,
        )],
    )),
    ("project_inactivity_alert.html", dict(project_name=PROJECT, day=DAY, dashboard_url=URL, settings_url=URL)),
    ("project_reminder.html", dict(project_name=PROJECT, send_on=DAY, message=NOTE, settings_url=URL)),
    ("sim_expiry_alert.html", dict(
        project_name=PROJECT, run_date=DAY, threshold=DAY, camera_count=4, cameras_url=URL, settings_url=URL,
        cameras=[
            dict(name=CAMERA, device_id=CAMERA, sim_expiry_date=DAY, days_until=days, status=status, notes=NOTE)
            for days, status in ((-3, "expired"), (0, "expired"), (1, "expiring_soon"), (45, "upcoming"))
        ],
    )),
    ("disk_usage_alert.html", dict(
        hostname=EMAIL, threshold=80, pct=81.2, total_gb="90 GB", used_gb="80 GB", free_gb="10 GB",
    )),
    # The error stays English, "Wolf" stands for it
    *(("infra_alert.html", dict(
        hostname=EMAIL, feature="Automated backup", timestamp=timestamp, duration_s=12,
        extra_fields=[("Queue depth", "431")], error_msg="Wolf", health_url=URL,
    )) for timestamp in ("2026-08-09", None)),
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


def test_every_template_has_a_sample():
    names = {path.name for path in TEMPLATE_DIR.glob("*.html")}
    assert names - {"base_email.html", "_macros.html"} == {name for name, _ in SAMPLES}


@pytest.mark.parametrize("name, values", SAMPLES, ids=IDS)
def test_english(name, values):
    html, text = render_email(name, language="en", **values)
    assert "AddaxAI Connect" in text
    # A placeholder or a Python value that ended up in the text
    for leftover in ("%(", "{{", "None", "Markup", "&lt;strong"):
        assert leftover not in html


def test_no_template_types_a_brand_color():
    """The brand and alert colours have one home, shared/colors.py."""
    ours = {colors.BRAND, colors.BRAND_LIGHT, colors.BRAND_TINT, colors.ALERT, colors.ALERT_TINT}
    for path in TEMPLATE_DIR.glob("*.html"):
        typed = set(re.findall(r"#[0-9a-f]{6}", path.read_text().lower()))
        assert not typed & ours, path.name


@pytest.mark.parametrize("name, values", SAMPLES, ids=IDS)
def test_no_style_misses_its_color(name, values):
    """Jinja prints nothing for a misspelled name, and the colour is gone."""
    html, _ = render_email(name, language="en", **values)
    assert not re.search(r"(color|background|solid)\s*:?\s*(;|\"|')", html)
    assert colors.BRAND in html


@pytest.mark.parametrize("name, values", SAMPLES, ids=IDS)
def test_every_text_goes_through_the_translate_function(name, values, fake_language, words_outside):
    html, text = render_email(name, language=fake_language, **values)
    title = html.split("<title>")[1].split("</title>")[0].replace("&lt;", "<").replace("&gt;", ">")
    names = (PROJECT, EMAIL, SITE, NOTE, "Wolf", "GB", " s\n", format_date(DAY, fake_language), "Sun")
    assert words_outside(text, *names) == []
    assert words_outside(title, *names) == []
