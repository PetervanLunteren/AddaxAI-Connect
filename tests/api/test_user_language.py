"""
A user chooses their language (PUT /users/me/language).

The route is called as a function with a stub session, so no database is
needed.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")))

from fastapi import HTTPException  # noqa: E402

from routers.users import LanguageUpdate, set_my_language  # noqa: E402
from shared.i18n import LANGUAGES  # noqa: E402


class _Db:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


def _set(user, language):
    db = _Db()
    result = asyncio.run(set_my_language(LanguageUpdate(language=language), user, db))
    return result, db


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_offered_language_is_saved(language):
    user = SimpleNamespace(language="en", language_chosen=False)
    result, db = _set(user, language)
    assert result is user
    assert user.language == language
    assert user.language_chosen is True
    assert db.commits == 1


@pytest.mark.parametrize("language", ["pjt", "NL", "nl-NL", ""])
def test_a_language_that_is_not_offered_is_refused(language):
    user = SimpleNamespace(language="en", language_chosen=False)
    with pytest.raises(HTTPException) as refused:
        _set(user, language)
    assert refused.value.status_code == 400
    assert user.language == "en"
    assert user.language_chosen is False
