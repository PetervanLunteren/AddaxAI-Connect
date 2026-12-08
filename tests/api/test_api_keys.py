"""API keys, the parts that need no database (auth/api_keys.py, v1.py).

What a key looks like, when it counts as ending, which permissions can be
saved, and the wall between the two APIs: a key is refused where a login is
asked, and the public API is an app of its own with its own reference.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

import pytest  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from auth.api_keys import (  # noqa: E402
    ACTIVE, CAMERAS_ADD, CAMERAS_READ, EXPIRED, EXPIRING, EXPIRING_DAYS, KEY_PREFIX, LOCATIONS_READ,
    hash_key, key_status, new_key, require_scope, scopes_error,
)
from auth.users import get_jwt_strategy  # noqa: E402
from v1 import v1_app  # noqa: E402

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_a_key_has_the_prefix_and_is_never_the_same():
    first, second = new_key(), new_key()
    assert first.startswith(KEY_PREFIX)
    # 32 random bytes are 43 characters in URL-safe base64.
    assert len(first) == len(KEY_PREFIX) + 43
    assert first != second


def test_the_hash_is_a_sha256_and_not_the_key():
    key = new_key()
    assert len(hash_key(key)) == 64
    assert hash_key(key) == hash_key(key)
    assert key not in hash_key(key)


@pytest.mark.parametrize("expires_in, status", [
    (None, ACTIVE),
    (timedelta(days=EXPIRING_DAYS, seconds=1), ACTIVE),
    (timedelta(days=EXPIRING_DAYS), EXPIRING),
    (timedelta(seconds=1), EXPIRING),
    (timedelta(0), EXPIRED),
    (timedelta(days=-400), EXPIRED),
])
def test_key_status_at_its_limits(expires_in, status):
    expires_at = None if expires_in is None else NOW + expires_in
    assert key_status(expires_at, NOW) == status


def test_scopes_that_can_be_saved():
    assert scopes_error([CAMERAS_READ]) is None
    assert scopes_error([CAMERAS_READ, LOCATIONS_READ]) is None
    # Adding cameras stands alone: a key can add without reading.
    assert scopes_error([CAMERAS_ADD]) is None


def test_scopes_that_cannot_be_saved():
    assert scopes_error([]) == "Choose at least one permission"
    assert "everything:write" in scopes_error([CAMERAS_READ, "everything:write"])
    # A location is a field of a camera.
    assert scopes_error([LOCATIONS_READ]) == "Camera locations need the cameras permission"


@pytest.mark.asyncio
async def test_a_key_without_the_scope_is_refused():
    check = require_scope(LOCATIONS_READ)
    with pytest.raises(HTTPException) as refused:
        await check(key=SimpleNamespace(scopes=[CAMERAS_READ]))
    assert refused.value.status_code == 403
    assert LOCATIONS_READ in refused.value.detail
    key = SimpleNamespace(scopes=[CAMERAS_READ, LOCATIONS_READ])
    assert await check(key=key) is key


@pytest.mark.asyncio
async def test_a_key_is_not_a_login():
    """Every route of the web app reads its user through this strategy. A key
    is not a JWT, so it finds no user there and the route answers 401."""
    assert await get_jwt_strategy().read_token(new_key(), user_manager=None) is None


def mounted():
    """The public API mounted as main.py mounts it, under a parent with a
    middleware of its own."""
    parent = FastAPI()
    seen = []

    @parent.middleware("http")
    async def note(request, call_next):
        seen.append(request.url.path)
        return await call_next(request)

    @parent.get("/api/cameras")
    def internal():
        return []

    parent.mount("/api/v1", v1_app)
    return TestClient(parent), seen


def test_the_public_api_asks_for_a_key():
    client, _ = mounted()
    answer = client.get("/api/v1/cameras")
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == "Bearer"
    # A login token is no key either.
    assert client.get("/api/v1/cameras", headers={"Authorization": "Bearer eyJhbGciOi"}).status_code == 401


def test_a_slash_too_many_is_not_redirected():
    """Behind nginx a redirect would point at http, and a client that follows
    it could send its key unencrypted. So a wrong path is a 404."""
    client, _ = mounted()
    answer = client.get("/api/v1/cameras/", follow_redirects=False)
    assert answer.status_code == 404


def test_the_parent_middleware_wraps_the_public_api():
    """The request log and the database session of main.py are middleware of
    the parent. They must see a request to the mounted app too."""
    client, seen = mounted()
    client.get("/api/v1/cameras")
    assert seen == ["/api/v1/cameras"]


def test_the_reference_lists_only_the_public_routes():
    client, _ = mounted()
    assert client.get("/api/v1/docs").status_code == 200
    schema = client.get("/api/v1/openapi.json").json()
    assert set(schema["paths"]) == {"/cameras"}
    assert set(schema["paths"]["/cameras"]) == {"get", "post"}
    # The address a reader calls is under /api/v1, and the key is in the schema.
    assert schema["servers"] == [{"url": "/api/v1"}]
    assert "HTTPBearer" in schema["components"]["securitySchemes"]
    # And the parent's own schema does not list the public routes.
    assert all(not path.startswith("/api/v1") for path in client.get("/openapi.json").json()["paths"])
