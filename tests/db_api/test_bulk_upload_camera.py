"""
Which camera a bulk upload hangs its photos on.

A folder whose photos name their camera goes to that camera. A folder that
goes to a chosen site can name a camera of the project that never sent
anything itself. When it names none, its photos go to the placeholder camera
of that site, which is marked so the app can leave it out.
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from routers import bulk_upload
from routers.bulk_upload import CreateBulkUploadRequest, create_bulk_upload_job
from deployment_db import (
    HOME, at, execute, make_camera, make_image, make_project, make_site, make_user, rows,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def field(monkeypatch):
    """A project with one site, and an admin. The disk check reads the
    server's data disk, which a test has none of."""
    monkeypatch.setattr(bulk_upload, "_check_disk_headroom", lambda upload_bytes: None)
    project = make_project()
    return SimpleNamespace(
        project=project,
        site=make_site(project, "Dune", HOME),
        user=SimpleNamespace(id=make_user(), email="admin@example.org"),
    )


async def upload(session, field, **target):
    """Create an upload, as the form does after the review step."""
    body = CreateBulkUploadRequest(folder_name="card", total_files=1, total_bytes=1, **target)
    return await create_bulk_upload_job(
        project_id=field.project, body=body, user=field.user, db=session,
    )


def cameras() -> list:
    return rows("SELECT id, device_id, is_placeholder FROM cameras ORDER BY id")


async def test_an_upload_to_a_site_without_a_camera_makes_a_placeholder(session, field):
    job = await upload(session, field, site_id=field.site)

    (camera,) = cameras()
    assert camera.device_id == f"bulk-cam-{field.site}"
    assert camera.is_placeholder is True
    assert job.camera_id == camera.id
    assert job.manifest["site_id"] == field.site


async def test_a_second_upload_to_the_site_uses_the_same_placeholder(session, field):
    first = await upload(session, field, site_id=field.site)
    second = await upload(session, field, site_id=field.site)

    assert len(cameras()) == 1
    assert first.camera_id == second.camera_id


async def test_an_upload_of_a_camera_the_app_knows_makes_an_ordinary_camera(session, field):
    await upload(session, field, device_id="WF1")

    (camera,) = cameras()
    assert camera.device_id == "WF1"
    assert camera.is_placeholder is False


async def test_an_upload_to_a_site_for_a_registered_camera(session, field):
    camera = make_camera("INV-1", field.project)

    job = await upload(session, field, site_id=field.site, camera_id=camera)

    assert job.camera_id == camera
    assert job.camera_name == "INV-1"
    assert job.manifest["site_id"] == field.site
    assert [c.device_id for c in cameras()] == ["INV-1"]  # no placeholder made


async def test_a_camera_with_only_sd_card_photos_can_be_chosen_again(session, field):
    camera = make_camera("INV-1", field.project)
    execute("UPDATE images SET origin = 'bulk' WHERE uuid = :u", u=make_image(camera, None, at(1)))

    job = await upload(session, field, site_id=field.site, camera_id=camera)

    assert job.camera_id == camera


async def refused(session, field, camera: int) -> bool:
    with pytest.raises(HTTPException) as error:
        await upload(session, field, site_id=field.site, camera_id=camera)
    return error.value.status_code == 400 and len(rows("SELECT 1 FROM bulk_upload_jobs")) == 0


async def test_a_camera_that_sent_a_photo_itself_is_refused(session, field):
    camera = make_camera("LIVE-1", field.project)
    make_image(camera, None, at(1))  # a live photo

    assert await refused(session, field, camera)


async def test_a_camera_that_sent_a_daily_report_is_refused(session, field):
    camera = make_camera("LIVE-2", field.project)
    execute("INSERT INTO camera_health_reports (camera_id, reported_at) VALUES (:c, :t)", c=camera, t=at(1))

    assert await refused(session, field, camera)


async def test_a_retired_camera_is_refused(session, field):
    camera = make_camera("OLD-1", field.project)
    execute("UPDATE cameras SET retired_at = now() WHERE id = :c", c=camera)

    assert await refused(session, field, camera)


async def test_a_placeholder_camera_is_refused(session, field):
    camera = make_camera("bulk-cam-99", field.project, placeholder=True)

    assert await refused(session, field, camera)


async def test_a_camera_of_another_project_is_refused(session, field):
    camera = make_camera("ELSE-1", make_project("Texel"))

    assert await refused(session, field, camera)
