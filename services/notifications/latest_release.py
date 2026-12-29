"""
What is the latest release of AddaxAI Connect?

Once a day this worker downloads the VERSION file of the latest release
from GitHub and keeps its tag in Redis. The API reads it there for the
"update available" line of the To do list (services/api/utils/latest_release.py).

The same download is how live servers are counted: GitHub counts the
downloads of a release file, and every running server makes one a day. So
it runs once a day and never at start-up, or a restart would count twice.
See "Usage numbers" in DEVELOPERS.md.
"""
import httpx
import redis

from shared.config import get_settings
from shared.logger import get_logger
from shared.version import LATEST_RELEASE_KEY, parse_release

logger = get_logger("notifications.latest_release")
settings = get_settings()

# /releases/latest skips drafts and pre-releases, which is what a production
# server should be told about. Every release has VERSION attached, see the
# release-partner skill.
LATEST_VERSION_URL = (
    "https://github.com/PetervanLunteren/AddaxAI-Connect/releases/latest/download/VERSION"
)
TIMEOUT_SECONDS = 10


def fetch_latest_tag() -> str:
    """The content of the VERSION file of the latest release."""
    response = httpx.get(LATEST_VERSION_URL, follow_redirects=True, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text.strip()


def store_latest_release() -> None:
    """Scheduled job. Keep the tag of the latest release in Redis.

    A download that fails, or that is no release version, logs a warning and
    leaves the stored tag as it is: an older answer is still a true "there is
    a newer release", and the API compares it with its own version anyway.
    """
    try:
        tag = fetch_latest_tag()
    except httpx.HTTPError as e:
        logger.warning("Could not download the latest release version", error=str(e))
        return
    if parse_release(tag) is None:
        logger.warning("The latest release version is not a version", content=tag[:50])
        return
    redis.from_url(settings.redis_url, decode_responses=True).set(LATEST_RELEASE_KEY, tag)
    logger.info("Stored the latest release", tag=tag)
