"""
The Images page and Curation answer the same filter with the same photos.

Both lists build their filters from utils/image_filters.py. Curation decides
what a "select all matching" delete removes, so a label must mean there what
it means everywhere else: an AI label counts only above the project's
thresholds and only until a person has checked the photo.
"""
import inspect
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from deployment_db import (
    HOME, at, execute, make_camera, make_deployment, make_detection, make_image,
    make_observation, make_project, make_site, offset,
)
from routers.image_admin import _build_filter_clauses
from routers.images import list_images
from shared.models import Camera, Image, Project

pytestmark = pytest.mark.asyncio


@pytest.fixture
def photos(admin):
    """One photo per case, at the project's default thresholds (0.5)."""
    project = make_project()
    cam = make_camera("CAM", project)
    home = make_site(project, "Home", HOME)
    pond = make_site(project, "Pond", offset(HOME, east_m=500))
    execute("""UPDATE sites SET tags = '["wet"]' WHERE id = :s""", s=pond)
    at_home = make_deployment(cam, 1, home, at(1).date(), at(8).date(), HOME)
    at_pond = make_deployment(cam, 2, pond, at(9).date(), None, offset(HOME, east_m=500))

    p = {"project": project}
    p["fox"] = make_image(cam, at_home, at(2))
    make_detection(p["fox"], species="fox")
    p["weak fox"] = make_image(cam, at_home, at(3))
    make_detection(p["weak fox"], confidence=0.2, species="fox")
    p["overruled fox"] = make_image(cam, at_home, at(4))
    make_detection(p["overruled fox"], species="fox")
    make_observation(p["overruled fox"], admin.id, species="deer")
    p["checked fox"] = make_image(cam, at_home, at(5))
    make_observation(p["checked fox"], admin.id, species="fox")
    p["person"] = make_image(cam, at_home, at(6))
    make_detection(p["person"], category="person")
    p["weak person"] = make_image(cam, at_home, at(7))
    make_detection(p["weak person"], category="person", confidence=0.2)
    p["nothing"] = make_image(cam, at_pond, at(9, hour=14))
    return p


async def on_images_page(session, project, **filters) -> set[str]:
    """The Images list as a server admin gets it, empty photos included."""
    defaults = {
        name: getattr(param.default, "default", param.default)
        for name, param in inspect.signature(list_images).parameters.items()
    }
    response = await list_images(**{
        **defaults, "limit": 100, "show_empty": True, "project_id": project,
        "accessible_project_ids": [project], "db": session,
        "current_user": SimpleNamespace(id=0, is_superuser=True), **filters,
    })
    return {item.uuid for item in response.items}


async def in_curation(session, project, **filters) -> set[str]:
    clauses = await _build_filter_clauses(session, project, **filters)
    result = await session.execute(
        select(Image.uuid)
        .join(Camera, Camera.id == Image.camera_id)
        .join(Project, Project.id == Camera.project_id)
        .where(*clauses)
    )
    return set(result.scalars())


@pytest.mark.parametrize("filters, expected", [
    ({"species": "fox"}, {"fox", "checked fox"}),
    ({"species": "deer"}, {"overruled fox"}),
    ({"species": "person"}, {"person"}),
    ({"species": "empty"}, {"weak fox", "weak person", "nothing"}),
    ({"species": "fox,empty"}, {"fox", "checked fox", "weak fox", "weak person", "nothing"}),
    ({"verified": "true"}, {"overruled fox", "checked fox"}),
    ({"verified": "false", "species": "fox"}, {"fox"}),
    ({"tags": "wet"}, {"nothing"}),
    ({"start_date": "2026-03-06", "end_date": "2026-03-09"}, {"person", "weak person", "nothing"}),
    ({"min_detection_confidence": 0.8}, {"fox", "person"}),
    ({"max_detection_confidence": 0.8}, set()),
    ({"min_classification_confidence": 0.8}, {"fox"}),
], ids=lambda value: ", ".join(f"{k}={v}" for k, v in value.items()) if isinstance(value, dict) else "")
async def test_both_lists_give_the_same_photos(session, photos, filters, expected):
    project = photos["project"]
    wanted = {photos[name] for name in expected}
    assert await on_images_page(session, project, **filters) == wanted
    assert await in_curation(session, project, **filters) == wanted


@pytest.mark.parametrize("bad", [{"start_date": "yesterday"}, {"end_date": "2026-13-45"}])
async def test_a_date_that_is_no_date_is_refused_by_both(session, photos, bad):
    from fastapi import HTTPException

    for listing in (on_images_page, in_curation):
        with pytest.raises(HTTPException) as refused:
            await listing(session, photos["project"], **bad)
        assert refused.value.status_code == 400
