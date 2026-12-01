"""
Where a bulk upload's photos are, and how many the pipeline is done with.

The upload table shows the sites of an upload's photos instead of the
site that was picked, because most uploads pick none: their photos find
a site by GPS. One pass over the photos answers both that and the
progress count, so the list stays as fast as it was.
"""
import uuid
from datetime import date

import pytest

from routers.bulk_upload import NO_PHOTOS, _photo_tally
from deployment_db import (
    HOME, at, execute, make_camera, make_deployment, make_image, make_project, make_site, make_user,
    offset,
)

pytestmark = pytest.mark.asyncio


def make_upload(project_id: int) -> int:
    return execute(
        """INSERT INTO bulk_upload_jobs
             (uuid, project_id, number, created_by_user_id, original_filename,
              staged_object_key, status)
           VALUES (:u, :p, (SELECT coalesce(max(number), 0) + 1 FROM bulk_upload_jobs
                            WHERE project_id = :p), :usr, 'card', 'x', 'processing')
           RETURNING id""",
        u=str(uuid.uuid4()), p=project_id, usr=make_user(f"{uuid.uuid4()}@example.org"),
    )


def photo(upload: int, camera: int, deployment, status: str = "classified") -> str:
    image = make_image(camera, deployment, at(1))
    execute(
        "UPDATE images SET bulk_upload_job_id = :j, status = :s WHERE uuid = :u",
        j=upload, s=status, u=image,
    )
    return image


@pytest.fixture
def field():
    """A project with a camera that stood at Pond and then at Reed bed."""
    project = make_project()
    camera = make_camera("CAM-1", project)
    pond = make_site(project, "Pond", HOME)
    reed = make_site(project, "Reed bed", offset(HOME, east_m=2000))
    at_pond = make_deployment(camera, 1, pond, date(2026, 1, 1), date(2026, 1, 31), HOME)
    at_reed = make_deployment(camera, 2, reed, date(2026, 2, 1), None, offset(HOME, east_m=2000))
    return {"project": project, "camera": camera, "pond": at_pond, "reed": at_reed, "reed_site": reed}


async def test_an_upload_lists_the_site_its_photos_are_on(session, field):
    upload = make_upload(field["project"])
    photo(upload, field["camera"], field["pond"])
    photo(upload, field["camera"], field["pond"])

    tally = (await _photo_tally(session, [upload]))[upload]

    assert tally.sites == ["Pond"]
    assert tally.without_site is False


async def test_photos_on_two_sites_list_both_once_by_name(session, field):
    upload = make_upload(field["project"])
    photo(upload, field["camera"], field["reed"])
    photo(upload, field["camera"], field["pond"])
    photo(upload, field["camera"], field["reed"])

    assert (await _photo_tally(session, [upload]))[upload].sites == ["Pond", "Reed bed"]


async def test_photos_without_a_site_are_flagged_next_to_the_sites(session, field):
    upload = make_upload(field["project"])
    photo(upload, field["camera"], field["pond"])
    photo(upload, field["camera"], None)

    tally = (await _photo_tally(session, [upload]))[upload]

    assert tally.sites == ["Pond"]
    assert tally.without_site is True


async def test_an_upload_without_photos_is_not_in_the_tally(session, field):
    upload = make_upload(field["project"])

    tallies = await _photo_tally(session, [upload])

    assert tallies.get(upload, NO_PHOTOS) == NO_PHOTOS


async def test_photos_of_other_uploads_stay_out(session, field):
    mine, other = make_upload(field["project"]), make_upload(field["project"])
    elsewhere = make_project("Elsewhere")
    foreign = make_upload(elsewhere)
    photo(mine, field["camera"], field["pond"])
    photo(other, field["camera"], field["reed"])
    photo(foreign, make_camera("CAM-2", elsewhere), None)

    tallies = await _photo_tally(session, [mine])

    assert list(tallies) == [mine]
    assert tallies[mine].sites == ["Pond"]
    assert tallies[mine].without_site is False


async def test_progress_counts_the_photos_the_pipeline_is_done_with(session, field):
    # Spread over two sites, so the count is summed over the groups.
    upload = make_upload(field["project"])
    photo(upload, field["camera"], field["pond"], "classified")
    photo(upload, field["camera"], field["reed"], "classified")
    photo(upload, field["camera"], field["reed"], "failed")
    photo(upload, field["camera"], field["pond"], "pending")
    photo(upload, field["camera"], None, "processing")

    assert (await _photo_tally(session, [upload]))[upload].done == 3


async def test_a_deployment_moved_to_another_site_moves_the_upload_along(session, field):
    upload = make_upload(field["project"])
    photo(upload, field["camera"], field["pond"])
    execute("UPDATE deployments SET site_id = :s WHERE id = :d", s=field["reed_site"], d=field["pond"])

    assert (await _photo_tally(session, [upload]))[upload].sites == ["Reed bed"]
