"""
The Images page and Curation answer the same filter with the same photos.

Both lists build their filters from utils/image_filters.py. Curation decides
what a "select all matching" delete removes, so a label must mean there what
it means everywhere else: an AI label counts only above the project's
thresholds and only until a person has checked the photo.
"""
from types import SimpleNamespace

import pytest

from deployment_db import (
    HOME, at, call_route, execute, make_camera, make_deployment, make_detection, make_image,
    make_observation, make_project, make_site, offset,
)
from routers.image_admin import (
    AdminImageFilterParams, BulkImageActionRequest, _resolve_target_image_ids, list_all_images,
)
from routers.images import list_images

pytestmark = pytest.mark.asyncio


@pytest.fixture
def photos(admin):
    """One photo per case, at the project's default thresholds (0.5). A
    second project with a low threshold stands next to it: a filter that
    reads the thresholds of the wrong project would call the weak boxes
    visible."""
    project = make_project()
    execute("UPDATE projects SET detection_threshold = 0.1 WHERE id = :p", p=make_project("Other"))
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
    # The detector was sure of its box, the species model saw no animal in it.
    p["mound"] = make_image(cam, at_home, at(8))
    make_detection(p["mound"], species="blank", species_confidence=0.97)
    return p


SERVER_ADMIN = SimpleNamespace(id=0, is_superuser=True)


async def on_images_page(session, project, **filters) -> set[str]:
    """The Images list as a server admin gets it, empty photos included."""
    response = await call_route(
        list_images, limit=100, show_empty=True, project_id=project,
        accessible_project_ids=[project], db=session, current_user=SERVER_ADMIN, **filters,
    )
    return {item.uuid for item in response.items}


async def in_curation(session, project, **filters) -> set[str]:
    """What Curation lists, checked against what "select all matching"
    takes for a hide, a delete or a download. Both must be the same photos."""
    response = await call_route(
        list_all_images, limit=100, project_id=project, db=session,
        current_user=SERVER_ADMIN, **filters,
    )
    listed = {item.uuid for item in response.items}
    target = BulkImageActionRequest(filters=AdminImageFilterParams(**filters))
    _, selected, _ = await _resolve_target_image_ids(session, project, target)
    assert set(selected) == listed
    return listed


@pytest.mark.parametrize("filters, expected", [
    ({"species": "fox"}, {"fox", "checked fox"}),
    ({"species": "deer"}, {"overruled fox"}),
    ({"species": "person"}, {"person"}),
    ({"species": "empty"}, {"weak fox", "weak person", "nothing", "mound"}),
    ({"species": "blank"}, set()),
    ({"species": "fox,empty"}, {"fox", "checked fox", "weak fox", "weak person", "nothing", "mound"}),
    ({"verified": "true"}, {"overruled fox", "checked fox"}),
    ({"verified": "false", "species": "fox"}, {"fox"}),
    ({"tags": "wet"}, {"nothing"}),
    ({"start_date": "2026-03-06", "end_date": "2026-03-09"}, {"person", "weak person", "nothing", "mound"}),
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
