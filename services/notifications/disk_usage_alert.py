"""Disk usage alert. Hourly check, emails the admin on threshold crossing.

Reads host-root disk stats from the `/host` bind-mount, compares %used
against DISK_ALERT_THRESHOLDS (default "80,90,95"), and emits one email
per threshold crossing (tracked in Redis). A drop below the previous
level resets the tracker, so a subsequent re-crossing will email again.
"""
import os
import socket
from datetime import datetime, timezone
from typing import List, Tuple

import redis
from sqlalchemy import select

from shared.config import get_settings
from shared.database import get_sync_session
from shared.email_renderer import render_email
from shared.i18n import format_number, translations
from shared.logger import get_logger
from shared.models import User
from shared.queue import RedisQueue, QUEUE_NOTIFICATION_EMAIL

from db_operations import create_notification_log

logger = get_logger("notifications.disk_usage_alert")
settings = get_settings()

HOST_ROOT = "/host"
REDIS_KEY = "disk_alert:last_level"
DEFAULT_THRESHOLDS = "80,90,95"


def _parse_thresholds() -> List[int]:
    raw = os.environ.get("DISK_ALERT_THRESHOLDS", DEFAULT_THRESHOLDS)
    try:
        values = sorted({int(v.strip()) for v in raw.split(",") if v.strip()})
    except ValueError:
        logger.error("Invalid DISK_ALERT_THRESHOLDS, falling back to default", raw=raw)
        values = [int(v) for v in DEFAULT_THRESHOLDS.split(",")]
    return [v for v in values if 0 < v < 100]


def _disk_pct_used() -> tuple[float, int, int, int]:
    """Return (pct_used, total_bytes, used_bytes, free_bytes) for host root.

    When /host isn't mounted (e.g. running outside the normal compose stack),
    fall back to the container's own root so the job doesn't crash; callers
    see a reasonable number rather than a failed scheduled job.
    """
    path = HOST_ROOT if os.path.isdir(HOST_ROOT) else "/"
    stat = os.statvfs(path)
    total = stat.f_blocks * stat.f_frsize
    free = stat.f_bavail * stat.f_frsize
    used = total - free
    pct = (used / total * 100) if total else 0.0
    return pct, total, used, free


def _current_level(pct: float, thresholds: List[int]) -> int:
    """Highest threshold that pct has crossed, or 0 if below all."""
    crossed = [t for t in thresholds if pct >= t]
    return max(crossed) if crossed else 0


def _load_last_level(redis_client) -> int:
    raw = redis_client.get(REDIS_KEY)
    if not raw:
        return 0
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _alert_recipients() -> List[Tuple[int, str, str]]:
    """Resolve all active verified server admins for disk alerts.

    Returns a list of (user_id, email, language) tuples. Scalar select avoids
    DetachedInstanceError when callers use the values after the session closes.
    """
    with get_sync_session() as db:
        rows = db.execute(
            select(User.id, User.email, User.language).where(
                User.is_superuser == True,
                User.is_active == True,
                User.is_verified == True,
            )
        ).all()
    return [(r.id, r.email, r.language) for r in rows if r.email]


def _format_gb(n: int, language: str) -> str:
    return f"{format_number(round(n / (1024 ** 3), 1), language)} GB"


def _build_email(language: str, pct: float, total: int, used: int, free: int,
                 level: int, hostname: str) -> tuple[str, str, str]:
    _ = translations(language).gettext
    subject = _("%(server)s - Disk usage alert (%(level)s%% crossed)") % {
        "server": hostname, "level": level,
    }

    html_body, text_body = render_email(
        "disk_usage_alert.html",
        language=language,
        hostname=hostname,
        threshold=level,
        pct=round(pct, 1),
        total_gb=_format_gb(total, language),
        used_gb=_format_gb(used, language),
        free_gb=_format_gb(free, language),
    )
    return subject, text_body, html_body


def check_disk_usage_and_alert() -> None:
    thresholds = _parse_thresholds()
    if not thresholds:
        logger.info("No disk alert thresholds configured, skipping")
        return

    pct, total, used, free = _disk_pct_used()
    logger.info(
        "Disk usage check",
        pct_used=round(pct, 1),
        total_gb=round(total / (1024 ** 3), 1),
        used_gb=round(used / (1024 ** 3), 1),
        free_gb=round(free / (1024 ** 3), 1),
        thresholds=thresholds,
    )

    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    last_level = _load_last_level(redis_client)
    current = _current_level(pct, thresholds)

    if current == last_level:
        return

    if current < last_level:
        # Usage dropped below the previously-emailed threshold; reset so a
        # future re-crossing triggers a fresh email.
        redis_client.set(REDIS_KEY, current)
        logger.info("Disk usage dropped, resetting alert level",
                    old_level=last_level, new_level=current)
        return

    # current > last_level → fire alert for `current`
    recipients = _alert_recipients()
    if not recipients:
        logger.warning(
            "Disk crossed threshold but no active verified server admins to notify",
            threshold_level=current, pct=round(pct, 1),
        )
        redis_client.set(REDIS_KEY, current)
        return

    hostname = settings.domain_name or socket.gethostname()
    trigger_data = {
        "threshold_pct": current,
        "current_pct": round(pct, 2),
        "total_gb": round(total / (1024 ** 3), 2),
        "used_gb": round(used / (1024 ** 3), 2),
        "free_gb": round(free / (1024 ** 3), 2),
        "hostname": hostname,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    email_queue = RedisQueue(QUEUE_NOTIFICATION_EMAIL)
    queued = 0
    for user_id, user_email, language in recipients:
        try:
            subject, text_body, html_body = _build_email(
                language, pct, total, used, free, current, hostname,
            )
            log_id = create_notification_log(
                user_id=user_id,
                notification_type="disk_usage_alert",
                channel="email",
                trigger_data=trigger_data,
                message_content=text_body[:1000],
            )
            email_queue.publish({
                "notification_log_id": log_id,
                "to_email": user_email,
                "subject": subject,
                "body_text": text_body,
                "body_html": html_body,
            })
            queued += 1
        except Exception:
            logger.exception("Failed to queue disk alert",
                             user_id=user_id, user_email=user_email)

    redis_client.set(REDIS_KEY, current)
    logger.info("Disk usage alert queued",
                threshold_level=current, pct=round(pct, 1),
                admins_notified=queued)
