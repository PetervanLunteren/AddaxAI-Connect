"""
Is there a newer release than the one this server runs?

The notifications worker asks GitHub once a day and keeps the tag of the
latest release in Redis (services/notifications/latest_release.py). This
reads it there, so the To do list (utils/todo.py) can ask on every poll.
Only a server admin sees the line, and updating stays their job (the update
guide).

The check may never break the list it feeds: when Redis does not answer it
logs a warning and says nothing, and the "service not running" line of the
same list still gets through.
"""
from typing import Optional

from redis import RedisError

from shared.logger import get_logger
from shared.version import LATEST_RELEASE_KEY, __version__, parse_release
from utils.redis_client import redis_client

logger = get_logger("api.latest_release")


async def _latest_tag() -> Optional[str]:
    """The tag the worker stored, or None when there is none yet."""
    try:
        return await redis_client().get(LATEST_RELEASE_KEY)
    except RedisError as e:
        logger.warning("Could not read the latest release from Redis", error=str(e))
        return None


async def newer_release(current: str = __version__) -> Optional[str]:
    """The tag of the latest release when it is newer than `current`, else
    None. Says nothing unless both are release versions and the latest is
    really higher, so a dev server ahead of the last tag is never nagged."""
    tag = await _latest_tag()
    latest, installed = parse_release(tag or ""), parse_release(current)
    return tag if latest and installed and latest > installed else None
