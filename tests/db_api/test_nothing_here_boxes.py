"""
A box the species model saw no animal in counts in no statistic.

The detector drew the box with a high score, and the species model answered
"blank" or "false detection" with a high score too. No threshold hides such
a box, so the rule of shared/classification_visibility.py has to. A photo
with only such boxes is an empty photo.
"""
import os
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from deployment_db import (
    HOME, at, call_route, engine, make_camera, make_deployment, make_detection, make_image,
    make_project, make_site,
)
from routers import statistics
from shared.independence_filter import get_independent_species_counts
from utils.preferred_counts import (
    get_naive_occupancy,
    get_preferred_species_counts,
    get_preferred_total_species_count,
    get_preferred_unique_species,
)

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "services", "notifications"))
import report_stats  # noqa: E402
from scheduled_species_reports import get_site_species_counts  # noqa: E402

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)
FIRST, LAST = at(1).date(), at(28).date()
NOTHING_HERE = ["blank", "false_detection", "empty", "vide"]


@pytest.fixture
def project():
    """One hare, one photo per word for "no animal in this box", and one
    photo with a hare next to such a box."""
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)

    make_detection(make_image(cam, dep, at(2)), species="hare")
    for day, label in enumerate(NOTHING_HERE, start=3):
        make_detection(make_image(cam, dep, at(day)), species=label, species_confidence=0.99)
    both = make_image(cam, dep, at(10))
    make_detection(both, species="hare")
    make_detection(both, species="blank", species_confidence=0.99)
    return project


async def test_species_counts_and_lists(session, project):
    counts = await get_preferred_species_counts(session, [project])
    assert {row["species"]: row["count"] for row in counts} == {"hare": 2}
    assert await get_preferred_unique_species(session, [project]) == ["hare"]
    assert await get_preferred_total_species_count(session, [project]) == 1


async def test_independent_events(session, project):
    counts = await get_independent_species_counts(session, [project], 30)
    assert {row["species"] for row in counts} == {"hare"}


async def test_the_photos_are_empty_photos(session, project):
    status = await call_route(
        statistics.get_pipeline_status, project_id=project,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    assert (status.animal_count, status.empty_count) == (2, len(NOTHING_HERE))


async def test_occupancy(session, project):
    rows, _sites = await get_naive_occupancy(session, [project], at(1), at(28))
    assert [row["species"] for row in rows] == ["hare"]


async def test_the_email_report(project):
    with Session(engine) as db:
        overview = report_stats.get_overview_stats(db, project, FIRST, LAST)
        species = report_stats.get_species_distribution(db, project, FIRST, LAST)
    assert overview["total_species"] == 1
    assert {row["species"]: row["count"] for row in species} == {"hare": 2}


@pytest.mark.parametrize("interval", [0, 30], ids=["photo by photo", "independent events"])
async def test_the_species_report(project, interval):
    with Session(engine) as db:
        counts = get_site_species_counts(db, project, interval, ["hare", *NOTHING_HERE], FIRST, LAST)
    assert {row["species"] for row in counts} == {"hare"}
