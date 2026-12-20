"""Adding cameras with an API key (v1.py).

A key with the permission adds cameras to a project, by the rules of the
form and the CSV import: one camera in service per camera ID. It never
changes, moves or removes a camera. Sending the same list again is safe.
"""
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from deployment_db import execute, make_camera, make_project, rows
import v1
from auth.api_keys import CAMERAS_ADD
from v1 import AddCameras, NewCamera, add_cameras

pytestmark = pytest.mark.asyncio


def key(project=None):
    """What the route reads of a key. That it has cameras:add is checked
    before the route (require_scope)."""
    return SimpleNamespace(id=1, name="Fleet platform", project_id=project, scopes=[CAMERAS_ADD])


async def add(session, api_key, *camera_ids, project_id=None, **fields):
    body = AddCameras(project_id=project_id, cameras=[NewCamera(camera_id=c, **fields) for c in camera_ids])
    return (await add_cameras(body=body, key=api_key, db=session)).results


def outcome(results):
    return [(r.camera_id, r.result) for r in results]


async def test_a_camera_is_added_as_the_form_adds_it(session):
    project = make_project()
    [result] = await add(
        session, key(project), "  861943071188840 ",
        sim_expiry_date=date(2027, 3, 1), tags=["North", "north "], custom_fields={"ICCID": "8931"},
    )

    assert (result.camera_id, result.result) == ("861943071188840", "added")
    [camera] = rows("SELECT * FROM cameras")
    assert camera["id"] == result.id
    assert (camera["device_id"], camera["project_id"], camera["status"]) == ("861943071188840", project, "inventory")
    assert (camera["sim_expiry_date"], camera["tags"], camera["custom_fields"], camera["notes"]) == (
        date(2027, 3, 1), ["north"], {"ICCID": "8931"}, "")


async def test_sending_the_same_list_again_changes_nothing(session):
    project = make_project()
    first = await add(session, key(project), "A", "B", custom_fields={"Owner": "first"})
    again = await add(session, key(project), "A", "B", "C", custom_fields={"Owner": "second"})

    assert outcome(again) == [("A", "exists"), ("B", "exists"), ("C", "added")]
    assert [r.id for r in again[:2]] == [r.id for r in first]
    owners = {r["device_id"]: r["custom_fields"]["Owner"] for r in rows("SELECT * FROM cameras")}
    assert owners == {"A": "first", "B": "first", "C": "second"}


async def test_the_same_id_twice_in_one_call(session):
    project = make_project()
    assert outcome(await add(session, key(project), "A", "A")) == [("A", "added"), ("A", "exists")]
    assert len(rows("SELECT id FROM cameras")) == 1


async def test_a_camera_of_another_project_is_refused_without_naming_it(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    make_camera("TAKEN", texel)

    results = await add(session, key(griend), "TAKEN", "FREE")

    assert outcome(results) == [("TAKEN", "refused"), ("FREE", "added")]
    assert "another project" in results[0].reason
    assert "Texel" not in results[0].reason
    assert rows("SELECT project_id FROM cameras WHERE device_id = 'TAKEN'") == [{"project_id": texel}]


async def test_a_retired_camera_does_not_block(session):
    """That is how a device moves to another project."""
    griend, texel = make_project("Griend"), make_project("Texel")
    old = make_camera("MOVED", griend)
    execute("UPDATE cameras SET retired_at = now() WHERE id = :i", i=old)
    assert outcome(await add(session, key(texel), "MOVED")) == [("MOVED", "added")]


async def test_two_requests_at_once(session, monkeypatch):
    """Both look, both see no camera, both insert. The unique index refuses
    the second, and it answers as if it had looked a moment later."""
    project = make_project()
    real = v1.camera_in_service
    looked = []

    async def other_request_wins(db, device_id):
        if not looked:
            looked.append(device_id)
            make_camera(device_id, project)  # the other request, committed
            return None
        return await real(db, device_id)
    monkeypatch.setattr(v1, "camera_in_service", other_request_wins)

    results = await add(session, key(project), "RACE", "NEXT")

    assert outcome(results) == [("RACE", "exists"), ("NEXT", "added")]
    assert len(rows("SELECT id FROM cameras WHERE device_id = 'RACE'")) == 1


async def test_a_project_key_adds_to_its_own_project_only(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    assert outcome(await add(session, key(griend), "A", project_id=griend)) == [("A", "added")]
    with pytest.raises(HTTPException) as refused:
        await add(session, key(griend), "B", project_id=texel)
    assert refused.value.status_code == 403
    assert len(rows("SELECT id FROM cameras")) == 1


async def test_a_server_key_names_the_project(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    assert outcome(await add(session, key(), "A", project_id=texel)) == [("A", "added")]
    assert rows("SELECT project_id FROM cameras") == [{"project_id": texel}]

    with pytest.raises(HTTPException) as no_project:
        await add(session, key(), "B")
    assert no_project.value.status_code == 400
    with pytest.raises(HTTPException) as unknown:
        await add(session, key(), "B", project_id=9999)
    assert unknown.value.status_code == 404


@pytest.mark.parametrize("cameras", [
    [],
    [{"camera_id": "   "}],
    [{"camera_id": "x" * 51}],
    [{"camera_id": "A", "custom_fields": {str(i): "v" for i in range(51)}}],
    [{"camera_id": "A", "custom_fields": {"k": "v" * 501}}],
    [{"camera_id": "A", "sim_expiry_date": "next year"}],
    [{"camera_id": "A", "tags": ["x" * 51]}],  # the limit of the tag field in the app
    [{"camera_id": "A", "custom_fields": {"Serial": 12345}}],  # a value is text
    [{"camera_id": "A", "notes": "not a field of the API"}],
    [{"camera_id": "A", "sim_expiry": "2027-03-01"}],  # a misspelled field is refused, not dropped
    [{"camera_id": str(i)} for i in range(501)],
])
async def test_what_a_call_may_hold(cameras):
    with pytest.raises(ValidationError):
        AddCameras(cameras=cameras)


async def test_an_unknown_field_next_to_the_cameras_is_refused():
    with pytest.raises(ValidationError):
        AddCameras(cameras=[{"camera_id": "A"}], project=1)
