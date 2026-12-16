"""
Images per day for the dashboard: every day up to today, also the empty ones.

The endpoint once returned only the days that had images. The tile "Images
this week" adds up the last seven, so a project whose cameras had stopped
weeks ago still showed images this week.
"""
from types import SimpleNamespace

import pytest

from deployment_db import HOME, at, call_route, day, make_camera, make_deployment, make_image, make_project, make_site
from routers import statistics

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


@pytest.fixture
def add_image():
    """add_image(when): one more image of the project."""
    project = make_project()
    camera = make_camera("CAM", project)
    deployment = make_deployment(camera, 1, make_site(project, "A", HOME), day(1), None, HOME)

    def add(when):
        make_image(camera, deployment, when)

    add.project = project
    return add


async def _timeline(session, monkeypatch, project: int, today: int) -> list[tuple[str, int]]:
    async def now(_db):
        return at(today, hour=15)

    monkeypatch.setattr(statistics, "_server_now", now)
    points = await call_route(
        statistics.get_images_timeline, project_id=project, days=10,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )
    return [(point.date, point.count) for point in points]


async def test_every_day_is_there_and_an_empty_day_is_zero(session, monkeypatch, add_image):
    for when in (at(18), at(18, hour=23), at(20), at(28, hour=0)):
        add_image(when)
    expected = {18: 2, 20: 1, 28: 1}
    assert await _timeline(session, monkeypatch, add_image.project, today=28) == [
        (day(n).isoformat(), expected.get(n, 0)) for n in range(18, 29)
    ]


async def test_a_project_that_stopped_has_no_images_this_week(session, monkeypatch, add_image):
    add_image(at(19))
    points = await _timeline(session, monkeypatch, add_image.project, today=28)
    assert sum(count for _day, count in points) == 1
    assert [count for _day, count in points[-7:]] == [0] * 7


async def test_a_camera_clock_in_the_future_adds_no_day(session, monkeypatch, add_image):
    add_image(at(29))
    points = await _timeline(session, monkeypatch, add_image.project, today=28)
    assert points[-1] == (day(28).isoformat(), 0)
    assert len(points) == 11
