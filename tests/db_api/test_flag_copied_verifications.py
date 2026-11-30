"""
scripts/flag_copied_verifications.py against a real database: what it reads
as "shown by the AI", and that it only ever adds or removes its own tag.
"""
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from deployment_db import at, execute, make_camera, make_image, make_project, make_user, rows

pytestmark = pytest.mark.asyncio

_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "flag_copied_verifications.py")
_spec = importlib.util.spec_from_file_location("flag_copied_verifications", _PATH)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)
TAG = script.TAG

T0 = datetime(2026, 11, 16, 10, 0, 0, tzinfo=timezone.utc)


def project(detection_threshold=0.5, thresholds=None):
    project_id = make_project()
    execute(
        "UPDATE projects SET detection_threshold = :d, classification_thresholds = CAST(:t AS json) WHERE id = :p",
        d=detection_threshold, t=json.dumps(thresholds) if thresholds else None, p=project_id,
    )
    return make_camera(f"CAM{project_id}", project_id)


def photo(camera, user, seconds, human=(), ai=(), tags=None):
    """A photo verified by `user` at T0 + seconds. `human` holds species, one
    row each. `ai` holds (category, detection confidence, species or None,
    species confidence)."""
    image_uuid = make_image(camera, None, at(1))
    execute(
        """UPDATE images SET is_verified = true, verified_at = :t, verified_by_user_id = :u,
                  tags = CAST(:tags AS json) WHERE uuid = :i""",
        t=T0 + timedelta(seconds=seconds), u=user, i=image_uuid,
        tags=json.dumps(tags) if tags is not None else None,
    )
    for species in human:
        execute(
            """INSERT INTO human_observations (image_id, species, count, created_by_user_id)
               SELECT id, :s, 1, :u FROM images WHERE uuid = :i""",
            s=species, u=user, i=image_uuid,
        )
    for category, confidence, species, species_confidence in ai:
        detection_id = execute(
            """INSERT INTO detections (image_id, category, bbox, confidence)
               SELECT id, :c, '{}', :conf FROM images WHERE uuid = :i RETURNING id""",
            c=category, conf=confidence, i=image_uuid,
        )
        if species:
            execute(
                "INSERT INTO classifications (detection_id, species, confidence) VALUES (:d, :s, :c)",
                d=detection_id, s=species, c=species_confidence,
            )
    return image_uuid


def tags_of(image_uuid):
    [r] = rows("SELECT tags FROM images WHERE uuid = :u", u=image_uuid)
    return r["tags"]


def state():
    """Everything a verification is made of, to prove the script left it alone."""
    return rows(
        """SELECT i.uuid, i.is_verified, i.verified_at, i.verified_by_user_id, i.needs_review,
                  (SELECT string_agg(h.species || h.count || h.sex || h.life_stage || h.behavior, ',' ORDER BY h.id)
                     FROM human_observations h WHERE h.image_id = i.id) AS human
           FROM images i ORDER BY i.id"""
    )


@pytest.fixture
def copied():
    """Fox on a fox photo, then the fox rows saved onto a red deer 2 s later."""
    user = make_user()
    camera = project()
    fox = photo(camera, user, 0, human=["fox"], ai=[("animal", 0.9, "fox", 0.95)])
    deer = photo(camera, user, 2, human=["fox"], ai=[("animal", 0.9, "red_deer", 0.95)])
    return fox, deer


async def test_a_dry_run_writes_nothing(session, copied):
    before = state()
    await script.flag(session, apply=False, project_id=None)
    assert state() == before
    assert [tags_of(u) for u in copied] == [None, None]


async def test_apply_tags_the_copy_only_and_changes_nothing_else(session, copied):
    fox, deer = copied
    before = state()
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(fox) is None
    assert tags_of(deer) == [TAG]
    assert state() == before


async def test_a_second_apply_changes_nothing(session, copied):
    await script.flag(session, apply=True, project_id=None)
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(copied[1]) == [TAG]


async def test_tags_already_there_stay(session):
    user = make_user()
    camera = project()
    photo(camera, user, 0, human=["fox"], ai=[("animal", 0.9, "fox", 0.95)])
    deer = photo(camera, user, 1, human=["fox"], ai=[("animal", 0.9, "red_deer", 0.95)],
                 tags=["predation event"])
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(deer) == ["predation event", TAG]


async def test_a_detection_under_the_detection_threshold_was_not_shown(session):
    # The window hid the badger, so "empty" fits this photo.
    user = make_user()
    camera = project(detection_threshold=0.7)
    photo(camera, user, 0, human=[], ai=[])
    hidden = photo(camera, user, 1, human=[], ai=[("animal", 0.6, "badger", 0.99)])
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(hidden) is None


async def test_a_species_guess_under_its_threshold_was_not_shown(session):
    # The bird guess is under the 0.9 threshold for birds, so the window
    # showed nothing and "empty" fits. The fox at 0.85 passes the default.
    user = make_user()
    camera = project(thresholds={"default": 0.8, "overrides": {"bird": 0.9}})
    photo(camera, user, 0, human=[], ai=[])
    bird = photo(camera, user, 1, human=[], ai=[("animal", 0.9, "bird", 0.85)])
    fox = photo(camera, user, 2, human=[], ai=[("animal", 0.9, "fox", 0.85)])
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(bird) is None
    assert tags_of(fox) == [TAG]


async def test_a_person_counts_as_shown(session):
    user = make_user()
    camera = project()
    photo(camera, user, 0, human=[], ai=[])
    person = photo(camera, user, 1, human=[], ai=[("person", 0.9, None, None)])
    await script.flag(session, apply=True, project_id=None)
    assert tags_of(person) == [TAG]


async def test_project_id_limits_the_tags_but_not_the_save_before(session):
    # The save before is in project A, the copy in project B.
    user = make_user()
    camera_a = project()
    camera_b = project()
    photo(camera_a, user, 0, human=["fox"], ai=[("animal", 0.9, "fox", 0.95)])
    copy_in_b = photo(camera_b, user, 1, human=["fox"], ai=[("animal", 0.9, "red_deer", 0.95)])
    copy_in_a = photo(camera_a, user, 2, human=["fox"], ai=[("animal", 0.9, "badger", 0.95)])
    project_b = rows("SELECT project_id FROM cameras WHERE id = :c", c=camera_b)[0]["project_id"]
    await script.flag(session, apply=True, project_id=project_b)
    assert tags_of(copy_in_b) == [TAG]
    assert tags_of(copy_in_a) is None


async def test_remove_takes_only_this_tag_off(session):
    user = make_user()
    camera = project()
    photo(camera, user, 0, human=["fox"], ai=[("animal", 0.9, "fox", 0.95)])
    deer = photo(camera, user, 1, human=["fox"], ai=[("animal", 0.9, "red_deer", 0.95)],
                 tags=["predation event"])
    await script.flag(session, apply=True, project_id=None)

    await script.remove(session, apply=False, project_id=None)
    assert tags_of(deer) == ["predation event", TAG]

    await script.remove(session, apply=True, project_id=None)
    assert tags_of(deer) == ["predation event"]
