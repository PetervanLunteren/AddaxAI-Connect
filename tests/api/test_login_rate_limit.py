"""Tests for the login throttle, per address and per account, and for the
limit on reset mails.

The two things worth pinning down are the ones that would be silently wrong:
what a limit counts against, and that a Redis problem does not lock everybody
out of the system.

The login route with these limits in it is tested in test_two_factor.py
(TestLoginRoute), and the wrong two-factor codes there too.
"""
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")))

import pytest
from fastapi import HTTPException

from auth import rate_limit
from auth.rate_limit import (
    LOGIN_ACCOUNT_MAX_FAILURES,
    LOGIN_ACCOUNT_WINDOW_SECONDS,
    LOGIN_MAX_ATTEMPTS,
    RESET_MAIL_MAX,
    RESET_MAIL_WINDOW_SECONDS,
    client_ip,
    count_login_failure,
    login_attempt_allowed,
    login_rate_limit,
    reset_mail_allowed,
)


class FakeRequest:
    def __init__(self, path="/auth/login", headers=None, client_host="10.0.0.1"):
        self.url = type("U", (), {"path": path})()
        self.headers = headers or {}
        self.client = type("C", (), {"host": client_host})() if client_host else None


class FakeRedis:
    """Counts like Redis does, and can be told to break."""

    def __init__(self, broken=False):
        self.counts = {}
        self.expires = {}
        self.broken = broken

    async def get(self, key):
        if self.broken:
            raise ConnectionError("redis is down")
        return self.counts.get(key)

    async def incr(self, key):
        if self.broken:
            raise ConnectionError("redis is down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key, seconds):
        if self.broken:
            raise ConnectionError("redis is down")
        self.expires[key] = seconds

    async def ttl(self, key):
        if self.broken:
            raise ConnectionError("redis is down")
        return self.expires.get(key, -1)


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(rate_limit, "_client", lambda: fake)
    return fake


class TestClientIp:
    def test_prefers_the_header_nginx_sets(self):
        # Without this every request looks like it comes from the nginx
        # container and one attacker would lock out every user at once.
        req = FakeRequest(headers={"x-real-ip": "203.0.113.9"}, client_host="172.18.0.5")
        assert client_ip(req) == "203.0.113.9"

    def test_falls_back_to_the_socket_address(self):
        assert client_ip(FakeRequest(client_host="203.0.113.9")) == "203.0.113.9"

    def test_survives_a_request_with_no_client(self):
        assert client_ip(FakeRequest(client_host=None)) == "unknown"


class TestLoginRateLimit:
    @pytest.mark.asyncio
    async def test_allows_up_to_the_limit(self, fake_redis):
        req = FakeRequest(headers={"x-real-ip": "203.0.113.9"})
        for _ in range(LOGIN_MAX_ATTEMPTS):
            await login_rate_limit(req)

    @pytest.mark.asyncio
    async def test_rejects_once_over_the_limit(self, fake_redis):
        req = FakeRequest(headers={"x-real-ip": "203.0.113.9"})
        for _ in range(LOGIN_MAX_ATTEMPTS):
            await login_rate_limit(req)
        with pytest.raises(HTTPException) as excinfo:
            await login_rate_limit(req)
        assert excinfo.value.status_code == 429
        assert "Retry-After" in excinfo.value.headers

    @pytest.mark.asyncio
    async def test_one_address_does_not_spend_another_address_allowance(self, fake_redis):
        attacker = FakeRequest(headers={"x-real-ip": "203.0.113.9"})
        innocent = FakeRequest(headers={"x-real-ip": "198.51.100.4"})
        for _ in range(LOGIN_MAX_ATTEMPTS + 1):
            try:
                await login_rate_limit(attacker)
            except HTTPException:
                pass
        await login_rate_limit(innocent)  # must not raise

    @pytest.mark.asyncio
    async def test_fails_open_when_redis_is_down(self, monkeypatch):
        # A cache problem must not become a total sign-in outage.
        monkeypatch.setattr(rate_limit, "_client", lambda: FakeRedis(broken=True))
        req = FakeRequest(headers={"x-real-ip": "203.0.113.9"})
        for _ in range(LOGIN_MAX_ATTEMPTS * 2):
            await login_rate_limit(req)  # must not raise

    @pytest.mark.asyncio
    async def test_window_is_set_once_not_refreshed_every_attempt(self, fake_redis):
        # Refreshing the expiry on every attempt would let a steady trickle of
        # guesses keep the window open forever without ever resetting.
        req = FakeRequest(headers={"x-real-ip": "203.0.113.9"})
        await login_rate_limit(req)
        await login_rate_limit(req)
        assert len(fake_redis.expires) == 1


class TestWrongPasswordsPerAccount:
    @pytest.mark.asyncio
    async def test_blocks_after_the_limit(self, fake_redis):
        for _ in range(LOGIN_ACCOUNT_MAX_FAILURES):
            await login_attempt_allowed("ranger@example.org")
            await count_login_failure("ranger@example.org")
        with pytest.raises(HTTPException) as excinfo:
            await login_attempt_allowed("ranger@example.org")
        assert excinfo.value.status_code == 429
        assert excinfo.value.headers["Retry-After"] == str(LOGIN_ACCOUNT_WINDOW_SECONDS)

    @pytest.mark.asyncio
    async def test_asking_alone_counts_nothing(self, fake_redis):
        # Only a wrong password counts, so a right one is never slowed down.
        for _ in range(LOGIN_ACCOUNT_MAX_FAILURES * 2):
            await login_attempt_allowed("ranger@example.org")
        assert fake_redis.counts == {}

    @pytest.mark.asyncio
    async def test_counts_per_account(self, fake_redis):
        for _ in range(LOGIN_ACCOUNT_MAX_FAILURES):
            await count_login_failure("ranger@example.org")
        await login_attempt_allowed("other@example.org")  # must not raise

    @pytest.mark.asyncio
    async def test_capitals_and_spaces_are_the_same_account(self, fake_redis):
        # The account is looked up without regard to case, so the counter
        # must be too, or every spelling would get its own allowance.
        for _ in range(LOGIN_ACCOUNT_MAX_FAILURES):
            await count_login_failure("Ranger@Example.org ")
        with pytest.raises(HTTPException):
            await login_attempt_allowed("ranger@example.org")

    @pytest.mark.asyncio
    async def test_the_email_is_not_in_the_key(self, fake_redis):
        # The form decides the email, so the key must not grow with it.
        await count_login_failure("x" * 10_000 + "@example.org")
        [key] = fake_redis.counts
        assert len(key) < 100

    @pytest.mark.asyncio
    async def test_window_starts_at_the_first_wrong_password(self, fake_redis):
        await count_login_failure("ranger@example.org")
        await count_login_failure("ranger@example.org")
        assert list(fake_redis.expires.values()) == [LOGIN_ACCOUNT_WINDOW_SECONDS]

    @pytest.mark.asyncio
    async def test_fails_open_when_redis_is_down(self, monkeypatch):
        monkeypatch.setattr(rate_limit, "_client", lambda: FakeRedis(broken=True))
        await login_attempt_allowed("ranger@example.org")  # must not raise
        await count_login_failure("ranger@example.org")  # must not raise


class TestResetMails:
    @pytest.mark.asyncio
    async def test_allows_up_to_the_limit_and_then_no_more(self, fake_redis):
        for _ in range(RESET_MAIL_MAX):
            assert await reset_mail_allowed(7)
        assert not await reset_mail_allowed(7)

    @pytest.mark.asyncio
    async def test_counts_per_account(self, fake_redis):
        for _ in range(RESET_MAIL_MAX + 1):
            await reset_mail_allowed(7)
        assert await reset_mail_allowed(8)

    @pytest.mark.asyncio
    async def test_asking_on_does_not_make_the_wait_longer(self, fake_redis):
        # The window is set once. A flood must not keep the real user from a
        # reset mail for longer than the window.
        for _ in range(RESET_MAIL_MAX * 5):
            await reset_mail_allowed(7)
        assert list(fake_redis.expires.values()) == [RESET_MAIL_WINDOW_SECONDS]

    @pytest.mark.asyncio
    async def test_fails_open_when_redis_is_down(self, monkeypatch):
        monkeypatch.setattr(rate_limit, "_client", lambda: FakeRedis(broken=True))
        assert await reset_mail_allowed(7)


class TestResetMailIsNotSent:
    @pytest.mark.asyncio
    async def test_over_the_limit_no_mail_leaves(self, monkeypatch):
        from types import SimpleNamespace

        from auth import user_manager

        sent = []

        async def send(email, token, language, viewer):
            sent.append(email)
            return True

        async def refused(user_id):
            return False

        monkeypatch.setattr(user_manager, "get_email_sender", lambda: SimpleNamespace(send_password_reset_email=send))
        monkeypatch.setattr(user_manager, "reset_mail_allowed", refused)
        user = SimpleNamespace(id=7, email="ranger@example.org", language="nl")
        await user_manager.UserManager(None).on_after_forgot_password(user, "token")
        assert sent == []
