"""
The "last update" line in the sidebar: the newest classified, visible photo
of the project, asked per camera.

It was once one query over all photos, newest first, which read the photos
of every project until one matched. This holds what that query answered.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from deployment_db import (
    HOME, at, call_route, execute, hide, make_camera, make_deployment, make_image, make_project,
    make_site, offset,
)
from routers.statistics import get_last_update

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


def utc(camera_time: datetime) -> str:
    """What the route answers for a camera time. The test server has no
    timezone set, so camera clocks are read as UTC."""
    return camera_time.replace(tzinfo=timezone.utc).isoformat()


async def last_update(session, project: int, **given):
    answer = await call_route(
        get_last_update, project_id=project,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN, **given,
    )
    return answer.last_update


async def test_the_newest_photo_over_the_cameras_of_one_project(session):
    quiet, busy = make_project("Quiet"), make_project("Busy")
    one, two = make_camera("Q1", quiet), make_camera("Q2", quiet)
    make_image(one, None, at(2))
    make_image(two, None, at(5))
    make_image(one, None, at(3))
    make_image(make_camera("B1", busy), None, at(20))

    assert await last_update(session, quiet) == utc(at(5))
    assert await last_update(session, busy) == utc(at(20))


async def test_hidden_and_unclassified_photos_do_not_count(session):
    project = make_project()
    cam = make_camera("CAM", project)
    make_image(cam, None, at(2))
    hide(make_image(cam, None, at(3)))
    pending = make_image(cam, None, at(4))
    execute("UPDATE images SET status = 'pending' WHERE uuid = :u", u=pending)

    assert await last_update(session, project) == utc(at(2))


async def test_a_project_without_photos_has_no_last_update(session):
    project = make_project()
    assert await last_update(session, project) is None
    make_camera("NEW", project)
    assert await last_update(session, project) is None


async def test_the_site_filter_reads_the_site_of_the_deployment(session):
    project = make_project()
    cam = make_camera("CAM", project)
    home = make_site(project, "Home", HOME)
    far = make_site(project, "Far", offset(HOME, east_m=5000))
    first = make_deployment(cam, 1, home, at(1).date(), at(9).date(), HOME)
    second = make_deployment(cam, 2, far, at(10).date(), None, offset(HOME, east_m=5000))
    make_image(cam, first, at(4))
    make_image(cam, second, at(12))

    assert await last_update(session, project, site_ids=str(home)) == utc(at(4))
    assert await last_update(session, project) == utc(at(12))
