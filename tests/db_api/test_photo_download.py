"""
Downloading photos as a zip: the ticket and the download it stands for.

The page asks for a ticket with its normal login, and the browser then
fetches the zip with that ticket alone. So the ticket request is where
access and the size of the selection are checked, and the ticket must work
once, for the photos that were counted, in their own project.

What goes into the zip, photo by photo, is tested without a database in
tests/api/test_bulk_download_blur.py.
"""
import io
import json
import zipfile
from contextlib import asynccontextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import routers.image_admin as image_admin
from routers.image_admin import (
    AdminImageFilterParams, BulkImageActionRequest, create_download_ticket, download_photos,
)
from shared.models import User
from deployment_db import (
    HOME, at, execute, make_camera, make_deployment, make_image, make_member, make_project, make_site,
)

pytestmark = pytest.mark.asyncio


class FakeRedis:
    """Keeps tickets like Redis does, and can be told to break."""

    def __init__(self):
        self.values = {}
        self.broken = False

    async def set(self, key, value, ex=None):
        if self.broken:
            raise image_admin.RedisError("redis is down")
        self.values[key] = value

    async def getdel(self, key):
        if self.broken:
            raise image_admin.RedisError("redis is down")
        return self.values.pop(key, None)


class FakeStorage:
    """Every photo is in the bucket, with its path as its content."""

    missing: set = set()

    def download_fileobj(self, bucket, path):
        return path.encode()

    def object_size(self, bucket, path):
        if path in self.missing:
            raise image_admin.StorageObjectNotFound(path)
        return len(path.encode())


@pytest.fixture
def redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(image_admin, "redis_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def storage(monkeypatch):
    FakeStorage.missing = set()
    monkeypatch.setattr(image_admin, "StorageClient", FakeStorage)


@pytest.fixture(autouse=True)
def one_session(monkeypatch, session):
    """The download opens a session of its own. Here it gets the test's."""
    @asynccontextmanager
    async def use_test_session():
        yield session

    monkeypatch.setattr(image_admin, "AsyncSessionLocal", use_test_session)


@pytest.fixture
def project():
    """A project that hides nothing, with two photos at Pond and one without a site."""
    project_id = make_project()
    execute("UPDATE projects SET blur_people = false, blur_vehicles = false WHERE id = :p", p=project_id)
    camera = make_camera("CAM-1", project_id)
    pond = make_site(project_id, "Pond", HOME)
    deployment = make_deployment(camera, 1, pond, date(2026, 1, 1), None, HOME)
    photos = [
        make_image(camera, deployment, at(1)),
        make_image(camera, deployment, at(2)),
        make_image(camera, None, at(3)),
    ]
    for number, photo in enumerate(photos):
        execute("UPDATE images SET storage_path = :s WHERE uuid = :u", s=f"photo-{number}", u=photo)
    return project_id


async def a_user(session, project_id, role, email="member@example.org") -> User:
    return await session.get(User, make_member(project_id, role, email=email))


def everything() -> BulkImageActionRequest:
    return BulkImageActionRequest(filters=AdminImageFilterParams())


async def ticket_for(session, project_id, user, body=None):
    return await create_download_ticket(
        body or everything(), project_id=project_id, db=session, current_user=user,
    )


async def the_zip(ticket: str) -> zipfile.ZipFile:
    return (await the_download(ticket))[1]


async def the_download(ticket: str):
    """The file name the browser saves it under, and the zip."""
    response = await download_photos(ticket)
    chunks = [chunk async for chunk in response.body_iterator]
    filename = response.headers["content-disposition"].split('filename="')[1].rstrip('"')
    return filename, zipfile.ZipFile(io.BytesIO(b"".join(chunks)))


async def test_a_ticket_downloads_the_selection_with_a_folder_per_site(session, redis, project):
    admin = await a_user(session, project, "project-admin")

    ticket = await ticket_for(session, project, admin)
    archive = await the_zip(ticket.ticket)

    assert ticket.count == 3
    assert archive.testzip() is None
    # One top folder, named like the zip, with a folder per site inside.
    assert len({name.split("/")[0] for name in archive.namelist()}) == 1
    folders = sorted(name.split("/")[1] for name in archive.namelist())
    assert folders == ["No site", "Pond", "Pond"]
    assert sorted(archive.read(name) for name in archive.namelist()) == [b"photo-0", b"photo-1", b"photo-2"]


async def test_a_ticket_works_once(session, redis, project):
    admin = await a_user(session, project, "project-admin")
    ticket = await ticket_for(session, project, admin)
    await the_zip(ticket.ticket)

    with pytest.raises(HTTPException) as refused:
        await download_photos(ticket.ticket)

    assert refused.value.status_code == 404


async def test_an_unknown_or_expired_ticket_is_refused(session, redis, project):
    # Redis drops a ticket after ten minutes, which leaves the same as never issued.
    with pytest.raises(HTTPException) as refused:
        await download_photos("never-issued")

    assert refused.value.status_code == 404


async def test_a_ticket_waits_ten_minutes_at_most(session, redis, project, monkeypatch):
    # Long enough to read the confirmation window, short enough to go stale.
    kept = {}

    async def remember(key, value, ex=None):
        kept["seconds"] = ex

    monkeypatch.setattr(redis, "set", remember)
    await ticket_for(session, project, await a_user(session, project, "project-admin"))

    assert kept["seconds"] == 600


async def test_the_ticket_says_about_how_large_the_zip_is(session, redis, project):
    # Each fake photo weighs as many bytes as its path: "photo-0" is 7.
    ticket = await ticket_for(session, project, await a_user(session, project, "project-admin"))

    assert ticket.estimated_bytes == 21


async def test_the_estimate_weighs_a_sample_and_counts_them_all(session, redis, project, monkeypatch):
    monkeypatch.setattr(image_admin, "DOWNLOAD_SIZE_SAMPLE", 1)

    ticket = await ticket_for(session, project, await a_user(session, project, "project-admin"))

    assert ticket.estimated_bytes == 21


async def test_without_any_weighed_photo_there_is_no_estimate(session, redis, project):
    FakeStorage.missing = {"photo-0", "photo-1", "photo-2"}

    ticket = await ticket_for(session, project, await a_user(session, project, "project-admin"))

    assert ticket.estimated_bytes is None
    assert ticket.count == 3


async def test_a_viewer_gets_no_ticket(session, redis, project):
    viewer = await a_user(session, project, "project-viewer")

    with pytest.raises(HTTPException) as refused:
        await ticket_for(session, project, viewer)

    assert refused.value.status_code == 403
    assert redis.values == {}


async def test_an_admin_of_another_project_gets_no_ticket(session, redis, project):
    elsewhere = make_project("Elsewhere")
    outsider = await a_user(session, elsewhere, "project-admin")

    with pytest.raises(HTTPException) as refused:
        await ticket_for(session, project, outsider)

    assert refused.value.status_code == 403


async def test_someone_who_lost_admin_cannot_use_a_ticket(session, redis, project):
    admin = await a_user(session, project, "project-admin")
    ticket = await ticket_for(session, project, admin)
    execute("UPDATE project_memberships SET role = 'project-viewer' WHERE user_id = :u", u=admin.id)

    with pytest.raises(HTTPException) as refused:
        await download_photos(ticket.ticket)

    assert refused.value.status_code == 403


async def test_a_switched_off_account_cannot_use_a_ticket(session, redis, project):
    admin = await a_user(session, project, "project-admin")
    ticket = await ticket_for(session, project, admin)
    execute("UPDATE users SET is_active = false WHERE id = :u", u=admin.id)
    await session.refresh(admin)

    with pytest.raises(HTTPException) as refused:
        await download_photos(ticket.ticket)

    assert refused.value.status_code == 403


async def test_more_photos_than_a_zip_holds_is_refused(session, redis, project, monkeypatch):
    monkeypatch.setattr(image_admin, "DOWNLOAD_MAX_IMAGES", 2)
    admin = await a_user(session, project, "project-admin")

    with pytest.raises(HTTPException) as refused:
        await ticket_for(session, project, admin)

    assert refused.value.status_code == 400
    assert "Narrow the filters" in refused.value.detail
    assert redis.values == {}


async def test_exactly_as_many_as_a_zip_holds_is_fine(session, redis, project, monkeypatch):
    monkeypatch.setattr(image_admin, "DOWNLOAD_MAX_IMAGES", 3)
    admin = await a_user(session, project, "project-admin")

    assert (await ticket_for(session, project, admin)).count == 3


async def test_a_selection_without_photos_is_refused(session, redis, project):
    admin = await a_user(session, project, "project-admin")
    nothing = BulkImageActionRequest(filters=AdminImageFilterParams(search="no-such-file"))

    with pytest.raises(HTTPException) as refused:
        await ticket_for(session, project, admin, nothing)

    assert refused.value.status_code == 400


async def test_without_redis_there_is_no_ticket(session, redis, project):
    redis.broken = True
    admin = await a_user(session, project, "project-admin")

    with pytest.raises(HTTPException) as refused:
        await ticket_for(session, project, admin)

    assert refused.value.status_code == 503


async def test_without_redis_a_ticket_cannot_be_used(session, redis, project):
    ticket = await ticket_for(session, project, await a_user(session, project, "project-admin"))
    redis.broken = True

    with pytest.raises(HTTPException) as refused:
        await download_photos(ticket.ticket)

    assert refused.value.status_code == 503


async def test_photos_of_another_project_never_come_along(session, redis, project):
    # Also not when their ids are written into a ticket by hand.
    elsewhere = make_project("Elsewhere")
    foreign_camera = make_camera("CAM-2", elsewhere)
    foreign = make_image(foreign_camera, None, at(5))
    admin = await a_user(session, project, "project-admin")
    ticket = await ticket_for(session, project, admin)
    key = next(iter(redis.values))
    stored = json.loads(redis.values[key])
    stored["image_ids"].append(execute("SELECT id FROM images WHERE uuid = :u", u=foreign))
    redis.values[key] = json.dumps(stored)

    archive = await the_zip(ticket.ticket)

    assert len(archive.namelist()) == 3


async def test_a_photo_deleted_after_the_ticket_is_simply_not_there(session, redis, project):
    admin = await a_user(session, project, "project-admin")
    ticket = await ticket_for(session, project, admin)
    execute("DELETE FROM images WHERE storage_path = 'photo-2'")

    archive = await the_zip(ticket.ticket)

    assert len(archive.namelist()) == 2


async def test_the_zip_is_named_by_the_time_in_the_servers_timezone(session, redis, project):
    # Kiritimati is 14 hours ahead of UTC, so a UTC name would show another day.
    execute("DELETE FROM server_settings")
    execute("INSERT INTO server_settings (timezone) VALUES ('Pacific/Kiritimati')")
    ticket = await ticket_for(session, project, await a_user(session, project, "project-admin"))
    before = datetime.now(ZoneInfo("Pacific/Kiritimati"))

    filename, archive = await the_download(ticket.ticket)

    after = datetime.now(ZoneInfo("Pacific/Kiritimati"))
    assert filename in {f"photos-{moment:%Y-%m-%d-%H%M}.zip" for moment in (before, after)}
    assert {name.split("/")[0] for name in archive.namelist()} == {filename.removesuffix(".zip")}
