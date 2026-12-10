"""
The Trend page endpoint against a real database: which places count, with
which effort and which detections. The maths on top is in
tests/api/test_rate_trend.py.

The cameras run from Monday 2 to Sunday 15 March 2026, two whole ISO weeks
(2026-W10 and 2026-W11).
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deployment_db import (
    HOME, at, call_route, day, execute, make_camera, make_deployment, make_detection, make_image,
    make_member, make_observation, make_project, make_site, offset,
)
from routers import statistics
from shared.models import User

pytestmark = pytest.mark.asyncio

SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


def _camera_at(project: int, name: str, site: int) -> tuple[int, int]:
    """A camera that stood at the site from 2 to 15 March, as a person said."""
    camera = make_camera(name, project)
    deployment = make_deployment(camera, 1, site, day(2), day(15), HOME)
    execute("UPDATE deployments SET last_day_set = true WHERE id = :d", d=deployment)
    return camera, deployment


def _two_sites(project: int):
    pond = make_site(project, "Pond", HOME)
    dune = make_site(project, "Dune", offset(HOME, east_m=2000))
    return pond, dune, _camera_at(project, "CAM-POND", pond), _camera_at(project, "CAM-DUNE", dune)


async def _trend(session, project: int, user=SERVER_ADMIN, **given):
    return await call_route(
        statistics.get_rate_trend, project_id=project, source="merged",
        accessible_project_ids=[project], db=session, current_user=user, **given,
    )


async def test_a_week_is_the_mean_of_the_site_rates(session, admin):
    """Seven foxes at the pond in week 10 and nothing at the dune: rates of
    100 and 0 per 100 trap-nights, so a mean of 50 over two sites."""
    project = make_project()
    _, _, (cam, dep), _ = _two_sites(project)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=7)

    result = await _trend(session, project)

    assert result.granularity == "week"
    assert (result.first_date, result.last_date) == (day(2), day(15))
    (line,) = result.series
    assert line.species is None
    week_10, week_11 = line.periods
    assert (week_10.period, week_10.start, week_10.end) == ("2026-W10", day(2), day(8))
    assert (week_10.n_sites, week_10.mean) == (2, pytest.approx(50.0))
    assert week_10.ci_low == 0.0
    assert (week_11.n_sites, week_11.mean) == (2, 0.0)


async def test_two_cameras_at_one_site_are_one_site_with_double_effort(session, admin):
    project = make_project()
    pond = make_site(project, "Pond", HOME)
    cam, dep = _camera_at(project, "CAM-1", pond)
    _camera_at(project, "CAM-2", pond)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=7)

    (line,) = (await _trend(session, project)).series

    week_10 = line.periods[0]
    assert (week_10.n_sites, week_10.mean) == (1, pytest.approx(50.0))  # 7 / 14 trap-nights


async def test_merged_sites_are_one_place(session, admin):
    """Apart, the pond (100) and the dune (0) are two sites with a mean of
    50. Merged, they are one place: 7 foxes over 14 trap-nights."""
    project = make_project()
    pond, dune, (cam, dep), _ = _two_sites(project)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=7)
    group = execute(
        "INSERT INTO site_groups (project_id, name) VALUES (:p, 'Valley') RETURNING id", p=project,
    )
    execute("UPDATE sites SET site_group_id = :g WHERE id IN (:a, :b)", g=group, a=pond, b=dune)

    (line,) = (await _trend(session, project)).series

    week_10 = line.periods[0]
    assert (week_10.n_sites, week_10.mean) == (1, pytest.approx(50.0))
    assert (week_10.sd, week_10.ci_low, week_10.ci_high) == (None, None, None)


async def test_a_photo_without_a_site_is_in_no_rate(session, admin):
    project = make_project()
    _, _, (cam, _), _ = _two_sites(project)
    make_observation(make_image(cam, None, at(3)), admin.id, species="fox", count=7)

    (line,) = (await _trend(session, project)).series

    assert [p.mean for p in line.periods] == [0.0, 0.0]


async def test_each_species_gets_its_own_line_and_a_person_is_one(session, admin):
    """A fox a person counted at the pond, and a person the AI saw at the
    dune. Each line reads its own detections against both sites."""
    project = make_project()
    _, _, (pond_cam, pond_dep), (dune_cam, dune_dep) = _two_sites(project)
    make_observation(make_image(pond_cam, pond_dep, at(3)), admin.id, species="Fox", count=7)
    make_detection(make_image(dune_cam, dune_dep, at(4)), category="person")

    result = await _trend(session, project, species="fox,person,roe deer", per_species=True)

    assert [line.species for line in result.series] == ["fox", "person", "roe deer"]
    week_10 = {line.species: line.periods[0] for line in result.series}
    assert week_10["fox"].mean == pytest.approx(50.0)  # 100 and 0
    assert week_10["person"].mean == pytest.approx(100 / 7 / 2)  # 0 and 1 over 7 trap-nights
    assert week_10["roe deer"].mean == 0.0
    assert all(week.n_sites == 2 for week in week_10.values())


async def test_the_summed_line_reads_only_the_species_in_the_filter(session, admin):
    project = make_project()
    _, _, (cam, dep), _ = _two_sites(project)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=7)
    make_observation(make_image(cam, dep, at(4)), admin.id, species="hare", count=7)

    (both,) = (await _trend(session, project)).series
    (fox,) = (await _trend(session, project, species="fox")).series

    assert both.periods[0].mean == pytest.approx(100.0)  # 200 and 0
    assert fox.periods[0].mean == pytest.approx(50.0)


@pytest.mark.parametrize("species", [None, "a,b,c,d,e"])
async def test_a_line_per_species_needs_one_to_four_species(session, species):
    project = make_project()
    with pytest.raises(HTTPException) as refused:
        await _trend(session, project, species=species, per_species=True)
    assert refused.value.status_code == 400


async def test_the_date_filter_cuts_the_effort_and_a_cut_week_is_a_gap(session, admin):
    project = make_project()
    _two_sites(project)

    (line,) = (await _trend(session, project, start_date=day(5))).series

    week_10, week_11 = line.periods
    assert (week_10.start, week_10.n_sites, week_10.mean) == (day(5), 0, None)
    assert (week_11.n_sites, week_11.mean) == (2, 0.0)


async def test_a_viewer_of_one_site_gets_only_that_site(session, admin):
    project = make_project()
    pond, _, (cam, dep), _ = _two_sites(project)
    make_observation(make_image(cam, dep, at(3)), admin.id, species="fox", count=7)
    viewer = await session.get(User, make_member(project, site_ids=[pond]))

    (line,) = (await _trend(session, project, user=viewer)).series

    week_10 = line.periods[0]
    assert (week_10.n_sites, week_10.mean) == (1, pytest.approx(100.0))


async def test_a_project_without_cameras_has_nothing_to_draw(session):
    result = await _trend(session, make_project())
    assert (result.first_date, result.last_date, result.series) == (None, None, [])
