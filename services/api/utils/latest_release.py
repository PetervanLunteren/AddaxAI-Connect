"""
Is there a newer release than the one this server runs?

The API asks GitHub for the latest release and keeps the answer in Redis
for a day, so the To do list (utils/todo.py) can ask on every poll. Only a
server admin sees the line, and updating stays their job (the update guide).

The check may never break the list it feeds: when GitHub or Redis does not
answer it logs a warning and says nothing, and the "service not running"
line of the same list still gets through.
"""
import re
from typing import Optional, Tuple

import httpx
from redis import RedisError

from shared.logger import get_logger
from shared.version import __version__
from utils.redis_client import redis_client

logger = get_logger("api.latest_release")

# /releases/latest skips drafts and pre-releases, which is what a production
# server should be told about.
RELEASES_API = "https://api.github.com/repos/PetervanLunteren/AddaxAI-Connect/releases/latest"
CACHE_KEY = "latest-release-tag"
CACHE_SECONDS = 24 * 3600
# A failed check is remembered too, as an empty value, so a server without a
# way out does not wait for the timeout on every poll.
RETRY_SECONDS = 3600
TIMEOUT_SECONDS = 5


def _parse(version: str) -> Optional[Tuple[int, int, int]]:
    """(0, 26, 1) of "v0.26.1", or None for anything that is not a release
    version, like the "v0.0.0-dev" of a build without a VERSION file."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(int(part) for part in match.groups()) if match else None


async def _fetch_tag() -> str:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        response = await client.get(RELEASES_API)
        response.raise_for_status()
        return response.json()["tag_name"]


async def _latest_tag() -> Optional[str]:
    """The tag of the latest release, from the cache when it is there."""
    try:
        redis = redis_client()
        tag = await redis.get(CACHE_KEY)
        if tag is None:
            try:
                tag = await _fetch_tag()
            except (httpx.HTTPError, KeyError, ValueError) as e:
                logger.warning("Could not ask GitHub for the latest release", error=str(e))
                tag = ""
            await redis.set(CACHE_KEY, tag, ex=CACHE_SECONDS if tag else RETRY_SECONDS)
    except RedisError as e:
        logger.warning("Could not read the latest release from Redis", error=str(e))
        return None
    return tag or None


async def newer_release(current: str = __version__) -> Optional[str]:
    """The tag of the latest release when it is newer than `current`, else
    None. Says nothing unless both are release versions and the latest is
    really higher, so a dev server ahead of the last tag is never nagged."""
    tag = await _latest_tag()
    latest, installed = _parse(tag or ""), _parse(current)
    return tag if latest and installed and latest > installed else None
