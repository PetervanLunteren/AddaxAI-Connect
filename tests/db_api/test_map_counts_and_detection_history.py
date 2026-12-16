"""
The detection rate map and the detection history, each against a real
database.

The map counts photo by photo only for a project without an independence
interval. With an interval the counts come from the event query alone, so
the photo-by-photo count is left out of the SQL. Both paths are checked
here, and that the deployment facts are the same in both.

The detection history reads only the photos of its own project.
"""
from types import SimpleNamespace

import pytest

from deployment_db import (
    HOME, at, call_route, execute, make_camera, make_deployment, make_image, make_observation,
    make_project, make_site, offset,
)
from routers import statistics
from utils.preferred_counts import build_site_detection_history

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


def _set_interval(project: int, minutes: int) -> None:
    execute(
        "UPDATE projects SET independence_interval_minutes = :m WHERE id = :p",
        m=minutes, p=project,
    )


async def _map_site(session, project: int):
    """The properties of the one site on the map of this project."""
    result = await call_route(
        statistics.get_detection_rate_map, project_id=project, source="merged",
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    (feature,) = result.features
    return feature.properties


async def test_the_map_counts_events_with_an_interval_and_photos_without(session, admin):
    """Three photos of foxes at one site: one and three foxes within a
    minute, two foxes a day later. Photo by photo that is six foxes. With an
    interval it is two events, counted by their largest group: five."""
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "Pond", HOME), at(1).date(), at(10).date(), HOME)
    make_observation(make_image(cam, dep, at(2)), admin.id, species="fox", count=1)
    make_observation(make_image(cam, dep, at(2, second=30)), admin.id, species="fox", count=3)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="Fox", count=2)

    _set_interval(project, 0)
    by_photo = await _map_site(session, project)
    _set_interval(project, 30)
    by_event = await _map_site(session, project)

    assert (by_photo.detection_count, by_photo.species_counts) == (6, {"fox": 6})
    assert (by_event.detection_count, by_event.species_counts) == (5, {"fox": 5})
    # The deployment facts do not depend on how the photos are counted.
    for fact in ("site_name", "deployment_count", "first_date", "last_date", "trap_nights"):
        assert getattr(by_event, fact) == getattr(by_photo, fact)
    assert by_event.trap_nights > 0


async def test_a_site_without_photos_stays_on_the_map_with_an_interval(session, admin):
    project = make_project()
    cam = make_camera("CAM", project)
    make_deployment(cam, 1, make_site(project, "Pond", HOME), at(1).date(), at(10).date(), HOME)
    _set_interval(project, 30)

    site = await _map_site(session, project)

    assert (site.site_name, site.detection_count, site.species_counts) == ("Pond", 0, {})
    assert site.trap_nights > 0


async def test_the_detection_history_reads_only_its_own_project(session, admin):
    """Another project on the same server saw a wolf in the same week. The
    wolf is no species of this project, so it gets no rows here."""
    project = make_project()
    cam = make_camera("CAM", project)
    pond = make_site(project, "Pond", HOME)
    dep = make_deployment(cam, 1, pond, at(1).date(), at(10).date(), HOME)
    make_observation(make_image(cam, dep, at(2)), admin.id, species="fox")

    other = make_project("Other")
    other_cam = make_camera("OTHER", other)
    far = offset(HOME, north_m=5000)
    other_dep = make_deployment(
        other_cam, 1, make_site(other, "Ridge", far), at(1).date(), at(10).date(), far,
    )
    make_observation(make_image(other_cam, other_dep, at(2)), admin.id, species="wolf")

    history = await build_site_detection_history(
        session, [project], at(1).date(), at(10).date(), occasion_length_days=10,
    )

    assert history["site_ids"] == [pond]
    assert history["matrices"] == {"fox": [[1]]}
