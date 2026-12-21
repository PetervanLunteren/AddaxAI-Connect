"""Every logged route runs with its activity log call, and leaves its line.

A log line is saved in the same transaction as the change, so a mistake in
a log call would fail the action itself. The other activity tests check what
a line holds. These run the remaining routes once, so each call is at least
known to work, and check the action and the name on the line.

Routes that need files or storage are in test_activity_files.py.
"""
import io
from datetime import date

import pytest
import pytest_asyncio
from fastapi import BackgroundTasks, UploadFile

from deployment_db import (
    HOME, day, execute, make_camera, make_member, make_project, make_site, make_task, make_user,
    offset, rows, scalar,
)
from routers import admin, cameras, deployments, projects, service, site_groups, sites
from routers.admin import AddServerAdminRequest, UpdateClassificationThresholdsRequest, UpdateDetectionThresholdRequest
from routers.cameras import (
    BulkAddTagsRequest, BulkDeleteRequest, BulkRemoveTagsRequest, BulkSetSimExpiryRequest, CreateCameraRequest,
)
from routers.deployments import CheckedRequest, SetDeploymentRequest
from routers.projects import AddProjectUserByEmailRequest, UpdateProjectInvitationRequest
from routers.service import AssignTasksRequest, CompleteTasksRequest, LogVisitsRequest, TaskIdsRequest, VisitIdsRequest
from routers.site_groups import SiteGroupCreate, SiteGroupRename
from routers.sites import (
    BulkSetHabitatRequest, BulkSetNotesRequest, BulkTagsRequest, CreateSiteRequest, DeleteTagRequest, RenameTagRequest,
)
from shared.models import User

pytestmark = pytest.mark.asyncio


def logged() -> list:
    """The action and the name of every line, oldest first."""
    return [(line["action"], line["target_label"]) for line in rows("SELECT * FROM activity_events ORDER BY id")]


def csv_file(name: str, text: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(text.encode()), filename=name)


@pytest_asyncio.fixture
async def boss(session):
    """A server admin as the routes get it, a real user row."""
    return await session.get(User, make_user("boss@example.org"))


# Users


async def test_adding_a_user_and_inviting_one(session, boss):
    project = make_project()
    make_user("known@example.org")

    await projects.add_project_user_by_email(
        project, AddProjectUserByEmailRequest(email="known@example.org", role="project-viewer"), session, boss)
    await projects.add_project_user_by_email(
        project, AddProjectUserByEmailRequest(email="new@example.org", role="project-admin"), session, boss)
    invitation = scalar("SELECT id FROM user_invitations")
    await projects.update_project_invitation(
        project, invitation, UpdateProjectInvitationRequest(role="project-viewer"), session, boss)
    await projects.cancel_project_invitation(project, invitation, session, boss)

    assert logged() == [
        ("member.add", "known@example.org"),
        ("member.invite", "new@example.org"),
        ("member.invitation_update", "new@example.org"),
        ("member.invitation_cancel", "new@example.org"),
    ]


async def test_server_admins_come_and_go(session, boss):
    other = make_user("other@example.org")
    execute("UPDATE users SET is_superuser = false WHERE id = :u", u=other)

    await admin.add_server_admin(AddServerAdminRequest(email="other@example.org"), session, boss)
    await admin.remove_server_admin(other, session, boss)
    await admin.add_server_admin(AddServerAdminRequest(email="new@example.org"), session, boss)
    await admin.cancel_invitation(scalar("SELECT id FROM user_invitations"), session, boss)

    assert logged() == [
        ("member.server_admin_add", "other@example.org"),
        ("member.server_admin_remove", "other@example.org"),
        ("member.invite", "new@example.org"),
        ("member.invitation_cancel", "new@example.org"),
    ]


async def test_a_two_factor_reset_from_a_project_and_from_the_server(session, boss):
    project = make_project("Griend")
    member = make_member(project, "project-viewer", email="bas@example.org")
    switch_on = "UPDATE users SET totp_secret = 'x', two_factor_enabled_at = now() WHERE id = :u"

    execute(switch_on, u=member)
    await projects.reset_project_user_two_factor(project, member, BackgroundTasks(), session, boss)
    execute(switch_on, u=member)
    await admin.reset_user_two_factor(member, BackgroundTasks(), session, boss)

    lines = rows("SELECT * FROM activity_events ORDER BY id")
    assert [(line["action"], line["target_label"], line["project_name"]) for line in lines] == [
        ("member.two_factor_reset", "bas@example.org", "Griend"),
        ("member.two_factor_reset", "bas@example.org", None),
    ]


# Project


async def test_thresholds_and_the_end_of_a_project(session, boss):
    project = make_project("Griend")
    make_camera("CAM-1", project)

    await admin.update_project_detection_threshold(
        project, UpdateDetectionThresholdRequest(detection_threshold=0.7), session, boss)
    await admin.update_project_classification_thresholds(
        project, UpdateClassificationThresholdsRequest(default=0.4), session, boss)
    await projects.delete_project(project, BackgroundTasks(), "Griend", session, boss)

    assert logged() == [("project.update", "Griend"), ("project.update", "Griend"), ("project.delete", "Griend")]
    last = rows("SELECT * FROM activity_events ORDER BY id")[-1]
    assert (last["project_name"], last["details"]) == ("Griend", {"cameras": 1, "photos": 0})
    assert rows("SELECT id FROM projects") == []


# Sites


async def test_the_site_routes(session, boss):
    project = make_project()
    dune = make_site(project, "Dune", HOME)
    slufter = make_site(project, "Slufter", offset(HOME, east_m=900))
    both = [dune, slufter]

    made = await sites.create_site(project, CreateSiteRequest(name="Pond", latitude=53.0, longitude=5.0), boss, session)
    await sites.import_sites_csv(
        project, csv_file("sites.csv", "Name,Latitude,Longitude\nRidge,53.1,5.1\nDune,53.2,5.2\n"), boss, session)
    await sites.bulk_add_tags(project, BulkTagsRequest(site_ids=both, tags=["Wet"]), boss, session)
    await sites.rename_site_tag(project, RenameTagRequest(old_tag="wet", new_tag="marsh"), boss, session)
    await sites.bulk_remove_tags(project, BulkTagsRequest(site_ids=[dune], tags=["marsh"]), boss, session)
    await sites.delete_site_tag(project, DeleteTagRequest(tag="marsh"), boss, session)
    # A tag no site has: nothing was touched, no line.
    await sites.delete_site_tag(project, DeleteTagRequest(tag="gone"), boss, session)
    await sites.bulk_set_notes(project, BulkSetNotesRequest(site_ids=both, notes="check"), boss, session)
    await sites.bulk_set_habitat(project, BulkSetHabitatRequest(site_ids=both, habitat_type="dune"), boss, session)
    await sites.delete_site(project, made.id, boss, session)

    # An edit of many sites is a line per site, as an edit of one site.
    assert logged() == [
        ("site.create", "Pond"),
        # Dune was there already and is refused, so only Ridge is named.
        ("site.import", "Ridge"),
        ("site.update", "Dune"), ("site.update", "Slufter"),
        ("site.tag_rename", "Dune; Slufter"),
        ("site.update", "Dune"),
        ("site.tag_delete", "Slufter"),
        ("site.update", "Dune"), ("site.update", "Slufter"),
        ("site.update", "Dune"), ("site.update", "Slufter"),
        ("site.delete", "Pond"),
    ]
    habitat = rows("SELECT details FROM activity_events WHERE action = 'site.update' ORDER BY id DESC")[0]
    assert habitat["details"] == {"changes": {"habitat_type": [None, "dune"]}}


async def test_a_merged_site_renamed_and_deleted(session, boss):
    project = make_project()
    group = await site_groups.create_site_group(project, SiteGroupCreate(name="Coast"), boss, session)

    await site_groups.rename_site_group(project, group.id, SiteGroupRename(name="Shore"), boss, session)
    await site_groups.delete_site_group(project, group.id, boss, session)

    assert logged() == [("site.group_create", "Coast"), ("site.group_rename", "Shore"), ("site.group_delete", "Shore")]


# Cameras


async def test_the_camera_routes(session, boss):
    project = make_project()
    first = make_camera("CAM-1", project)

    await cameras.create_camera(CreateCameraRequest(device_id="CAM-2", project_id=project), session, boss)
    await cameras.import_cameras_csv(csv_file("cameras.csv", "CameraID,Notes\nCAM-3,x\nCAM-1,y\n"), project, session, boss)
    await cameras.bulk_add_tags(BulkAddTagsRequest(camera_ids=[first], tags=["north"]), session, boss)
    await cameras.bulk_remove_tags(BulkRemoveTagsRequest(camera_ids=[first], tags=["north"]), session, boss)
    await cameras.bulk_set_sim_expiry(
        BulkSetSimExpiryRequest(camera_ids=[first], sim_expiry_date=date(2027, 1, 31)), session, boss)
    await cameras.bulk_delete(BulkDeleteRequest(camera_ids=[first], keep_data=True), BackgroundTasks(), session, boss)
    second = scalar("SELECT id FROM cameras WHERE device_id = 'CAM-2'")
    await cameras.delete_camera(second, BackgroundTasks(), False, session, boss)

    assert logged() == [
        ("camera.create", "CAM-2"),
        ("camera.import", "CAM-3"),
        # An edit of many cameras is a line per camera, as an edit of one.
        ("camera.update", "CAM-1"),
        ("camera.update", "CAM-1"),
        ("camera.update", "CAM-1"),
        ("camera.retire", "CAM-1"),
        ("camera.delete", "CAM-2"),
    ]
    edits = [row["details"] for row in rows("SELECT details FROM activity_events WHERE action = 'camera.update' ORDER BY id")]
    assert edits == [
        {"changes": {"tags": [None, ["north"]]}},
        {"changes": {"tags": [["north"], []]}},
        {"changes": {"sim_expiry_date": [None, "2027-01-31"]}},
    ]
    deleted = rows("SELECT details FROM activity_events WHERE action = 'camera.delete'")[0]["details"]
    assert deleted == {"photos": 0, "detections": 0, "classifications": 0}


# Deployments and service


async def test_a_correction_taken_back_and_a_deployment_checked(session, boss):
    project = make_project()
    camera = make_camera("CAM-1", project)
    dune = make_site(project, "Dune", HOME)
    made = await deployments.set_deployment(
        project, SetDeploymentRequest(camera_id=camera, site_id=dune, from_date=day(2), until_date=day(5)),
        session, boss,
    )
    deployment = scalar("SELECT id FROM deployments WHERE camera_id = :c", c=camera)

    await deployments.set_checked(project, deployment, CheckedRequest(checked=True), session, boss)
    await deployments.set_checked(project, deployment, CheckedRequest(checked=False), session, boss)
    await deployments.remove_statement(project, made.statement_id, session, boss)

    assert logged() == [
        ("deployment.statement_add", "CAM-1"), ("deployment.check", "CAM-1"), ("deployment.uncheck", "CAM-1"),
        ("deployment.statement_remove", "CAM-1"),
    ]
    checked = rows("SELECT details FROM activity_events WHERE action = 'deployment.check'")[0]["details"]
    assert checked == {"site": "Dune"}
    # The period of the correction that was taken back, its last day as entered.
    removed = rows("SELECT details FROM activity_events WHERE action = 'deployment.statement_remove'")[0]["details"]
    assert removed == {"site": "Dune", "from": "2026-03-02", "until": "2026-03-05"}


async def test_the_service_routes(session, boss):
    project = make_project()
    first, second = make_camera("CAM-1", project), make_camera("CAM-2", project)
    ranger = make_member(project, "project-viewer", email="ranger@example.org")
    assigned, cancelled = make_task(first), make_task(second)

    await service.assign_tasks(
        project, AssignTasksRequest(task_ids=[assigned, cancelled], assigned_to_user_id=ranger), boss, session)
    await service.cancel_tasks(project, TaskIdsRequest(task_ids=[cancelled]), boss, session)
    await service.complete_tasks(
        project, CompleteTasksRequest(task_ids=[assigned], event_date=date(2026, 3, 1), performed_by_user_id=ranger),
        boss, session,
    )
    await service.log_visits(
        project, LogVisitsRequest(camera_ids=[second], event_date=date(2026, 3, 1), action_types=["battery_change"]),
        boss, session,
    )
    visits = [row["id"] for row in rows("SELECT id FROM camera_maintenance_events")]
    await service.delete_visits(project, VisitIdsRequest(visit_ids=visits), boss, session)

    assert logged() == [
        ("service.tasks_assign", "CAM-1; CAM-2"),
        ("service.tasks_cancel", "CAM-2"),
        ("service.tasks_complete", "CAM-1"),
        ("service.visits_add", "CAM-2"),
        # A line per deleted visit, with what it said.
        ("service.visits_delete", "CAM-1"),
        ("service.visits_delete", "CAM-2"),
    ]
    gone = rows("SELECT details FROM activity_events WHERE action = 'service.visits_delete' ORDER BY id")[0]["details"]
    assert gone == {"count": 1, "date": "2026-03-01", "actions": ["battery_change"], "performed_by": "ranger@example.org",
                    "note": None}
    done = rows("SELECT details FROM activity_events WHERE action = 'service.tasks_complete'")[0]["details"]
    assert done == {"count": 1, "date": "2026-03-01", "performed_by": "ranger@example.org"}
