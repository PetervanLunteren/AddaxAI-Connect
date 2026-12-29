"""
The check for a newer release (utils/latest_release.py).

It feeds a line of the Needs attention list, so it must be certain before
it speaks and silent when it cannot know: a server that is ahead of the
last release, a build that cannot name its version, no stored tag yet, or
Redis not answering. The tag itself is stored by the notifications worker
(tests/notifications/test_latest_release.py).
"""
from __future__ import annotations

import os
import sys

import pytest
from redis import RedisError

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils import latest_release  # noqa: E402

pytestmark = pytest.mark.asyncio


class _FakeRedis:
    def __init__(self, tag):
        self.tag = tag

    async def get(self, key):
        assert key == latest_release.LATEST_RELEASE_KEY
        return self.tag


def worker_stored(monkeypatch, tag):
    """The tag the notifications worker left in Redis, None for no tag yet."""
    monkeypatch.setattr(latest_release, "redis_client", lambda: _FakeRedis(tag))


@pytest.mark.parametrize("current, latest, expected", [
    ("v0.26.1", "v0.27.0", "v0.27.0"),   # behind
    ("v0.9.0", "v0.10.0", "v0.10.0"),    # numbers, not text: 10 is above 9
    ("v0.26.1", "v0.26.1", None),        # up to date
    ("v0.27.0", "v0.26.1", None),        # ahead, a dev server on main
    ("v0.0.0-dev", "v0.27.0", None),     # a build that cannot name itself
    ("v0.26.1", "nightly", None),        # a tag that is not a version
    ("v0.26.1", None, None),             # the worker has not asked yet
    ("v0.26.1", "", None),               # the empty value of an older version
])
async def test_only_a_higher_release_version_counts(monkeypatch, current, latest, expected):
    worker_stored(monkeypatch, latest)
    assert await latest_release.newer_release(current) == expected


async def test_redis_down_says_nothing(monkeypatch):
    def down():
        raise RedisError("down")
    monkeypatch.setattr(latest_release, "redis_client", down)
    assert await latest_release.newer_release("v0.26.1") is None
