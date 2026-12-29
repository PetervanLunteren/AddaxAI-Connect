"""
The daily download of the latest release version (latest_release.py).

The stored tag feeds the "update available" line, so only a real release
version may land in Redis, and a bad day must leave yesterday's answer alone.
"""
import httpx
import pytest

import latest_release
from shared.version import LATEST_RELEASE_KEY


class _FakeRedis:
    def __init__(self):
        self.values = {LATEST_RELEASE_KEY: "v0.26.1"}   # yesterday's answer

    def set(self, key, value):
        self.values[key] = value


@pytest.fixture
def stored(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(latest_release.redis, "from_url", lambda *args, **kwargs: fake)
    return fake.values


def github_says(monkeypatch, answer):
    def fetch():
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(latest_release, "fetch_latest_tag", fetch)


def test_the_tag_is_stored(stored, monkeypatch):
    github_says(monkeypatch, "v0.27.0")
    latest_release.store_latest_release()
    assert stored[LATEST_RELEASE_KEY] == "v0.27.0"


@pytest.mark.parametrize("answer", [
    httpx.ConnectError("no way out"),
    "<html>Not Found</html>",   # a page instead of the file
    "",
])
def test_a_bad_answer_keeps_the_stored_tag(stored, monkeypatch, answer):
    github_says(monkeypatch, answer)
    latest_release.store_latest_release()
    assert stored[LATEST_RELEASE_KEY] == "v0.26.1"


def test_the_file_is_read_without_its_line_end(monkeypatch):
    def get(url, **kwargs):
        assert url == latest_release.LATEST_VERSION_URL
        assert kwargs["follow_redirects"] is True
        return httpx.Response(200, text="v0.27.0\n", request=httpx.Request("GET", url))
    monkeypatch.setattr(latest_release.httpx, "get", get)
    assert latest_release.fetch_latest_tag() == "v0.27.0"


def test_a_missing_file_is_an_error(monkeypatch):
    def get(url, **kwargs):
        return httpx.Response(404, request=httpx.Request("GET", url))
    monkeypatch.setattr(latest_release.httpx, "get", get)
    with pytest.raises(httpx.HTTPStatusError):
        latest_release.fetch_latest_tag()
