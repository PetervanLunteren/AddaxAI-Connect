"""
What a separate app for project viewers reads from the API.

The garden app of Zoogdieren onthuld (private repo
zoogdieren-onthuld-dashboard) uses the routes of the web app, see "An app for
viewers" in DEVELOPERS.md. Those routes may change with the web app, and
nobody would notice that the other app broke. This test fails first.

When it fails: keep the old name next to the new one, or change the other
app, install it, and then change this list.
"""
import os
import sys

import pytest

_API = os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
if _API not in sys.path:
    sys.path.insert(0, _API)

from fastapi import FastAPI  # noqa: E402

from auth.routes import get_auth_router  # noqa: E402
from routers.images import router as images_router  # noqa: E402
from routers.statistics import router as statistics_router  # noqa: E402
from routers.users import router as users_router  # noqa: E402

# (method, path): what is sent, and the fields that are read from the answer.
# A dot goes into a nested object or the items of a list. The login and
# refresh routes describe no answer, so only their path is checked here.
USED = {
    ("post", "/auth/login"): ((), ()),
    ("post", "/auth/refresh"): ((), ()),
    ("get", "/auth/invite/validate"): (("token",), ("email",)),
    ("post", "/auth/register"): (("email", "password", "token"), ()),
    ("post", "/auth/forgot-password"): (("email",), ()),
    ("post", "/auth/reset-password"): (("token", "password"), ()),
    ("get", "/users/me/projects"): (
        (), ("projects.id", "projects.name", "projects.label_names"),
    ),
    ("get", "/api/images"): (
        ("project_id", "page", "limit", "wildlife_only", "liked", "species", "start_date"),
        ("total", "pages", "items.uuid", "items.captured_at", "items.is_liked",
         "items.is_verified", "items.observed_species", "items.thumbnail_url",
         "items.image_width", "items.image_height", "items.detections.bbox",
         "items.detections.category", "items.detections.confidence",
         "items.detections.classifications.species",
         "items.detections.classifications.confidence"),
    ),
    ("get", "/api/images/{uuid}"): (
        (),
        ("uuid", "captured_at", "is_liked", "full_image_url", "image_metadata",
         "detections.bbox", "verification.is_verified",
         "human_observations.species", "detections.category", "detections.confidence",
         "detections.classifications.species", "detections.classifications.confidence"),
    ),
    ("get", "/api/images/{uuid}/thumbnail"): ((), ()),
    ("get", "/api/images/{uuid}/full"): ((), ()),
    ("put", "/api/images/{uuid}/like"): (("is_liked",), ("is_liked",)),
    ("get", "/api/statistics/species-distribution"): (("project_id",), ("species", "count")),
    ("get", "/api/statistics/species-accumulation"): (("project_id",), ("date", "new_species")),
    ("get", "/api/statistics/activity-pattern"): (
        ("project_id", "species"), ("hours.hour", "hours.count"),
    ),
    ("get", "/api/statistics/detection-trend"): (("project_id", "species"), ("date", "count")),
}


@pytest.fixture(scope="module")
def schema() -> dict:
    app = FastAPI()
    for router in (get_auth_router(), users_router, images_router, statistics_router):
        app.include_router(router)
    return app.openapi()


def _resolve(schema: dict, node: dict) -> dict:
    """Follow references, optional fields and lists to the object itself."""
    while True:
        if "$ref" in node:
            node = schema["components"]["schemas"][node["$ref"].rsplit("/", 1)[1]]
        elif "anyOf" in node:
            node = next(option for option in node["anyOf"] if option.get("type") != "null")
        elif node.get("type") == "array":
            node = node["items"]
        else:
            return node


def _sent_names(schema: dict, operation: dict) -> set[str]:
    names = {parameter["name"] for parameter in operation.get("parameters", [])}
    for content in operation.get("requestBody", {}).get("content", {}).values():
        names |= set(_resolve(schema, content["schema"]).get("properties", {}))
    return names


@pytest.mark.parametrize("method, path", USED)
def test_the_route_still_fits_the_viewer_app(schema, method, path):
    assert method in schema["paths"].get(path, {}), f"{method.upper()} {path} is gone"
    operation = schema["paths"][path][method]
    sent, read = USED[(method, path)]
    assert set(sent) <= _sent_names(schema, operation)
    for field in read:
        node = operation["responses"]["200"]["content"]["application/json"]["schema"]
        for name in field.split("."):
            properties = _resolve(schema, node).get("properties", {})
            assert name in properties, f"{field} is gone from {method.upper()} {path}"
            node = properties[name]
