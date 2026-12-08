"""API keys against a real database (routers/api_keys.py, auth/api_keys.py).

An admin makes a key and sees it once. After that the server holds only its
hash. A project admin manages the keys of their project and sees which
server keys can read it too, without what is the server admin's business.
And the check at the door of the public API: which keys pass.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deployment_db import execute, make_api_key, make_member, make_project, make_user, rows, scalar
import routers.api_keys as api_keys
from auth.api_keys import CAMERAS_READ, LOCATIONS_READ, authenticate, hash_key
from routers.api_keys import (
    ApiKeyCreate, create_project_key, create_server_key, list_project_keys, list_server_keys,
    revoke_project_key, revoke_server_key,
)

pytestmark = pytest.mark.asyncio


def person(user_id: int, email: str):
    """The routes read the id and the email of the admin that the permission
    check hands them."""
    return SimpleNamespace(id=user_id, email=email)


def new(name="Fleet", scopes=(CAMERAS_READ,), days=365):
    return ApiKeyCreate(name=name, scopes=list(scopes), expires_in_days=days)


def now():
    return datetime.now(timezone.utc)


# Making and listing


async def test_a_key_is_shown_once_and_only_its_hash_is_kept(session):
    project = make_project()
    admin = person(make_member(project, "project-admin", email="fleur@example.org"), "fleur@example.org")

    made = await create_project_key(project_id=project, body=new(), user=admin, db=session)

    assert made.key.startswith("aac_")
    assert made.key_hint == made.key[-4:]
    assert made.created_by == "fleur@example.org"
    assert made.status == "active"
    stored = rows("SELECT * FROM api_keys")[0]
    assert stored["key_hash"] == hash_key(made.key)
    assert made.key not in str(dict(stored))

    listed = await list_project_keys(project_id=project, user=admin, db=session)
    assert [k.name for k in listed.keys] == ["Fleet"]
    assert made.key not in listed.model_dump_json()
    assert stored["key_hash"] not in listed.model_dump_json()


async def test_the_expiry_is_counted_from_now(session):
    project = make_project()
    admin = person(make_user(), "admin@example.org")

    a_month = await create_project_key(project_id=project, body=new(days=30), user=admin, db=session)
    for_ever = await create_project_key(project_id=project, body=new(days=None), user=admin, db=session)

    assert timedelta(days=29, hours=23) < a_month.expires_at - now() <= timedelta(days=30)
    assert for_ever.expires_at is None


async def test_a_name_and_known_permissions_are_asked(session):
    project = make_project()
    admin = person(make_user(), "admin@example.org")
    for body in [new(name="   "), new(scopes=()), new(scopes=("cameras:delete",)), new(scopes=(LOCATIONS_READ,))]:
        with pytest.raises(HTTPException) as refused:
            await create_project_key(project_id=project, body=body, user=admin, db=session)
        assert refused.value.status_code == 400
    assert scalar("SELECT count(*) FROM api_keys") == 0


async def test_no_keys_on_a_demo_server(session, monkeypatch):
    """The demo visitor is a project admin there."""
    monkeypatch.setattr(api_keys, "settings", SimpleNamespace(demo_mode=True))
    with pytest.raises(HTTPException) as refused:
        await create_project_key(project_id=make_project(), body=new(), user=person(make_user(), "a@b.c"), db=session)
    assert refused.value.status_code == 403
    assert scalar("SELECT count(*) FROM api_keys") == 0


async def test_a_project_lists_every_key_that_works_in_it(session):
    """Its own keys first, then the server keys: a project admin sees who
    else can reach the project, and who made that key."""
    griend, texel = make_project("Griend"), make_project("Texel")
    admin = person(make_user("peter@example.org"), "peter@example.org")
    await create_project_key(project_id=griend, body=new("Griend key"), user=admin, db=session)
    await create_project_key(project_id=texel, body=new("Texel key"), user=admin, db=session)
    await create_server_key(body=new("Fleet", days=None), user=admin, db=session)

    listed = (await list_project_keys(project_id=griend, user=admin, db=session)).keys

    assert [(k.name, k.server_wide, k.created_by) for k in listed] == [
        ("Griend key", False, "peter@example.org"),
        ("Fleet", True, "peter@example.org"),
    ]
    of_server = (await list_server_keys(user=admin, db=session)).keys
    assert [(k.name, k.server_wide) for k in of_server] == [("Fleet", True)]


# Revoking


async def test_revoking_removes_the_key(session):
    project = make_project()
    admin = person(make_user(), "admin@example.org")
    made = await create_project_key(project_id=project, body=new(), user=admin, db=session)

    await revoke_project_key(project_id=project, key_id=made.id, user=admin, db=session)

    assert scalar("SELECT count(*) FROM api_keys") == 0
    with pytest.raises(HTTPException) as refused:
        await authenticate(session, made.key, now())
    assert refused.value.status_code == 401


async def test_a_key_is_only_revoked_where_it_belongs(session):
    """Not through another project, and a server key not through a project."""
    griend, texel = make_project("Griend"), make_project("Texel")
    admin = person(make_user(), "admin@example.org")
    of_griend = await create_project_key(project_id=griend, body=new(), user=admin, db=session)
    of_server = await create_server_key(body=new(), user=admin, db=session)

    for attempt in [
        revoke_project_key(project_id=texel, key_id=of_griend.id, user=admin, db=session),
        revoke_project_key(project_id=griend, key_id=of_server.id, user=admin, db=session),
        revoke_server_key(key_id=of_griend.id, user=admin, db=session),
        revoke_server_key(key_id=9999, user=admin, db=session),
    ]:
        with pytest.raises(HTTPException) as refused:
            await attempt
        assert refused.value.status_code == 404
    assert scalar("SELECT count(*) FROM api_keys") == 2


async def test_keys_go_with_their_project_and_outlive_their_maker(session):
    griend, texel = make_project("Griend"), make_project("Texel")
    maker = make_user("gone@example.org")
    admin = person(maker, "gone@example.org")
    await create_project_key(project_id=griend, body=new("Griend key"), user=admin, db=session)
    kept = await create_project_key(project_id=texel, body=new("Texel key"), user=admin, db=session)

    execute("DELETE FROM projects WHERE id = :p", p=griend)
    execute("DELETE FROM users WHERE id = :u", u=maker)

    assert [r["name"] for r in rows("SELECT name FROM api_keys")] == ["Texel key"]
    # A key is not a person's: it still works, and only the name of its maker is gone.
    assert (await authenticate(session, kept.key, now())).id == kept.id
    listed = await list_project_keys(project_id=texel, user=person(make_user(), "new@example.org"), db=session)
    assert listed.keys[0].created_by is None


# The check at the door of the public API


async def test_a_good_key_passes(session):
    project = make_project()
    key_id = make_api_key(project, "aac_good", scopes=(CAMERAS_READ, LOCATIONS_READ))
    key = await authenticate(session, "aac_good", now())
    assert (key.id, key.project_id, key.scopes) == (key_id, project, [CAMERAS_READ, LOCATIONS_READ])


@pytest.mark.parametrize("token, detail", [
    (None, "An API key is required"),
    ("", "An API key is required"),
    ("eyJhbGciOiJIUzI1NiJ9.a.b", "An API key is required"),  # a login token
    ("aac_unknown", "Invalid API key"),
    ("aac_ended", "This API key has expired"),
])
async def test_keys_that_do_not_pass(session, token, detail):
    make_api_key(make_project(), "aac_ended", expires_in_days=-1)
    with pytest.raises(HTTPException) as refused:
        await authenticate(session, token, now())
    assert refused.value.status_code == 401
    assert refused.value.detail == detail
    assert refused.value.headers == {"WWW-Authenticate": "Bearer"}


async def test_a_key_that_ends_soon_still_passes(session):
    make_api_key(None, "aac_soon", expires_in_days=1)
    assert (await authenticate(session, "aac_soon", now())).project_id is None


async def test_last_use_is_stamped_at_most_every_five_minutes(session):
    key_id = make_api_key(make_project(), "aac_used")

    def last_used():
        return scalar("SELECT last_used_at FROM api_keys WHERE id = :i", i=key_id)

    assert last_used() is None
    await authenticate(session, "aac_used", now())
    first = last_used()
    assert first is not None

    await authenticate(session, "aac_used", now())
    assert last_used() == first

    execute("UPDATE api_keys SET last_used_at = now() - interval '6 minutes' WHERE id = :i", i=key_id)
    await authenticate(session, "aac_used", now())
    assert last_used() > first - timedelta(minutes=1)
    assert now() - last_used() < timedelta(minutes=1)
