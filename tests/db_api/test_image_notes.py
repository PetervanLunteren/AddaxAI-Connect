"""
The note of an image has its own route, apart from the verification.

A note used to be saved by sending the whole verification again, so writing
one made that user the person who verified the image.
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from auth.project_access import get_accessible_project_ids
from deployment_db import (
    HOME, at, day, execute, make_camera, make_deployment, make_image, make_member, make_observation,
    make_project, make_site, rows,
)
from routers import images
from routers.images import (
    HumanObservationInput, ImageNotes, SaveVerificationRequest, SetLikeRequest, SetNeedsReviewRequest,
    SetTagsRequest,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def setup(admin):
    """A photo at site A that the admin verified, and a second site."""
    project = make_project()
    camera = make_camera("CAM", project)
    site = make_site(project, "A", HOME)
    image = make_image(camera, make_deployment(camera, 1, site, day(1), None, HOME), at(2))
    make_observation(image, admin.id, species="fox", count=2)
    execute("UPDATE images SET verified_by_user_id = :by, verified_at = '2026-03-03' WHERE uuid = :u",
            by=admin.id, u=image)
    return SimpleNamespace(project=project, image=image, site=site, other_site=make_site(project, "B", HOME))


def member(project, site_ids=None, email="member@example.org"):
    return SimpleNamespace(
        id=make_member(project, "project-viewer", site_ids, email), is_superuser=False, email=email,
    )


def stored(image: str) -> tuple:
    """Everything the verification wrote, and the note apart."""
    [row] = rows("SELECT id, verification_notes, is_verified, verified_at, verified_by_user_id"
                 " FROM images WHERE uuid = :u", u=image)
    seen = rows("SELECT * FROM human_observations WHERE image_id = :i", i=row["id"])
    verification = {key: value for key, value in row.items() if key != "verification_notes"}
    return row["verification_notes"], (verification, [dict(one) for one in seen])


async def call(route, session, user, image, request):
    projects = await get_accessible_project_ids(user, session)
    return await route(image, request, projects, session, user)


async def test_a_note_leaves_the_verification_as_it_was(session, setup):
    _note, verification = stored(setup.image)
    user = member(setup.project)

    answer = await call(images.set_image_notes, session, user, setup.image, ImageNotes(notes="limping"))
    assert answer.notes == "limping"
    assert stored(setup.image) == ("limping", verification)

    await call(images.set_image_notes, session, user, setup.image, ImageNotes(notes=None))
    assert stored(setup.image) == (None, verification)


async def test_a_verification_leaves_the_note_as_it_was(session, setup):
    user = member(setup.project)
    await call(images.set_image_notes, session, user, setup.image, ImageNotes(notes="limping"))
    for is_verified in (False, True):
        answer = await call(images.save_verification, session, user, setup.image, SaveVerificationRequest(
            is_verified=is_verified,
            observations=[HumanObservationInput(
                species="fox", count=1, sex="unknown", life_stage="unknown", behavior="unknown",
            )],
        ))
        assert answer.verification.notes == "limping"


@pytest.mark.parametrize("word", ["blank", "Blank", "empty", "False detection", "vide"])
async def test_a_word_for_no_animal_cannot_be_saved_as_a_species(session, setup, word):
    """The species field takes free text. Saved, such a word would count as
    an animal in every chart and export. Nothing is written, also not the
    rows next to it."""
    user = member(setup.project)
    before = stored(setup.image)
    rows = [
        HumanObservationInput(species=species, count=1, sex="unknown", life_stage="unknown", behavior="unknown")
        for species in ("fox", word)
    ]
    with pytest.raises(HTTPException) as refused:
        await call(images.save_verification, session, user, setup.image, SaveVerificationRequest(
            is_verified=True, observations=rows,
        ))
    assert refused.value.status_code == 400 and word in refused.value.detail
    assert stored(setup.image) == before


async def test_an_empty_photo_is_verified_without_observations(session, setup):
    answer = await call(images.save_verification, session, member(setup.project), setup.image, SaveVerificationRequest(
        is_verified=True, observations=[],
    ))
    assert answer.verification.is_verified and answer.human_observations == []


async def test_a_note_must_be_sent():
    with pytest.raises(ValidationError):
        ImageNotes()


@pytest.mark.parametrize("route, request_", [
    (images.set_image_notes, ImageNotes(notes="x")),
    (images.set_like, SetLikeRequest(is_liked=True)),
    (images.set_needs_review, SetNeedsReviewRequest(needs_review=True)),
    (images.set_image_tags, SetTagsRequest(tags=["x"])),
], ids=["note", "like", "review flag", "tags"])
async def test_who_may_change_an_image(session, setup, route, request_):
    """The four routes share one check."""
    here = member(setup.project, [setup.site], "here@example.org")
    elsewhere = member(setup.project, [setup.other_site], "elsewhere@example.org")
    stranger = member(make_project("Other"), None, "stranger@example.org")

    await call(route, session, here, setup.image, request_)
    for user, image, status in (
        (elsewhere, setup.image, 404), (stranger, setup.image, 403), (here, "no-such-image", 404),
    ):
        with pytest.raises(HTTPException) as refused:
            await call(route, session, user, image, request_)
        assert refused.value.status_code == status
