"""
The check for a newer release (utils/latest_release.py).

It feeds a line of the Needs attention list, so it must be certain before
it speaks and silent when it cannot know: a server that is ahead of the
last release, a build that cannot name its version, or GitHub or Redis not
answering.
"""
from __future__ import annotations

import os
import sys

import httpx
import pytest
from redis import RedisError

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils import latest_release  # noqa: E402

pytestmark = pytest.mark.asyncio


class _FakeRedis:
    def __init__(self):
        self.values: dict = {}
        self.expiry: dict = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex=None):
        self.values[key] = value
        self.expiry[key] = ex


@pytest.fixture
def redis(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(latest_release, "redis_client", lambda: fake)
    return fake


def github_says(monkeypatch, answer):
    """GitHub answers with a tag, or fails with an exception. Returns the
    list of calls made."""
    calls = []

    async def fetch():
        calls.append(1)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(latest_release, "_fetch_tag", fetch)
    return calls


@pytest.mark.parametrize("current, latest, expected", [
    ("v0.26.1", "v0.27.0", "v0.27.0"),   # behind
    ("v0.9.0", "v0.10.0", "v0.10.0"),    # numbers, not text: 10 is above 9
    ("v0.26.1", "v0.26.1", None),        # up to date
    ("v0.27.0", "v0.26.1", None),        # ahead, a dev server on main
    ("v0.0.0-dev", "v0.27.0", None),     # a build that cannot name itself
    ("v0.26.1", "nightly", None),        # a tag that is not a version
])
async def test_only_a_higher_release_version_counts(redis, monkeypatch, current, latest, expected):
    github_says(monkeypatch, latest)
    assert await latest_release.newer_release(current) == expected


async def test_github_is_asked_once_a_day(redis, monkeypatch):
    calls = github_says(monkeypatch, "v9.0.0")
    assert await latest_release.newer_release("v0.26.1") == "v9.0.0"
    assert await latest_release.newer_release("v0.26.1") == "v9.0.0"
    assert len(calls) == 1
    assert redis.expiry[latest_release.CACHE_KEY] == latest_release.CACHE_SECONDS


async def test_a_failed_check_says_nothing_and_waits_an_hour(redis, monkeypatch):
    calls = github_says(monkeypatch, httpx.ConnectError("no way out"))
    assert await latest_release.newer_release("v0.26.1") is None
    assert await latest_release.newer_release("v0.26.1") is None
    assert len(calls) == 1
    assert redis.expiry[latest_release.CACHE_KEY] == latest_release.RETRY_SECONDS


async def test_redis_down_says_nothing(monkeypatch):
    def down():
        raise RedisError("down")
    monkeypatch.setattr(latest_release, "redis_client", down)
    assert await latest_release.newer_release("v0.26.1") is None
