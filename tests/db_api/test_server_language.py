"""
The server's language (utils/language.py, PATCH /api/admin/server-settings).

Everyone who never chose a language follows it, and a choice always stays.
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from deployment_db import execute, make_user, scalar
from routers.admin import ServerSettingsUpdateRequest, get_server_settings, update_server_settings
from routers.users import LanguageUpdate, set_my_language
from shared.models import ServerSettings, User
from utils.language import get_server_language

pytestmark = pytest.mark.asyncio

ADMIN = SimpleNamespace(id=1, email="admin@example.org")


@pytest.fixture(autouse=True)
def no_settings_row():
    """A fresh server has no settings row. The other tests get theirs back."""
    execute("CREATE TABLE kept_settings AS SELECT * FROM server_settings")
    execute("DELETE FROM server_settings")
    yield
    execute("DELETE FROM server_settings")
    execute("INSERT INTO server_settings SELECT * FROM kept_settings")
    execute("DROP TABLE kept_settings")


async def save(session, **settings):
    return await update_server_settings(ServerSettingsUpdateRequest(**settings), session, ADMIN)


async def choose(session, user_id, language):
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one()
    await set_my_language(LanguageUpdate(language=language), user, session)


def language_of(user_id):
    return scalar("SELECT language FROM users WHERE id = :u", u=user_id)


async def test_a_fresh_server_is_english(session):
    assert await get_server_language(session) == "en"
    assert (await get_server_settings(session, ADMIN)).language == "en"


async def test_who_never_chose_follows_the_server(session):
    user = make_user()
    assert (await save(session, language="ja")).language == "ja"
    assert await get_server_language(session) == "ja"
    assert language_of(user) == "ja"


async def test_a_choice_stays_when_the_server_goes_to_it_and_back(session):
    anna, ben = make_user("anna@example.org"), make_user("ben@example.org")
    await choose(session, anna, "ja")
    await save(session, language="ja")
    await save(session, language="en")
    assert (language_of(anna), language_of(ben)) == ("ja", "en")


async def test_an_unknown_language_changes_nothing(session):
    user = make_user()
    with pytest.raises(HTTPException) as refused:
        await save(session, timezone="Asia/Tokyo", language="pjt")
    assert refused.value.status_code == 400
    assert language_of(user) == "en"
    assert scalar("SELECT count(*) FROM server_settings") == 0


async def test_saving_the_timezone_leaves_the_language(session):
    user = make_user()
    await save(session, language="nl")
    assert (await save(session, timezone="Asia/Tokyo")).language == "nl"
    assert language_of(user) == "nl"


async def test_the_first_save_of_a_server_answers_with_its_language(session):
    """The projects page saves the timezone first, before anyone picks a language."""
    assert (await save(session, timezone="Asia/Tokyo")).language == "en"


async def test_a_save_waits_for_the_one_before_it(session):
    """Two saves that update the users side by side can deadlock."""
    await save(session, language="nl")
    async with AsyncSession(session.bind) as first:
        await first.execute(select(ServerSettings).with_for_update())
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(save(session, language="nl"), timeout=1)
