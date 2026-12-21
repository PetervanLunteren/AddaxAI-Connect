"""What the deployment, service, bulk upload and public API routes leave in
the activity log.

A line about a camera names the camera, with the site and the days in the
details. A person in the details is named by email. A key of another
platform is the actor of what it did.
"""
from datetime import date
from types import SimpleNamespace

import pytest

from deployment_db import HOME, day, execute, make_camera, make_member, make_project, make_site, rows
from auth.api_keys import CAMERAS_ADD
from routers.deployments import SetDeploymentRequest, set_deployment
from routers.service import LogVisitsRequest, PlanTasksRequest, TaskFields, log_visits, plan_tasks, update_task
from v1 import AddCameras, NewCamera, add_cameras

pytestmark = pytest.mark.asyncio


def lines() -> list:
    return rows("SELECT * FROM activity_events ORDER BY id")


@pytest.fixture
def boss(admin):
    admin.is_superuser = True
    return admin


async def test_a_correction_names_the_camera_the_site_and_the_days(session, boss):
    project = make_project()
    camera = make_camera("CAM-1", project)
    dune = make_site(project, "Dune", HOME)

    await set_deployment(
        project, SetDeploymentRequest(camera_id=camera, site_id=dune, from_date=day(2), until_date=day(5)),
        session, boss,
    )

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("deployment.statement_add", "CAM-1")
    assert line["details"] == {"site": "Dune", "from": "2026-03-02", "until": "2026-03-05"}


async def test_a_visit_names_who_did_the_work(session, boss):
    project = make_project()
    cameras = [make_camera("CAM-1", project), make_camera("CAM-2", project)]
    ranger = make_member(project, "project-viewer", email="ranger@example.org")

    await log_visits(
        project, LogVisitsRequest(camera_ids=cameras, event_date=date(2026, 3, 1),
                                  action_types=["battery_change"], performed_by_user_id=ranger),
        user=boss, db=session,
    )

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("service.visits_add", "CAM-1; CAM-2")
    assert line["details"] == {
        "count": 2, "date": "2026-03-01", "actions": ["battery_change"], "performed_by": "ranger@example.org",
    }


async def test_a_task_edit_keeps_the_assignee_by_email(session, boss):
    project = make_project()
    camera = make_camera("CAM-1", project)
    ranger = make_member(project, "project-viewer", email="ranger@example.org")
    await plan_tasks(project, PlanTasksRequest(camera_ids=[camera], action_types=["battery_change"]), user=boss, db=session)
    [task] = rows("SELECT id FROM camera_service_tasks")

    await update_task(
        project, task["id"], TaskFields(action_types=["battery_change"], assigned_to_user_id=ranger),
        user=boss, db=session,
    )

    planned, edited = lines()
    assert planned["action"] == "service.tasks_plan"
    assert (edited["action"], edited["target_label"]) == ("service.task_update", "CAM-1")
    assert edited["details"] == {"count": 1, "changes": {"assigned_to": [None, "ranger@example.org"]}}


async def test_cameras_added_with_a_key_have_the_key_as_actor(session):
    project = make_project()
    execute("INSERT INTO cameras (device_id, project_id) VALUES ('CAM-OLD', :p)", p=project)
    key = SimpleNamespace(id=1, name="Fleet platform", project_id=project, scopes=[CAMERAS_ADD])

    await add_cameras(
        body=AddCameras(cameras=[NewCamera(camera_id="CAM-1"), NewCamera(camera_id="CAM-OLD")]), key=key, db=session,
    )

    [line] = lines()
    assert (line["actor_label"], line["actor_user_id"]) == ("Fleet platform", None)
    # Only the camera that is new. The other was there already.
    assert (line["action"], line["target_label"], line["details"]) == ("camera.create", "CAM-1", {"count": 1})
