"""
A placeholder camera is no camera to the user.

A bulk upload to a chosen site that names no camera hangs its photos on a
placeholder (cameras.is_placeholder). Its photos and deployments are real and
stay everywhere. The camera itself is left out of every list and count, and
where a camera name would stand the reader gets none.
"""
import os
import sys
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from deployment_db import (
    HOME, at, call_route, engine, execute, make_camera, make_deployment, make_image, make_project,
    make_site, make_user,
)
from routers.bulk_upload import list_bulk_upload_jobs
from routers.cameras import get_camera_deployments, list_cameras
from routers.deployments import list_deployments
from routers.projects import delete_project_preview
from routers.sites import _build_detail, list_sites
from routers.statistics import get_overview
from shared.camera_names import SHOWN_NAME_SQL, shown_name, shown_name_of
from shared.models import Camera

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "services", "notifications"))
import report_stats  # noqa: E402

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


@pytest.fixture
def field():
    """One site with a registered camera standing there, and an earlier
    upload to the site that named no camera: three photos on a placeholder."""
    project = make_project()
    site = make_site(project, "Dune", HOME)
    registered = make_camera("R1", project)
    make_deployment(registered, 1, site, at(1).date(), None, HOME)
    placeholder = make_camera(f"bulk-cam-{site}", project, placeholder=True)
    deployment = make_deployment(placeholder, 1, site, at(1).date(), at(5).date(), HOME)
    for day in (1, 2, 3):
        make_image(placeholder, deployment, at(day))
    return SimpleNamespace(
        project=project, site=site, registered=registered, placeholder=placeholder,
        deployment=deployment,
    )


async def test_the_three_forms_of_the_name_agree(session, field):
    by_text = dict(execute_all(f"SELECT c.id, {SHOWN_NAME_SQL} FROM cameras c"))
    by_expression = dict((await session.execute(select(Camera.id, shown_name))).all())
    by_row = {
        camera.id: shown_name_of(camera)
        for camera in (await session.execute(select(Camera))).scalars()
    }

    assert by_text == by_expression == by_row == {field.registered: "R1", field.placeholder: None}


def execute_all(sql: str) -> list:
    with engine.connect() as conn:
        return [tuple(row) for row in conn.execute(text(sql))]


async def test_a_placeholder_is_not_in_the_camera_list(session, field):
    listed = await call_route(
        list_cameras, project_id=field.project, accessible_project_ids=[field.project],
        db=session, current_user=SERVER_ADMIN,
    )

    assert [camera.id for camera in listed] == [field.registered]


async def test_a_placeholder_is_not_counted(session, field, admin):
    overview = await call_route(
        get_overview, project_id=field.project, accessible_project_ids=[field.project],
        db=session, current_user=SERVER_ADMIN,
    )
    (site,) = await list_sites(field.project, admin, None, session)
    detail = await _build_detail(session, field.project, field.site)

    assert overview.total_cameras == 1
    assert overview.total_images == 3  # its photos still count
    assert (site.camera_count, site.deployment_count) == (1, 2)
    assert (detail.camera_count, detail.deployment_count) == (1, 2)


async def test_a_deployment_of_a_placeholder_has_no_camera_name(session, field, admin):
    listed = await list_deployments(field.project, session, admin, None)
    detail = await _build_detail(session, field.project, field.site)

    assert {d.camera_id: (d.camera_label, d.image_count) for d in listed} == {
        field.registered: ("R1", 0), field.placeholder: (None, 3),
    }
    assert {d.camera_id: d.camera_name for d in detail.deployments} == {
        field.registered: "R1", field.placeholder: None,
    }


async def test_an_upload_to_a_placeholder_has_no_camera_name(session, field):
    user = SimpleNamespace(id=make_user(), email="admin@example.org")
    for camera in (field.placeholder, field.registered):
        execute(
            """INSERT INTO bulk_upload_jobs
                 (uuid, project_id, number, created_by_user_id, camera_id, original_filename,
                  staged_object_key, status)
               VALUES (:u, :p, :c, :usr, :c, 'card', 'x', 'done')""",
            u=str(uuid.uuid4()), p=field.project, c=camera, usr=user.id,
        )

    jobs = await list_bulk_upload_jobs(field.project, user, session)

    assert {job.camera_id: job.camera_name for job in jobs} == {
        field.placeholder: None, field.registered: "R1",
    }


async def test_a_single_placeholder_can_still_be_read(session, field):
    """Edit on its deployment card reads the camera's deployments by id."""
    history = await call_route(
        get_camera_deployments, camera_id=field.placeholder,
        accessible_project_ids=[field.project], db=session, current_user=SERVER_ADMIN,
    )

    assert [d.id for d in history] == [field.deployment]


async def test_the_project_delete_preview_keeps_its_photos(session, field):
    """Deleting the project destroys the placeholder's photos too, so the
    dialog must count them."""
    preview = await delete_project_preview(field.project, session, SERVER_ADMIN)

    assert {item.camera_id: (item.name, item.images) for item in preview} == {
        field.placeholder: (None, 3), field.registered: ("R1", 0),
    }


async def test_the_email_report_leaves_a_placeholder_out(field):
    with Session(engine) as db:
        overview = report_stats.get_overview_stats(db, field.project, at(1), at(9))
        health = report_stats.get_camera_health_summary(db, field.project)

    assert overview["total_cameras"] == 1
    assert health["total"] == 1
    assert [camera["name"] for camera in health["never_reported_cameras"]] == ["R1"]
