"""
The server's language. An account that never chose a language has this one,
and so do the invitations to people who have no account yet.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.i18n import ENGLISH, LANGUAGES
from shared.models import ServerSettings


async def get_server_language(db: AsyncSession) -> str:
    """The server's language, English while there is no settings row yet."""
    result = await db.execute(select(ServerSettings.language).limit(1))
    return result.scalar_one_or_none() or ENGLISH


def check_language_or_400(language: str) -> None:
    """Refuse a language the app does not offer."""
    if language not in LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown language '{language}'",
        )
