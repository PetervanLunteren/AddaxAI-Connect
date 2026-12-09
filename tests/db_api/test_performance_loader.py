"""
What the performance page and the threshold check read, and the
independence summary.

The loader fetches plain columns and groups them by hand, where the ORM
used to do it. So the grouping is checked here against a real database:
which images come back, and that every observation, detection and
classification lands on its own image.
"""
from types import SimpleNamespace

import pytest

from deployment_db import (
    HOME, at, call_route, hide, make_camera, make_deployment, make_detection, make_image,
    make_observation, make_project, make_site, offset,
)
from routers import statistics

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


def _as_plain(images) -> list:
    """The loaded images as plain data, in one fixed order whatever order
    they came in. Sorted by their text, because a deployment can be None."""
    return sorted(
        (
            (
                image.deployment_id,
                sorted((o.species, o.count) for o in image.human_observations),
                sorted(
                    (d.category, d.confidence, [(c.species, c.confidence) for c in d.classifications])
                    for d in image.detections
                ),
            )
            for image in images
        ),
        key=repr,
    )


async def test_the_loader_gives_each_image_its_own_rows(session, admin):
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)

    # Two foxes seen by a person, the AI found a fox and a person.
    both = make_image(cam, dep, at(2))
    make_observation(both, admin.id, species="fox", count=2)
    make_observation(both, admin.id, species="person")
    make_detection(both, species="fox", confidence=0.8, species_confidence=0.7)
    make_detection(both, category="person", confidence=0.6)

    # Checked and empty, the AI saw a hare.
    wrong = make_image(cam, dep, at(3))
    make_observation(wrong, admin.id, species="hare")
    make_detection(wrong, species="deer", confidence=0.9, species_confidence=0.4)

    # A verified photo without a deployment and without any detection.
    make_observation(make_image(cam, None, at(4)), admin.id, species="fox")

    images = await statistics._load_verified_images(session, project)

    assert _as_plain(images) == sorted([
        (dep, [("fox", 2), ("person", 1)],
         [("animal", 0.8, [("fox", 0.7)]), ("person", 0.6, [])]),
        (dep, [("hare", 1)], [("animal", 0.9, [("deer", 0.4)])]),
        (None, [("fox", 1)], []),
    ], key=repr)


async def test_the_loader_leaves_out_what_does_not_count(session, admin):
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)
    other_project = make_project("Other")
    other_cam = make_camera("OTHER", other_project)

    make_observation(make_image(cam, dep, at(2)), admin.id, species="fox")

    make_detection(make_image(cam, dep, at(3)), species="hare")  # not verified
    hidden = make_image(cam, dep, at(4))
    make_observation(hidden, admin.id, species="dog")
    hide(hidden)
    make_observation(make_image(other_cam, None, at(5)), admin.id, species="deer")

    images = await statistics._load_verified_images(session, project)

    assert [[o.species for o in image.human_observations] for image in images] == [["fox"]]


async def test_the_loader_follows_the_site_and_date_filters(session, admin):
    project = make_project()
    cam_a, cam_b = make_camera("A", project), make_camera("B", project)
    site_a = make_site(project, "A", HOME)
    far = offset(HOME, north_m=1500)
    site_b = make_site(project, "B", far)
    dep_a = make_deployment(cam_a, 1, site_a, at(1).date(), None, HOME)
    dep_b = make_deployment(cam_b, 1, site_b, at(1).date(), None, far)

    make_observation(make_image(cam_a, dep_a, at(2)), admin.id, species="fox")
    make_observation(make_image(cam_a, dep_a, at(10)), admin.id, species="hare")
    make_observation(make_image(cam_b, dep_b, at(2)), admin.id, species="deer")

    async def species(**filters) -> set:
        images = await statistics._load_verified_images(session, project, **filters)
        return {o.species for image in images for o in image.human_observations}

    assert await species(site_id_list=[site_a]) == {"fox", "hare"}
    assert await species(start_date=at(5).date()) == {"hare"}
    assert await species(end_date=at(5).date()) == {"fox", "deer"}
    assert await species(site_id_list=[site_b], start_date=at(5).date()) == set()


async def test_the_performance_page_pairs_what_the_loader_gives(session, admin):
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)

    right = make_image(cam, dep, at(2))
    make_observation(right, admin.id, species="fox")
    make_detection(right, species="fox")
    wrong = make_image(cam, dep, at(3))
    make_observation(wrong, admin.id, species="hare")
    make_detection(wrong, species="fox")

    result = await call_route(
        statistics.get_performance, project_id=project,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )

    assert result.total_verified_images == 2
    assert result.matrix_subjects == 2
    assert result.matrix_correct == 1
    assert {(row.species, row.human_count, row.ai_count) for row in result.aggregate} == {
        ("fox", 1, 2), ("hare", 1, 0),
    }


async def test_the_independence_summary_counts_animals_and_events(session, admin):
    """Three photos of foxes: one and three foxes within a minute, two foxes
    a day later. Six foxes photo by photo, two events, and five foxes when
    each event counts its largest group."""
    project = make_project()
    cam = make_camera("CAM", project)
    dep = make_deployment(cam, 1, make_site(project, "A", HOME), at(1).date(), None, HOME)

    make_observation(make_image(cam, dep, at(2)), admin.id, species="fox", count=1)
    make_observation(make_image(cam, dep, at(2, second=30)), admin.id, species="fox", count=3)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=2)

    result = await call_route(
        statistics.get_independence_summary, project_id=project, interval_minutes=30,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN,
    )

    assert (result.raw_total, result.independent_total, result.independent_event_total) == (6, 5, 2)
    assert [
        (s.species, s.raw_count, s.independent_count, s.independent_event_count)
        for s in result.species
    ] == [("fox", 6, 5, 2)]
