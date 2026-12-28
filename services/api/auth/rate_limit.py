"""Throttle the login endpoint, and the reset mails.

A password only has to be guessed once, and the login form is the one door on
this system that faces the whole internet. Without a limit an attacker can try
passwords as fast as the network allows.

It is a dependency on the login route (auth/routes.py), so it runs before the
password is even looked at. That limit is per address. Wrong passwords are
also counted per account, and so are reset mails and wrong two-factor codes:
see the sections further down.

Why Redis and not an in-memory counter. The API runs one uvicorn process today,
so a dict would work, but it would silently stop working the day anyone adds
--workers, and each worker would grant the full allowance. Redis is already a
hard dependency of every service.

The window is fixed, not sliding. A determined attacker can therefore send
2 x LOGIN_MAX_ATTEMPTS across a window boundary. That is a known and accepted
property: the goal is to turn millions of guesses into a few dozen, not to be
exact at the edges.
"""
import hashlib

from fastapi import HTTPException, Request, status

from shared.logger import get_logger
# Under this name so the tests can swap it for a fake.
from utils.redis_client import redis_client as _client

logger = get_logger("api.auth.rate_limit")

LOGIN_MAX_ATTEMPTS = 20
LOGIN_WINDOW_SECONDS = 300  # 5 minutes

# Wrong passwords, per account. See "Wrong passwords per account" below.
LOGIN_ACCOUNT_MAX_FAILURES = 20
LOGIN_ACCOUNT_WINDOW_SECONDS = 900  # 15 minutes

# Password reset mails, per account.
RESET_MAIL_MAX = 3
RESET_MAIL_WINDOW_SECONDS = 3600  # 1 hour

# Wrong two-factor codes, per account. See the two functions at the bottom.
TWO_FACTOR_MAX_FAILURES = 5
TWO_FACTOR_WINDOW_SECONDS = 900  # 15 minutes

def client_ip(request: Request) -> str:
    """The address the request really came from.

    Nginx sets X-Real-IP to $remote_addr and overwrites whatever the client
    sent, so it cannot be spoofed from outside. Without it every request looks
    like it comes from the nginx container, and one attacker would lock out
    every user at once.
    """
    forwarded = request.headers.get("x-real-ip")
    if forwarded:
        return forwarded.strip()
    return request.client.host if request.client else "unknown"


async def _count(key: str, window_seconds: int) -> int:
    """Add one to a counter and return it. The window starts at the first hit."""
    count = await _client().incr(key)
    if count == 1:
        await _client().expire(key, window_seconds)
    return count


async def login_rate_limit(request: Request) -> None:
    """Reject a login once an address has used up its attempts.

    Fails open. If Redis cannot be reached the request is allowed through and
    a warning is logged: refusing every login because the cache is unreachable
    would turn a cache problem into a total outage, and the rest of the system
    is already broken in that situation anyway.
    """
    ip = client_ip(request)
    key = f"ratelimit:login:{ip}"

    try:
        attempts = await _count(key, LOGIN_WINDOW_SECONDS)
    except Exception:
        logger.warning("Login rate limit unavailable, allowing the request", ip=ip)
        return

    if attempts > LOGIN_MAX_ATTEMPTS:
        logger.warning("Login rate limit hit", ip=ip, attempts=attempts)
        raise await _too_many_logins(key, LOGIN_WINDOW_SECONDS)


async def _too_many_logins(key: str, window_seconds: int) -> HTTPException:
    """The 429 for a login that is over a limit, with the time left to wait."""
    try:
        retry_after = await _client().ttl(key)
    except Exception:
        retry_after = window_seconds
    retry_after = retry_after if retry_after and retry_after > 0 else window_seconds

    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many sign-in attempts. Please wait and try again.",
        headers={"Retry-After": str(retry_after)},
    )


# --- Wrong passwords per account ---
#
# The limit above is per address, so a visitor with many addresses gets the
# full allowance on each of them. This counter is per account, so spreading
# the guesses does not help. It matters most for an old password: the minimum
# length is only checked when a password is set.
#
# - Only wrong passwords are counted, so a user who types it right is never
#   slowed down.
# - The key is the email as typed in the form, whether the account exists or
#   not. The answer therefore does not show which accounts exist.
# - The block ends by itself after the window. Nothing is stored on the
#   account and nobody has to unlock it.
# - It fails open, like the limit per address.
#
# The price: whoever knows an email address can keep that account out for as
# long as they keep sending wrong passwords. That is accepted. It shows in the
# log as "Login failed" lines and it gets nobody in.

def _login_account_key(email: str) -> str:
    # Hashed, so the form cannot make a key of any length, and lowercase,
    # because the account is looked up without regard to case.
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    return f"ratelimit:login-account:{digest}"


async def login_attempt_allowed(email: str) -> None:
    """Refuse a login once an account has had too many wrong passwords."""
    key = _login_account_key(email)
    try:
        failures = int(await _client().get(key) or 0)
    except Exception:
        logger.warning("Login failure limit unavailable, allowing the request", email=email)
        return

    if failures >= LOGIN_ACCOUNT_MAX_FAILURES:
        logger.warning("Login failure limit hit", email=email, failures=failures)
        raise await _too_many_logins(key, LOGIN_ACCOUNT_WINDOW_SECONDS)


async def count_login_failure(email: str) -> None:
    """Note a wrong password. Not being able to count does not fail the login."""
    try:
        await _count(_login_account_key(email), LOGIN_ACCOUNT_WINDOW_SECONDS)
    except Exception:
        logger.warning("Login failure limit unavailable, the failure is not counted", email=email)


# --- Password reset mails ---
#
# Every request for a reset sends a mail. Without a limit per account anyone
# can fill a user's inbox, and the mails hurt the sending reputation of the
# mail domain. The web server limits requests per address, which does not
# help against many addresses.

async def reset_mail_allowed(user_id: int) -> bool:
    """Whether this account may get another reset mail in this window.

    Fails open: a user who forgot the password must not be kept out by a cache
    problem.
    """
    try:
        requests = await _count(f"ratelimit:reset-mail:{user_id}", RESET_MAIL_WINDOW_SECONDS)
    except Exception:
        logger.warning("Reset mail limit unavailable, allowing the mail", user_id=user_id)
        return True
    return requests <= RESET_MAIL_MAX


# --- Wrong two-factor codes ---
#
# A six-digit code has a million values and three of them are right at any
# moment. Whoever gets this far already has the password, so this counter is
# the only thing between them and the account. Two differences with the login
# throttle above follow from that:
#
# - It counts per account and not per address. Spreading the guesses over many
#   addresses must not help.
# - It fails closed. When Redis cannot be reached no code is accepted, where
#   the login throttle lets the request through.
#
# Only wrong codes are counted, so a user who types the code right is never
# slowed down. The account id comes from a checked token, never from the
# request body, or anyone could lock anyone else out.

def _two_factor_key(user_id: int) -> str:
    return f"ratelimit:two-factor:{user_id}"


async def two_factor_attempt_allowed(user_id: int) -> None:
    """Refuse a code check once an account has had too many wrong codes."""
    try:
        failures = int(await _client().get(_two_factor_key(user_id)) or 0)
    except Exception:
        logger.error("Two-factor attempt limit unavailable, refusing the code", user_id=user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TWO_FACTOR_UNAVAILABLE",
        )

    if failures >= TWO_FACTOR_MAX_FAILURES:
        logger.warning("Two-factor attempt limit hit", user_id=user_id, failures=failures)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="TWO_FACTOR_TOO_MANY_ATTEMPTS",
        )


async def count_two_factor_failure(user_id: int) -> None:
    """Note a wrong code. A failure to count is a failure to check, so it raises."""
    try:
        await _count(_two_factor_key(user_id), TWO_FACTOR_WINDOW_SECONDS)
    except Exception:
        logger.error("Two-factor attempt limit unavailable, refusing the code", user_id=user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TWO_FACTOR_UNAVAILABLE",
        )


async def clear_two_factor_failures(user_id: int) -> None:
    """Forget the wrong codes of an account, after an admin reset its two-factor.

    Without this the block outlives the reset, and the first code of the new
    setup is refused. Not being able to clear it is no reason to fail the
    reset: the block ends by itself after the window.
    """
    try:
        await _client().delete(_two_factor_key(user_id))
    except Exception:
        logger.warning("Could not clear the two-factor attempt counter", user_id=user_id)
