"""
A hidden photo counts in no statistic, whatever the independence interval.

The photo-by-photo helpers (interval 0) once left the hidden rule out, so
hiding a photo removed it from a chart only on projects with an interval.
"""
import pytest

from deployment_db import (
    HOME, at, hide, make_camera, make_deployment, make_detection, make_image,
    make_observation, make_project, make_site,
)
from shared.independence_filter import get_independent_species_counts
from utils.preferred_counts import (
    get_preferred_daily_trend,
    get_preferred_hourly_activity,
    get_preferred_species_counts,
    get_preferred_species_first_dates,
    get_preferred_total_species_count,
    get_preferred_unique_species,
)

pytestmark = pytest.mark.asyncio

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
