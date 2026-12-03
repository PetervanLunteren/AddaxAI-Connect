"""
Deleting photos: the rows, and the deployments after.

The rows of a photo go in three statements (utils/image_delete.py), with its
detections, classifications and human observations, and the files the
background task needs come back from the delete itself.

A delete rebuilds the camera's deployments, which drops a deployment that
lost all its photos. Hiding does not: hidden photos stay part of their
deployment, so an unhide finds everything as it was.
"""
from sqlalchemy import select

import pytest

import routers.image_admin as image_admin
from deployment_db import (
    HOME, at, deployments, execute, history, make_camera, make_detection, make_image, make_observation,
    make_project, offset, rebuild, rows, scalar,
)
from routers.cameras import _delete_camera_cascade
from shared.models import Camera, Image
from utils.image_delete import ImageFiles, delete_image_rows

pytestmark = pytest.mark.asyncio

FAR = offset(HOME, east_m=2000)


@pytest.fixture
def moved():
    """A camera at Home, then two photos 2 km away: two deployments."""
    project = make_project()
    cam = make_camera("MOVER", project)
    far_photos = history(cam, [(HOME, at(1)), (HOME, at(2)), (FAR, at(10)), (FAR, at(11))])[2:]
    assert len(deployments(cam)) == 2
    return cam, far_photos


async def test_a_delete_drops_the_deployment_it_emptied(session, moved):
    cam, far_photos = moved
    ids = [r["id"] for r in rows("SELECT id FROM images WHERE uuid = ANY(:u)", u=far_photos)]

    deleted, files, _ = await image_admin.delete_images_by_ids(session, ids)

    assert deleted == 2
    assert {f.uuid for f in files} == set(far_photos)
    [left] = deployments(cam)
    assert left["end_date"] is None  # the camera stands at Home again, still there


async def test_hidden_photos_keep_their_deployment(moved):
    cam, far_photos = moved
    execute("UPDATE images SET is_hidden = true WHERE uuid = ANY(:u)", u=far_photos)
    rebuild(cam)
    assert len(deployments(cam)) == 2


def photo_with_everything(cam: int, day: int, admin_id: int) -> str:
    """A photo with a species box, a person box and a person's observation."""
    photo = make_image(cam, None, at(day))
    make_detection(photo, species="fox")
    make_detection(photo, category="person")
    make_observation(photo, admin_id)
    return photo


def left(table: str, sql_photos: str, **params) -> int:
    joins = {
        "images": f"SELECT count(*) FROM images i WHERE {sql_photos}",
        "detections": f"SELECT count(*) FROM detections d JOIN images i ON i.id = d.image_id WHERE {sql_photos}",
        "classifications": f"""SELECT count(*) FROM classifications c JOIN detections d ON d.id = c.detection_id
                               JOIN images i ON i.id = d.image_id WHERE {sql_photos}""",
        "human_observations": f"""SELECT count(*) FROM human_observations h JOIN images i ON i.id = h.image_id
                                  WHERE {sql_photos}""",
    }
    return scalar(joins[table], **params)


async def test_the_rows_of_the_chosen_photos_go_and_no_others(session, admin):
    project = make_project()
    cam = make_camera("CAM", project)
    gone = [photo_with_everything(cam, day, admin.id) for day in (1, 2)]
    kept = photo_with_everything(cam, 3, admin.id)
    path = scalar("SELECT storage_path FROM images WHERE uuid = :u", u=gone[0])

    counts, files = await delete_image_rows(session, Image.uuid.in_(gone))
    await session.commit()

    assert counts == {"images": 2, "detections": 4, "classifications": 2}
    assert ImageFiles(gone[0], path, None) in files and len(files) == 2
    tables = ("images", "detections", "classifications", "human_observations")
    assert {t: left(t, "i.uuid = ANY(:u)", u=gone) for t in tables} == dict.fromkeys(tables, 0)
    assert {t: left(t, "i.uuid = :u", u=kept) for t in tables} == {
        "images": 1, "detections": 2, "classifications": 1, "human_observations": 1,
    }


async def test_a_camera_delete_commits_with_photos_boxes_and_a_finished_upload(session, admin):
    """The foreign keys are only checked at the commit, which fake sessions
    never reach: classifications to detections, detections to images,
    images and bulk uploads to the camera."""
    project = make_project()
    cam = make_camera("CAM", project)
    other = make_camera("OTHER", project)
    for day in (1, 2, 3):
        photo_with_everything(cam, day, admin.id)
    survivor = photo_with_everything(other, 4, admin.id)
    execute(
        """INSERT INTO bulk_upload_jobs (uuid, project_id, number, created_by_user_id, camera_id,
                                         original_filename, staged_object_key, status)
           VALUES ('job-1', :p, 1, :u, :c, 'card.zip', 'x/', 'completed')""",
        p=project, u=admin.id, c=cam,
    )

    camera = (await session.execute(select(Camera).where(Camera.id == cam))).scalar_one()
    counts, files = await _delete_camera_cascade(session, camera)
    await session.commit()

    assert counts == {"images": 3, "detections": 6, "classifications": 3}
    assert len(files) == 3
    assert scalar("SELECT count(*) FROM cameras WHERE id = :c", c=cam) == 0
    assert scalar("SELECT count(*) FROM bulk_upload_jobs WHERE camera_id = :c", c=cam) == 0
    assert left("images", "i.uuid = :u", u=survivor) == 1
    assert left("classifications", "i.uuid = :u", u=survivor) == 1
