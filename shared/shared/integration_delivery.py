"""
Database side of the project channel delivery workers (EarthRanger,
Sensing Clues, WildlifeNL).

Every worker does the same three things around its own vendor call: read
the project's integration config, record the outcome on the notification
log row of that one message, and record the state of the connection as a
whole on the integration row, which is what the integration page shows.
One copy here, so the workers cannot drift apart.

Each worker binds its kind once (functools.partial), so its own code and
tests keep the short names load_config(project_id), record_success(...),
record_failure(...).
"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select

from .database import get_sync_session
from .logger import get_logger
from .models import NotificationLog, ProjectIntegration

logger = get_logger("integration-delivery")


def _integration(session, kind: str, project_id: int) -> Optional[ProjectIntegration]:
    return session.execute(
        select(ProjectIntegration).where(
            ProjectIntegration.project_id == project_id,
            ProjectIntegration.kind == kind,
        )
    ).scalar_one_or_none()


def load_config(kind: str, project_id: int) -> Optional[Dict[str, Any]]:
    """The saved config of the project's integration of this kind, or None
    when it is missing, disabled or empty. Read per message, so a changed
    credential takes effect on the next one without a restart."""
    with get_sync_session() as session:
        integration = _integration(session, kind, project_id)
        if not integration or not integration.is_enabled:
            return None
        return integration.config or None


def record_success(kind: str, project_id: int) -> None:
    with get_sync_session() as session:
        integration = _integration(session, kind, project_id)
        if not integration:
            return
        integration.last_sent_at = datetime.now(timezone.utc)
        integration.events_sent = (integration.events_sent or 0) + 1
        integration.last_error = None
        integration.health_status = "healthy"
        integration.last_health_check = integration.last_sent_at
        session.commit()


def record_failure(kind: str, project_id: int, error: str) -> None:
    with get_sync_session() as session:
        integration = _integration(session, kind, project_id)
        if not integration:
            return
        integration.last_error = error[:1000]
        integration.health_status = "error"
        integration.last_health_check = datetime.now(timezone.utc)
        session.commit()


def update_notification_status(
    log_id: int,
    status: str,
    error_message: Optional[str] = None,
) -> None:
    """Same contract as the email and Telegram workers: 'sent' stamps
    sent_at, 'failed' and 'blocked' keep their reason."""
    with get_sync_session() as session:
        log = session.get(NotificationLog, log_id)
        if not log:
            logger.error("Notification log not found", log_id=log_id)
            return
        log.status = status
        if status == 'sent':
            log.sent_at = datetime.now(timezone.utc)
        elif error_message is not None:
            log.error_message = error_message
        session.commit()
        logger.info(
            "Updated notification status",
            log_id=log_id,
            status=status,
            has_error=error_message is not None,
        )
