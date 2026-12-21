"""What the camera, site and site group routes leave in the activity log.

An action on many cameras leaves one line per project, with the camera ids.
An edit keeps the old and new value of each field it changed.
"""

import pytest
from fastapi import BackgroundTasks

from deployment_db import HOME, at, execute, make_camera, make_image, make_project, make_site, offset, rows
from routers import cameras, site_groups, sites
from routers.cameras import BulkSetNotesRequest, BulkDeleteRequest, UpdateCameraRequest
from routers.site_groups import SiteGroupCreate, SiteGroupSetSites
from routers.sites import MergeSiteRequest, UpdateSiteRequest

pytestmark = pytest.mark.asyncio


def lines() -> list:
    return rows("SELECT * FROM activity_events ORDER BY id")


@pytest.fixture
def boss(admin):
    admin.is_superuser = True
    return admin


async def test_notes_on_many_cameras_keep_each_old_note(session, boss):
    griend, texel = make_project("Griend"), make_project("Texel")
    first, second, third = make_camera("CAM-1", griend), make_camera("CAM-2", griend), make_camera("CAM-3", texel)
    execute("UPDATE cameras SET notes = 'north side' WHERE id = :c", c=first)
    execute("UPDATE cameras SET notes = 'battery low' WHERE id = :c", c=second)

    await cameras.bulk_set_notes(
        BulkSetNotesRequest(camera_ids=[first, second, third], notes="battery low"), db=session, current_user=boss,
    )

    # A line per camera that changed, with the note it overwrote. CAM-2 had
    # this note already, so it has no line.
    assert sorted((line["project_name"], line["target_label"], line["details"]["changes"]["notes"][0])
                  for line in lines()) == [("Griend", "CAM-1", "north side"), ("Texel", "CAM-3", None)]
    assert {line["action"] for line in lines()} == {"camera.update"}


async def test_a_camera_edit_keeps_old_and_new(session, boss):
    project = make_project()
    camera = make_camera("CAM-1", project)

    await cameras.update_camera(camera, UpdateCameraRequest(notes="north side"), db=session, current_user=boss)

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("camera.update", "CAM-1")
    assert line["details"]["changes"]["notes"][1] == "north side"


async def test_a_deleted_camera_stays_in_the_log(session, boss):
    project = make_project()
    camera = make_camera("CAM-1", project)

    make_image(camera, None, at(2))

    await cameras.bulk_delete(
        BulkDeleteRequest(camera_ids=[camera]), BackgroundTasks(), db=session, current_user=boss,
    )

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("camera.delete", "CAM-1")
    # What went with it.
    assert line["details"] == {"photos": 1, "detections": 0, "classifications": 0}
    assert rows("SELECT id FROM cameras") == []


async def test_a_site_rename_and_a_merge(session, boss):
    project = make_project()
    dune, slufter = make_site(project, "Dune", HOME), make_site(project, "Slufter", offset(HOME, east_m=900))

    await sites.update_site(project, dune, UpdateSiteRequest(name="Dune north"), user=boss, db=session)
    await sites.merge_site(project, slufter, MergeSiteRequest(target_site_id=dune), user=boss, db=session)

    renamed, merged = lines()
    assert (renamed["action"], renamed["details"]) == ("site.update", {"changes": {"name": ["Dune", "Dune north"]}})
    assert (merged["action"], merged["target_label"]) == ("site.merge", "Slufter")
    assert merged["details"] == {"into": "Dune north", "cameras": 0}


async def test_the_sites_of_a_merged_site_by_name(session, boss):
    project = make_project()
    dune, slufter = make_site(project, "Dune", HOME), make_site(project, "Slufter", offset(HOME, east_m=900))

    group = await site_groups.create_site_group(project, SiteGroupCreate(name="Coast", site_ids=[dune]), user=boss, db=session)
    await site_groups.set_group_sites(project, group.id, SiteGroupSetSites(site_ids=[dune, slufter]), user=boss, db=session)

    created, changed = lines()
    assert created["details"] == {"sites": ["Dune"]}
    assert changed["details"] == {"changes": {"sites": [["Dune"], ["Dune", "Slufter"]]}}
