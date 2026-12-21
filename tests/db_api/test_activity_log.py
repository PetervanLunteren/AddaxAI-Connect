"""The activity log against a real database (utils/activity.py, routers/activity.py).

A line is saved with the change it describes, or not at all. A project admin
reads the lines of their project, a server admin every line on the server,
also those of a project that is gone.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deployment_db import execute, make_member, make_project, make_user, rows
from auth.permissions import require_project_admin_access
from routers.activity import Filters, list_project_activity, list_server_activity
from shared.models import User
from utils.activity import MAX_NAMES, record_activity, record_per_project

pytestmark = pytest.mark.asyncio


def person(user_id: int, email: str):
    return SimpleNamespace(id=user_id, email=email)


def filters(**given) -> Filters:
    """The filters as FastAPI would hand them over."""
    asked = dict(group=None, search=None, since=None, until=None, before_id=None, limit=100)
    return Filters(**{**asked, **given})


async def write(session, actor, action, **given) -> None:
    await record_activity(session, actor, action, **given)
    await session.commit()


@pytest.fixture
def fleur():
    return person(make_user("fleur@example.org"), "fleur@example.org")


# Writing


async def test_a_line_keeps_who_what_and_the_names_of_that_moment(session, fleur):
    project = make_project("Griend")

    await write(session, fleur, "site.update", project_id=project, target="Dune",
                details={"changes": {"name": ["Duin", "Dune"]}})

    line = rows("SELECT * FROM activity_events")[0]
    assert line["actor_user_id"] == fleur.id
    assert line["actor_label"] == "fleur@example.org"
    assert (line["project_id"], line["project_name"]) == (project, "Griend")
    assert line["action"] == "site.update"
    assert line["target_label"] == "Dune"
    assert line["details"] == {"changes": {"name": ["Duin", "Dune"]}}
    assert line["created_at"] is not None


async def test_a_line_is_not_saved_when_the_change_is_rolled_back(session, fleur):
    project = make_project()

    await record_activity(session, fleur, "site.delete", project_id=project, target="Dune")
    await session.rollback()

    assert rows("SELECT * FROM activity_events") == []


async def test_an_update_that_changed_nothing_leaves_no_line(session, fleur):
    await write(session, fleur, "server.settings", details={"changes": {}})

    assert rows("SELECT * FROM activity_events") == []


async def test_an_action_on_many_keeps_the_full_count_and_the_first_names(session, fleur):
    project = make_project()
    many = [f"IMG_{n:04}.JPG" for n in range(MAX_NAMES + 50)]

    await write(session, fleur, "photo.hide", project_id=project, names=many, details={"keep_records": True})
    # A caller that read only the first names says how many there are.
    await write(session, fleur, "photo.delete", project_id=project, names=many[:3], count=4200)
    # One name: the count says nothing, so it is left out.
    await write(session, fleur, "photo.unhide", project_id=project, names=many[:1])
    # No names: nothing was touched, no line.
    await write(session, fleur, "photo.unhide", project_id=project, names=[])

    hidden, deleted, single = rows("SELECT * FROM activity_events ORDER BY id")
    assert hidden["target_label"].split("; ") == many[:MAX_NAMES]
    assert hidden["details"] == {"count": MAX_NAMES + 50, "keep_records": True}
    assert (deleted["target_label"], deleted["details"]) == ("IMG_0000.JPG; IMG_0001.JPG; IMG_0002.JPG", {"count": 4200})
    assert (single["target_label"], single["details"]) == ("IMG_0000.JPG", None)


async def test_things_of_several_projects_are_a_line_per_project(session, fleur):
    griend, texel = make_project("Griend"), make_project("Texel")

    await record_per_project(
        session, fleur, "server.rejected_delete", [(griend, "a.jpg"), (texel, "b.jpg"), (griend, "c.jpg"), (None, "d.jpg")],
    )
    await session.commit()

    assert [(line["project_name"], line["target_label"]) for line in rows("SELECT * FROM activity_events ORDER BY id")] == [
        ("Griend", "a.jpg; c.jpg"), ("Texel", "b.jpg"), (None, "d.jpg"),
    ]


async def test_an_unknown_action_is_refused(session, fleur):
    with pytest.raises(ValueError, match="Unknown activity action"):
        await record_activity(session, fleur, "site.explode")


async def test_an_api_key_is_the_actor_of_what_it_did(session):
    project = make_project()
    key = SimpleNamespace(id=7, name="Fleet platform")

    await write(session, key, "camera.create", project_id=project, target="861943071188840")

    line = rows("SELECT * FROM activity_events")[0]
    assert line["actor_user_id"] is None
    assert line["actor_label"] == "Fleet platform"
    page = await list_project_activity(project_id=project, filters=filters(), user=None, db=session)
    assert page.events[0].by_api_key is True


# Reading


async def test_a_project_admin_reads_only_their_project(session, fleur):
    griend, texel = make_project("Griend"), make_project("Texel")
    await write(session, fleur, "site.delete", project_id=griend, target="Dune")
    await write(session, fleur, "site.delete", project_id=texel, target="Slufter")
    await write(session, fleur, "server.settings", details={"changes": {"timezone": ["UTC", "Europe/Amsterdam"]}})

    page = await list_project_activity(project_id=griend, filters=filters(), user=fleur, db=session)

    assert [event.target_label for event in page.events] == ["Dune"]


async def test_a_viewer_is_refused(session):
    project = make_project()
    viewer = await session.get(User, make_member(project, "project-viewer"))

    with pytest.raises(HTTPException) as refused:
        await require_project_admin_access(project_id=project, user=viewer, db=session)

    assert refused.value.status_code == 403


async def test_a_server_admin_reads_everything_newest_first(session, fleur):
    griend = make_project("Griend")
    await write(session, fleur, "site.delete", project_id=griend, target="Dune")
    await write(session, fleur, "server.settings", details={"changes": {"timezone": ["UTC", "Europe/Amsterdam"]}})

    everything = await list_server_activity(project_id=None, filters=filters(), user=fleur, db=session)
    one_project = await list_server_activity(project_id=griend, filters=filters(), user=fleur, db=session)

    assert [event.action for event in everything.events] == ["server.settings", "site.delete"]
    assert [event.action for event in one_project.events] == ["site.delete"]


async def test_the_lines_of_a_deleted_project_stay_for_the_server_admin(session, fleur):
    project = make_project("Griend")
    await write(session, fleur, "site.delete", project_id=project, target="Dune")

    execute("DELETE FROM projects WHERE id = :p", p=project)

    page = await list_server_activity(project_id=None, filters=filters(), user=fleur, db=session)
    assert [(event.project_name, event.target_label) for event in page.events] == [("Griend", "Dune")]


async def test_the_lines_of_a_deleted_user_keep_the_email(session, fleur):
    await write(session, fleur, "server.telegram_remove")

    execute("DELETE FROM users WHERE id = :u", u=fleur.id)

    page = await list_server_activity(project_id=None, filters=filters(), user=None, db=session)
    assert page.events[0].actor_label == "fleur@example.org"


async def test_the_type_filter_takes_one_group(session, fleur):
    project = make_project()
    await write(session, fleur, "verification.save", project_id=project, target="IMG_0001.JPG")
    await write(session, fleur, "photo.delete", project_id=project, details={"count": 3})

    page = await list_project_activity(project_id=project, filters=filters(group="verification"), user=fleur, db=session)

    assert [event.action for event in page.events] == ["verification.save"]
    with pytest.raises(HTTPException) as refused:
        filters(group="nonsense")
    assert refused.value.status_code == 400


async def test_the_search_matches_the_user_and_the_name_of_the_thing(session, fleur):
    project = make_project()
    bas = person(make_user("bas@example.org"), "bas@example.org")
    await write(session, fleur, "site.delete", project_id=project, target="Dune 100%")
    await write(session, bas, "site.delete", project_id=project, target="Slufter")

    async def found(search):
        page = await list_project_activity(project_id=project, filters=filters(search=search), user=fleur, db=session)
        return [event.target_label for event in page.events]

    assert await found("BAS@") == ["Slufter"]
    assert await found("dune") == ["Dune 100%"]
    # A percent sign is a character to look for, not a wildcard.
    assert await found("%") == ["Dune 100%"]


async def test_the_search_finds_the_lines_of_a_project_that_is_gone(session, fleur):
    griend, texel = make_project("Griend"), make_project("Texel")
    await write(session, fleur, "site.delete", project_id=griend, target="Dune")
    await write(session, fleur, "site.delete", project_id=texel, target="Slufter")
    execute("DELETE FROM projects WHERE id = :p", p=griend)

    page = await list_server_activity(project_id=None, filters=filters(search="grie"), user=fleur, db=session)

    assert [(event.project_name, event.target_label) for event in page.events] == [("Griend", "Dune")]


async def test_the_date_filter_takes_since_and_until(session, fleur):
    project = make_project()
    await write(session, fleur, "site.delete", project_id=project, target="old")
    await write(session, fleur, "site.delete", project_id=project, target="new")
    execute("UPDATE activity_events SET created_at = now() - interval '10 days' WHERE target_label = 'old'")
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)

    async def found(**given):
        page = await list_project_activity(project_id=project, filters=filters(**given), user=fleur, db=session)
        return [event.target_label for event in page.events]

    assert await found(since=week_ago) == ["new"]
    assert await found(until=week_ago) == ["old"]


async def test_the_next_page_starts_below_the_last_line(session, fleur):
    project = make_project()
    for number in range(5):
        await write(session, fleur, "site.delete", project_id=project, target=f"site {number}")

    first = await list_project_activity(project_id=project, filters=filters(limit=2), user=fleur, db=session)
    second = await list_project_activity(
        project_id=project, filters=filters(limit=2, before_id=first.events[-1].id), user=fleur, db=session,
    )
    last = await list_project_activity(
        project_id=project, filters=filters(limit=2, before_id=second.events[-1].id), user=fleur, db=session,
    )

    assert [event.target_label for event in first.events] == ["site 4", "site 3"]
    assert [event.target_label for event in second.events] == ["site 2", "site 1"]
    assert [event.target_label for event in last.events] == ["site 0"]
    assert (first.has_more, second.has_more, last.has_more) == (True, True, False)
