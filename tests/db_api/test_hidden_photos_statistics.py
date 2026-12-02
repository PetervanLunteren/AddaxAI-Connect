"""
A hidden photo counts in no statistic, whatever the independence interval.

The photo-by-photo helpers (interval 0) once left the hidden rule out, so
hiding a photo removed it from a chart only on projects with an interval.
The email reports and a few single queries had the same gap. Which photos
count is decided in shared/counted_images.py.
"""
import os
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from deployment_db import (
    HOME, at, call_route, engine, hide, make_camera, make_deployment, make_detection, make_image,
    make_observation, make_project, make_site,
)
from routers import statistics
from routers.live_feed import get_live_feed
from shared.independence_filter import get_independent_species_counts
from utils.preferred_counts import (
    get_preferred_daily_trend,
    get_preferred_hourly_activity,
    get_preferred_species_counts,
    get_preferred_species_first_dates,
    get_preferred_total_species_count,
    get_preferred_unique_species,
)

# The email reports live in the notifications service. Appended, so the
# API's own packages keep winning; the two services share no module name.
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "services", "notifications"))
import report_stats  # noqa: E402
from scheduled_species_reports import get_site_species_counts  # noqa: E402

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)
FIRST, LAST = at(1).date(), at(28).date()

VISIBLE = {"fox", "hare", "vehicle"}


@pytest.fixture
def project(admin):
    """Three visible photos and three hidden ones, one of each kind a
    statistic reads: checked by a person, an AI species, an AI person or
    vehicle. Every hidden photo carries a label no visible photo has."""
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)

    make_observation(make_image(cam, dep, at(2)), admin.id, species="fox")
    make_detection(make_image(cam, dep, at(3)), species="hare")
    make_detection(make_image(cam, dep, at(4)), category="vehicle")

    for day, label in ((5, "dog"), (6, "deer"), (7, "person")):
        photo = make_image(cam, dep, at(day))
        if label == "dog":
            make_observation(photo, admin.id, species="dog")
        elif label == "deer":
            make_detection(photo, species="deer")
        else:
            make_detection(photo, category="person")
        hide(photo)
    return project


async def test_species_counts_leave_hidden_photos_out(session, project):
    counts = await get_preferred_species_counts(session, [project])
    assert {row["species"]: row["count"] for row in counts} == dict.fromkeys(VISIBLE, 1)


async def test_the_threshold_preview_leaves_hidden_photos_out(session, project):
    counts = await get_preferred_species_counts(session, [project], detection_threshold=0.1)
    assert {row["species"] for row in counts} == VISIBLE


async def test_species_lists_leave_hidden_photos_out(session, project):
    assert set(await get_preferred_unique_species(session, [project])) == VISIBLE
    assert await get_preferred_total_species_count(session, [project]) == len(VISIBLE)
    first_dates = await get_preferred_species_first_dates(session, [project])
    assert {row["species"] for row in first_dates} == VISIBLE


async def test_activity_and_trend_leave_hidden_photos_out(session, project):
    hours = await get_preferred_hourly_activity(session, [project])
    assert sum(row["count"] for row in hours) == len(VISIBLE)
    trend = await get_preferred_daily_trend(session, [project])
    assert {row["date"] for row in trend} == {at(day).date().isoformat() for day in (2, 3, 4)}


async def test_the_interval_does_not_change_which_photos_count(session, project):
    by_photo = await get_preferred_species_counts(session, [project])
    by_event = await get_independent_species_counts(session, [project], 30)
    assert {row["species"] for row in by_photo} == {row["species"] for row in by_event} == VISIBLE


async def test_the_occupancy_window_ends_at_the_last_visible_photo(session, project, monkeypatch):
    """Without dates the detection matrix spans the project's photos. A
    hidden photo, often one with a wrong clock, must not stretch it."""
    spans = []

    async def matrix(**kwargs):
        spans.append((kwargs["start_date"], kwargs["end_date"]))
        return {}

    monkeypatch.setattr(statistics, "build_site_detection_matrix", matrix)
    await call_route(
        statistics.get_naive_occupancy_endpoint, project_id=project, source="merged",
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    assert spans == [(at(2).date(), at(4).date())]


async def test_the_confidence_distribution_leaves_hidden_photos_out(session, project):
    bins = await call_route(
        statistics.get_confidence_distribution, project_id=project,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    # Two visible AI boxes, the hare and the vehicle. The fox was seen by a person.
    assert sum(b.count for b in bins) == 2


async def test_the_live_feed_leaves_hidden_photos_out(session, project):
    feed = await call_route(
        get_live_feed, project_id=project, limit=50,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    assert len([item for item in feed if item.kind == "image"]) == len(VISIBLE)


async def test_the_email_report_leaves_hidden_photos_out(project):
    with Session(engine) as db:
        overview = report_stats.get_overview_stats(db, project, FIRST, LAST)
        species = report_stats.get_species_distribution(db, project, FIRST, LAST)
        notable = report_stats.get_notable_detections(db, project, FIRST, LAST)
        activity = report_stats.get_activity_summary(db, project, FIRST, LAST)
        timeline = report_stats.get_images_timeline(db, project, FIRST, LAST)

    assert (overview["total_images"], overview["new_images"]) == (3, 3)
    assert (overview["total_species"], overview["new_species"]) == (3, 3)
    assert {row["species"]: row["count"] for row in species} == dict.fromkeys(VISIBLE, 1)
    assert [row["species"] for row in notable] == ["hare"]
    assert activity["total_detections"] == len(VISIBLE)
    assert [row["date"] for row in timeline] == [at(day).date().isoformat() for day in (2, 3, 4)]


@pytest.mark.parametrize("interval", [0, 30], ids=["photo by photo", "independent events"])
async def test_the_species_report_leaves_hidden_photos_out(project, interval):
    labels = ["fox", "hare", "vehicle", "dog", "deer", "person"]
    with Session(engine) as db:
        counts = get_site_species_counts(db, project, interval, labels, FIRST, LAST)
    assert {row["species"] for row in counts} == VISIBLE
