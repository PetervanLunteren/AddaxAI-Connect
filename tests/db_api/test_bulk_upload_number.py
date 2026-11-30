"""
A bulk upload's number counts 1, 2, 3 within its project.

The row id runs over the whole server, so it left gaps where other
projects' uploads fell. The number is per project and given once.
"""
import uuid

import pytest

from routers.bulk_upload import next_upload_number
from deployment_db import execute, make_project, make_user

pytestmark = pytest.mark.asyncio


def add_upload(project_id: int, number: int) -> None:
    execute(
        """INSERT INTO bulk_upload_jobs
             (uuid, project_id, number, created_by_user_id, original_filename,
              staged_object_key, status)
           VALUES (:u, :p, :n, :usr, 'card', 'x', 'done')""",
        u=str(uuid.uuid4()), p=project_id, n=number, usr=make_user(f"{uuid.uuid4()}@example.org"),
    )


async def test_the_first_upload_of_a_project_is_number_one(session):
    assert await next_upload_number(session, make_project()) == 1


async def test_numbers_count_per_project(session):
    griend, waddenzee = make_project("Griend"), make_project("Waddenzee")
    add_upload(griend, 1)
    add_upload(griend, 2)
    add_upload(waddenzee, 1)

    assert await next_upload_number(session, griend) == 3
    assert await next_upload_number(session, waddenzee) == 2


async def test_a_number_is_never_given_twice_in_a_project(session):
    project = make_project()
    add_upload(project, 1)

    with pytest.raises(Exception, match="uq_bulk_upload_jobs_project_number"):
        add_upload(project, 1)
