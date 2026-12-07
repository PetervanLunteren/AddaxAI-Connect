"""
Who gets a camera reference photo or a project cover image.

A reference photo shows where a camera hangs, so it follows the camera: the
members of its project, and for a viewer limited to some sites only the
cameras at those sites. A cover follows its project. Nobody else gets either,
and there is no other way to the files (addax-audit #12, finding 1).
"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deployment_db import (
    HOME, at, make_camera, make_deployment, make_member, make_project, make_site, offset,
    execute,
)
from auth.project_access import get_accessible_project_ids
from routers import camera_reference_images, project_images
from routers.camera_reference_images import (
    get_camera_reference_image, get_camera_reference_thumbnail,
)
from routers.project_images import get_project_image, get_project_thumbnail

pytestmark = pytest.mark.asyncio

PHOTO = b"\xff\xd8 the tree the camera hangs on"
THUMB = b"\xff\xd8 small"


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(camera_reference_images, "REFERENCE_IMAGES_DIR", str(tmp_path))
    monkeypatch.setattr(project_images, "PROJECT_IMAGES_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def setup(folders):
    """One project with a camera at the pond and a camera at the meadow, both
    with a reference photo, and a cover image."""
    project = make_project()
    pond = make_site(project, "Pond", HOME)
    meadow = make_site(project, "Meadow", offset(HOME, east_m=900))
    cams = {}
    for name, site, point in (("POND", pond, HOME), ("MEADOW", meadow, offset(HOME, east_m=900))):
        cam = make_camera(name, project)
        make_deployment(cam, 1, site, at(1).date(), None, point)
        execute(
            "UPDATE cameras SET reference_image_path = :i, reference_thumbnail_path = :t WHERE id = :c",
            i=f"camera_{cam}.jpg", t=f"camera_{cam}_thumb.jpg", c=cam,
        )
        (folders / f"camera_{cam}.jpg").write_bytes(PHOTO)
        (folders / f"camera_{cam}_thumb.jpg").write_bytes(THUMB)
        cams[name] = cam
    execute(
        "UPDATE projects SET image_path = :i, thumbnail_path = :t WHERE id = :p",
        i=f"project_{project}.jpg", t=f"project_{project}_thumb.jpg", p=project,
    )
    (folders / f"project_{project}.jpg").write_bytes(PHOTO)
    (folders / f"project_{project}_thumb.jpg").write_bytes(THUMB)
    return SimpleNamespace(project=project, pond=pond, meadow=meadow, **cams)


def member(project, site_ids=None, email="member@example.org"):
    return SimpleNamespace(
        id=make_member(project, "project-viewer", site_ids, email), is_superuser=False,
    )


async def camera_photo(session, user, camera_id, route=get_camera_reference_image):
    projects = await get_accessible_project_ids(user, session)
    return await route(camera_id, projects, session, user)


async def cover(session, user, project_id, route=get_project_image):
    projects = await get_accessible_project_ids(user, session)
    return await route(project_id, projects, session, user)


async def refused(call) -> int:
    with pytest.raises(HTTPException) as exc:
        await call
    return exc.value.status_code


async def test_a_member_gets_the_photo_and_its_thumbnail(session, setup):
    user = member(setup.project)

    assert (await camera_photo(session, user, setup.POND)).body == PHOTO
    assert (await camera_photo(session, user, setup.POND, get_camera_reference_thumbnail)).body == THUMB


async def test_a_member_of_another_project_gets_nothing(session, setup):
    outsider = member(make_project("Elsewhere"), email="outsider@example.org")

    assert await refused(camera_photo(session, outsider, setup.POND)) == 403
    assert await refused(camera_photo(session, outsider, setup.POND, get_camera_reference_thumbnail)) == 403


async def test_a_viewer_limited_to_one_site_gets_only_the_cameras_there(session, setup):
    viewer = member(setup.project, site_ids=[setup.pond])

    assert (await camera_photo(session, viewer, setup.POND)).body == PHOTO
    assert await refused(camera_photo(session, viewer, setup.MEADOW)) == 404
    assert await refused(camera_photo(session, viewer, setup.MEADOW, get_camera_reference_thumbnail)) == 404


async def test_a_camera_without_a_photo_and_a_camera_that_is_not_there(session, setup):
    user = member(setup.project)
    bare = make_camera("BARE", setup.project)

    assert await refused(camera_photo(session, user, bare)) == 404
    assert await refused(camera_photo(session, user, 999_999)) == 404


async def test_a_member_gets_the_cover_and_its_thumbnail(session, setup):
    user = member(setup.project)

    assert (await cover(session, user, setup.project)).body == PHOTO
    assert (await cover(session, user, setup.project, get_project_thumbnail)).body == THUMB


async def test_a_viewer_limited_to_some_sites_still_gets_the_cover(session, setup):
    viewer = member(setup.project, site_ids=[setup.pond])

    assert (await cover(session, viewer, setup.project)).body == PHOTO


async def test_a_member_of_another_project_gets_no_cover(session, setup):
    outsider = member(make_project("Elsewhere"), email="outsider@example.org")

    assert await refused(cover(session, outsider, setup.project)) == 403
    assert await refused(cover(session, outsider, setup.project, get_project_thumbnail)) == 403
