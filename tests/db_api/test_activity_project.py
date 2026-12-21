"""What the project, user, server and integration routes leave in the activity log.

A settings save keeps the old and the new value of each field it changed.
A secret, such as an integration password, is named as changed without its
value. Users are named by their email, sites by their name.
"""

import pytest
import pytest_asyncio

from deployment_db import HOME, execute, make_member, make_project, make_site, make_user, rows, scalar
from routers import admin, api_keys, integrations, projects
from routers.admin import ServerSettingsUpdateRequest
from routers.api_keys import ApiKeyCreate
from routers.projects import ProjectUpdate, UpdateProjectUserRoleRequest
from shared.models import User

pytestmark = pytest.mark.asyncio


def lines() -> list:
    return rows("SELECT * FROM activity_events ORDER BY id")


@pytest_asyncio.fixture
async def boss(session):
    """A server admin as the routes get it, a real user row."""
    return await session.get(User, make_user("boss@example.org"))


async def test_a_settings_save_keeps_old_and_new_of_what_changed(session, boss):
    project = make_project("Griend")
    execute("UPDATE projects SET independence_interval_minutes = 30, blur_people = false WHERE id = :p", p=project)

    await projects.update_project(
        project, ProjectUpdate(name="Griend", independence_interval_minutes=60, blur_people=True),
        db=session, current_user=boss,
    )

    [line] = lines()
    assert (line["action"], line["actor_label"], line["target_label"]) == ("project.update", "boss@example.org", "Griend")
    # The name was sent but did not change, so it is not listed.
    assert line["details"] == {"changes": {
        "blur_people": [False, True],
        "independence_interval_minutes": [30, 60],
    }}


async def test_a_settings_save_that_changes_nothing_leaves_no_line(session, boss):
    project = make_project("Griend")

    await projects.update_project(project, ProjectUpdate(name="Griend"), db=session, current_user=boss)

    assert lines() == []


async def test_a_role_change_names_the_user_and_the_sites(session, boss):
    project = make_project("Griend")
    dune = make_site(project, "Dune", HOME)
    viewer = make_member(project, "project-viewer", email="bas@example.org")

    await projects.update_project_user_role(
        project, viewer, UpdateProjectUserRoleRequest(role="project-viewer", site_ids=[dune]),
        db=session, current_user=boss,
    )

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("member.role", "bas@example.org")
    assert line["details"] == {"changes": {"sites": [None, ["Dune"]]}}


async def test_removing_a_user_keeps_what_they_had(session, boss):
    project = make_project("Griend")
    viewer = make_member(project, "project-admin", email="bas@example.org")

    await projects.remove_user_from_project(project, viewer, db=session, current_user=boss)

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("member.remove", "bas@example.org")
    assert line["details"] == {"role": "project-admin", "sites": None}


async def test_a_server_settings_save_is_a_server_line(session, boss):
    before = scalar("SELECT timezone FROM server_settings")
    new = "Europe/Amsterdam" if before != "Europe/Amsterdam" else "UTC"

    await admin.update_server_settings(ServerSettingsUpdateRequest(timezone=new), session, boss)
    # The other tests read the camera clocks in the timezone they found.
    execute("UPDATE server_settings SET timezone = :t", t=before)

    [line] = lines()
    assert (line["action"], line["project_id"]) == ("server.settings", None)
    assert line["details"] == {"changes": {"timezone": [before, new]}}


async def test_an_integration_password_is_never_in_the_log(session, boss):
    project = make_project("Griend")
    account = {"username": "fleur", "password": "first-secret", "group_id": 1}

    await integrations.save_config(session, boss, "sensingclues", project, account)
    await integrations.save_config(session, boss, "sensingclues", project, {**account, "password": "second-secret"})

    first, second = lines()
    assert first["details"] == {"changes": {
        "config.group_id": [None, 1], "config.password": None, "config.username": [None, "fleur"],
    }}
    assert second["details"] == {"changes": {"config.password": None}}
    assert "secret" not in str(lines())


async def test_an_api_key_is_named_and_its_key_is_never_kept(session, boss):
    project = make_project("Griend")

    made = await api_keys.create_project_key(
        project_id=project, body=ApiKeyCreate(name="Fleet", scopes=["cameras:read"], expires_in_days=None),
        user=boss, db=session,
    )
    await api_keys.revoke_project_key(project_id=project, key_id=made.id, user=boss, db=session)

    created, revoked = lines()
    assert (created["action"], created["target_label"]) == ("integration.key_create", "Fleet")
    assert created["details"] == {"scopes": ["cameras:read"], "expires_at": None}
    assert (revoked["action"], revoked["target_label"]) == ("integration.key_revoke", "Fleet")
    assert made.key not in str(lines())


async def test_a_new_project_names_its_model_as_the_app_does(session, boss, monkeypatch):
    from routers.projects import ProjectCreate
    from shared.classification_models import CLASSIFICATION_MODELS, DEEPFAUNE_ID

    # The memory check asks Redis, which the database tests do not have.
    monkeypatch.setattr(projects, "check_model", lambda model: None)
    # A project needs a server timezone. Put back what was there, the other
    # tests read the camera clocks in it.
    before = scalar("SELECT timezone FROM server_settings")
    execute("UPDATE server_settings SET timezone = 'UTC'")
    try:
        made = await projects.create_project(
            ProjectCreate(name="Texel", classification_model=DEEPFAUNE_ID), db=session, current_user=boss,
        )
    finally:
        execute("UPDATE server_settings SET timezone = :t", t=before)

    [line] = lines()
    assert (line["action"], line["project_id"], line["project_name"]) == ("project.create", made.id, "Texel")
    assert line["details"] == {"model": CLASSIFICATION_MODELS[DEEPFAUNE_ID].name}
