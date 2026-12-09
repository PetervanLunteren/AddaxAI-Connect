"""The camera list of the public API (v1.py).

A project key reads its project, a server key reads them all. Where a
camera stands is only told to a key with the location permission. The
health comes from the rows of the Cameras page, so another platform sees
what people see.
"""
import json
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deployment_db import (
    HOME, at, call_route, execute, make_camera, make_deployment, make_image, make_project, make_site,
)
from auth.api_keys import CAMERAS_READ, LOCATIONS_READ
from routers.cameras import camera_responses
from shared.models import Camera
from v1 import list_cameras

pytestmark = pytest.mark.asyncio


def key(project=None, *scopes):
    """What the route reads of a key. Whether it has cameras:read is checked
    before the route (require_scope, tests/api/test_api_keys.py)."""
    return SimpleNamespace(project_id=project, scopes=[CAMERAS_READ, *scopes])


async def cameras(session, api_key, **given):
    return (await call_route(list_cameras, key=api_key, db=session, **given)).cameras


def placed_camera(device_id, project, site_name="Home"):
    """A camera that stands at a site and reported: battery 20 %, its own
    GPS reading a little off the site."""
    cam = make_camera(device_id, project)
    site = make_site(project, site_name, HOME)
    make_image(cam, make_deployment(cam, 1, site, date(2026, 3, 1), None, HOME), at(1), HOME)
    config = {
        "last_health_report": {"battery_percentage": 20, "signal_quality": 21, "sd_utilization_percentage": 12.5},
        "gps_from_report": {"lat": 53.2601, "lon": 5.1802},
    }
    execute(
        """UPDATE cameras SET config = CAST(:c AS json), sim_expiry_date = '2030-01-01',
                  tags = CAST('["north"]' AS json), custom_fields = CAST('{"SIM ICCID": "8931"}' AS json),
                  notes = 'Key is under the stone'
           WHERE id = :i""",
        c=json.dumps(config), i=cam,
    )
    return cam, site


async def test_a_project_key_reads_only_its_project(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    make_camera("G1", griend)
    make_camera("T1", texel)

    assert [c.camera_id for c in await cameras(session, key(griend))] == ["G1"]
    assert [c.camera_id for c in await cameras(session, key(griend), project_id=griend)] == ["G1"]
    with pytest.raises(HTTPException) as refused:
        await cameras(session, key(griend), project_id=texel)
    assert refused.value.status_code == 403


async def test_an_upload_that_named_no_camera_is_no_camera(session):
    griend = make_project("Griend")
    make_camera("G1", griend)
    make_camera("bulk-cam-7", griend, placeholder=True)

    assert [c.camera_id for c in await cameras(session, key(griend))] == ["G1"]


async def test_a_server_key_reads_every_project(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    make_camera("G1", griend)
    make_camera("T1", texel)

    found = await cameras(session, key())
    assert [(c.camera_id, c.project.model_dump()) for c in found] == [
        ("G1", {"id": griend, "name": "Griend"}),
        ("T1", {"id": texel, "name": "Texel"}),
    ]
    assert [c.camera_id for c in await cameras(session, key(), project_id=texel)] == ["T1"]


async def test_a_project_that_does_not_exist_is_not_an_empty_one(session):
    """A typo in project_id must not look like a project without cameras."""
    make_camera("G1", make_project("Griend"))
    with pytest.raises(HTTPException) as refused:
        await cameras(session, key(), project_id=9999)
    assert refused.value.status_code == 404


async def test_the_place_needs_the_location_permission(session):
    project = make_project()
    _, site = placed_camera("CAM", project)

    without = (await cameras(session, key(project)))[0]
    assert (without.site, without.gps) == (None, None)

    with_it = (await cameras(session, key(project, LOCATIONS_READ)))[0]
    assert with_it.site.model_dump() == {
        "id": site, "name": "Home",
        "latitude": pytest.approx(HOME[0]), "longitude": pytest.approx(HOME[1]),
    }
    assert with_it.gps.model_dump() == {"latitude": 53.2601, "longitude": 5.1802}


async def test_the_health_is_that_of_the_cameras_page(session):
    project = make_project()
    cam, _ = placed_camera("CAM", project)
    page = (await camera_responses(session, [await session.get(Camera, cam)], {project}))[0]

    got = (await cameras(session, key(project)))[0]

    assert got.id == cam
    assert (got.status, got.low_battery, got.sd_nearly_full, got.sim_expiring) == (
        page.status, page.low_battery, page.sd_nearly_full, page.sim_expiring)
    assert (got.battery_percentage, got.signal_quality, got.sd_utilization_percentage) == (20, 21, 12.5)
    assert got.low_battery is True
    assert got.last_image_at == page.last_image_timestamp
    assert got.sim_expiry_date == "2030-01-01"
    assert (got.tags, got.custom_fields) == (["north"], {"SIM ICCID": "8931"})


async def test_notes_and_internal_fields_stay_inside(session):
    project = make_project()
    placed_camera("CAM", project)
    answer = (await cameras(session, key(project, LOCATIONS_READ)))[0].model_dump_json()
    for inside in ["stone", "notes", "reference", "rejected", "unplaced"]:
        assert inside not in answer


async def test_a_retired_camera_is_left_out(session):
    """A device retired in one project can be live in another, so with the
    retired row a server key would get its camera_id twice."""
    griend, texel = make_project("Griend"), make_project("Texel")
    old = make_camera("MOVED", griend)
    execute("UPDATE cameras SET retired_at = now() WHERE id = :i", i=old)
    make_camera("MOVED", texel)

    found = await cameras(session, key())
    assert [(c.camera_id, c.project.name) for c in found] == [("MOVED", "Texel")]


async def test_a_camera_that_never_reported(session):
    project = make_project()
    make_camera("NEW", project)
    got = (await cameras(session, key(project, LOCATIONS_READ)))[0]
    assert got.status == "never_reported"
    assert (got.battery_percentage, got.last_report_at, got.site, got.gps) == (None, None, None, None)
    assert (got.tags, got.custom_fields) == ([], {})
