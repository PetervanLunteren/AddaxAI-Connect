"""What the photo routes leave in the activity log.

Verifying, flagging, tagging and noting one photo, and hiding and deleting
many. A line says who did it, on which photo and what changed. A save that
changed nothing leaves no line.
"""
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks

from auth.project_access import get_accessible_project_ids
from deployment_db import HOME, at, day, execute, make_camera, make_deployment, make_image, make_member, make_project, make_site, rows
from routers import image_admin, images
from routers.image_admin import AdminImageFilterParams, BulkImageActionRequest
from routers.images import (
    HumanObservationInput, ImageNotes, SaveVerificationRequest, SetLikeRequest, SetNeedsReviewRequest,
    SetTagsRequest,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def setup(admin):
    """Three photos of one camera, named apart."""
    project = make_project("Griend")
    camera = make_camera("CAM", project)
    deployment = make_deployment(camera, 1, make_site(project, "A", HOME), day(1), None, HOME)
    photos = [make_image(camera, deployment, at(2, second=n)) for n in range(3)]
    for number, photo in enumerate(photos):
        execute("UPDATE images SET filename = :f WHERE uuid = :u", f=f"IMG_{number}.JPG", u=photo)
    return SimpleNamespace(project=project, camera=camera, photos=photos, photo=photos[0])


def member(project, email):
    return SimpleNamespace(id=make_member(project, "project-viewer", None, email), is_superuser=False, email=email)


def lines() -> list:
    return rows("SELECT * FROM activity_events ORDER BY id")


def seen(species="fox", count=1, sex="unknown") -> HumanObservationInput:
    return HumanObservationInput(species=species, count=count, sex=sex, life_stage="unknown", behavior="unknown")


async def call(route, session, user, image, request):
    projects = await get_accessible_project_ids(user, session)
    return await route(image, request, projects, session, user)


async def verify(session, user, image, observations, is_verified=True):
    await call(images.save_verification, session, user, image,
               SaveVerificationRequest(is_verified=is_verified, observations=observations))


# One photo


async def test_a_verification_says_who_and_what_was_counted(session, setup):
    fleur = member(setup.project, "fleur@example.org")

    await verify(session, fleur, setup.photo, [seen("fox", 2, sex="female")])

    [line] = lines()
    assert line["action"] == "verification.save"
    assert line["actor_label"] == "fleur@example.org"
    assert (line["project_name"], line["target_label"]) == ("Griend", "IMG_0.JPG")
    assert line["details"] == {
        "photo": setup.photo,
        "changes": {
            "verified_by": [None, "fleur@example.org"],
            # A sex, age or behaviour nobody filled in is left out.
            "observations": [[], [{"species": "fox", "count": 2, "sex": "female"}]],
        },
    }


async def test_a_second_person_who_verifies_again_is_a_line_of_their_own(session, setup):
    fleur, bas = member(setup.project, "fleur@example.org"), member(setup.project, "bas@example.org")
    await verify(session, fleur, setup.photo, [seen("fox")])

    await verify(session, bas, setup.photo, [seen("badger")])

    second = lines()[1]
    assert second["actor_label"] == "bas@example.org"
    assert second["details"]["changes"] == {
        "verified_by": ["fleur@example.org", "bas@example.org"],
        "observations": [[{"species": "fox", "count": 1}], [{"species": "badger", "count": 1}]],
    }


async def test_saving_the_same_verification_again_leaves_no_line(session, setup):
    fleur = member(setup.project, "fleur@example.org")
    await verify(session, fleur, setup.photo, [seen("fox")])

    await verify(session, fleur, setup.photo, [seen("fox")])

    assert len(lines()) == 1


async def test_taking_a_verification_back_is_its_own_action(session, setup):
    fleur = member(setup.project, "fleur@example.org")
    await verify(session, fleur, setup.photo, [seen("fox")])

    await verify(session, fleur, setup.photo, [seen("fox")], is_verified=False)

    assert [line["action"] for line in lines()] == ["verification.save", "verification.remove"]
    assert lines()[1]["details"]["changes"] == {"verified_by": ["fleur@example.org", None]}


async def test_flag_tags_and_note_each_leave_a_line_with_old_and_new(session, setup):
    fleur = member(setup.project, "fleur@example.org")

    await call(images.set_needs_review, session, fleur, setup.photo, SetNeedsReviewRequest(needs_review=True))
    await call(images.set_image_tags, session, fleur, setup.photo, SetTagsRequest(tags=["Predation"]))
    await call(images.set_image_notes, session, fleur, setup.photo, ImageNotes(notes="look again"))
    # The same tags again, and a flag that is on already: nothing changed, no line.
    await call(images.set_image_tags, session, fleur, setup.photo, SetTagsRequest(tags=["predation"]))
    await call(images.set_needs_review, session, fleur, setup.photo, SetNeedsReviewRequest(needs_review=True))
    await call(images.set_needs_review, session, fleur, setup.photo, SetNeedsReviewRequest(needs_review=False))

    assert [(line["action"], line["details"]["changes"]) for line in lines()] == [
        ("photo.flag", {"needs_review": [False, True]}),
        ("photo.tags", {"tags": [[], ["predation"]]}),
        ("photo.notes", {"notes": [None, "look again"]}),
        ("photo.unflag", {"needs_review": [True, False]}),
    ]


async def test_a_like_is_not_logged(session, setup):
    fleur = member(setup.project, "fleur@example.org")

    await call(images.set_like, session, fleur, setup.photo, SetLikeRequest(is_liked=True))

    assert lines() == []


# Many photos


async def test_hiding_photos_keeps_the_count_and_the_names(session, setup, admin):
    admin.is_superuser = True

    await image_admin.bulk_hide_images(
        BulkImageActionRequest(image_uuids=setup.photos[:2]), project_id=setup.project, db=session, current_user=admin,
    )
    await image_admin.bulk_unhide_images(
        BulkImageActionRequest(image_uuids=setup.photos[:1]), project_id=setup.project, db=session, current_user=admin,
    )

    hidden, shown = lines()
    assert (hidden["action"], hidden["target_label"], hidden["details"]) == (
        "photo.hide", "IMG_0.JPG; IMG_1.JPG", {"count": 2})
    assert (shown["action"], shown["target_label"], shown["details"]) == ("photo.unhide", "IMG_0.JPG", {"count": 1})


async def test_deleting_by_filter_keeps_the_filter(session, setup, admin):
    admin.is_superuser = True

    await image_admin.bulk_delete_images(
        BulkImageActionRequest(filters=AdminImageFilterParams(camera_id=setup.camera)),
        BackgroundTasks(), project_id=setup.project, db=session, current_user=admin,
    )

    [line] = lines()
    assert line["action"] == "photo.delete"
    assert line["actor_label"] == "admin@example.org"
    assert line["target_label"] == "IMG_0.JPG; IMG_1.JPG; IMG_2.JPG"
    assert line["details"] == {"count": 3, "filters": {"camera_id": setup.camera}}
    assert rows("SELECT id FROM images") == []


async def test_a_delete_of_nothing_leaves_no_line(session, setup, admin):
    admin.is_superuser = True

    await image_admin.bulk_delete_images(
        BulkImageActionRequest(image_uuids=["not-a-photo"]),
        BackgroundTasks(), project_id=setup.project, db=session, current_user=admin,
    )

    assert lines() == []
