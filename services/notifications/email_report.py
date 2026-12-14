"""
Email report generation for daily/weekly/monthly project summaries.

Each user with email reports enabled receives one email per project
containing comprehensive statistics for the report period.
"""
from typing import Tuple, Optional, List, Dict, Any
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, and_

from shared.label_names import display_name, label_names
from shared.logger import get_logger
from shared.database import get_sync_session
from shared.models import (
    ProjectMembership,
    ProjectNotificationPreference,
    User,
    Project
)
from shared.queue import RedisQueue, QUEUE_NOTIFICATION_EMAIL
from shared.config import get_settings
from shared.email_renderer import render_email
from shared.i18n import ENGLISH, N_, translations

from db_operations import (
    create_notification_log,
    get_server_timezone,
    project_wide_email_skip_reason,
)
from report_stats import (
    get_overview_stats,
    get_species_distribution,
    get_camera_health_summary,
    get_activity_summary,
    get_images_timeline
)
from text_format import report_period

logger = get_logger("notifications.email_report")
settings = get_settings()

REPORT_TITLES = {
    "daily": N_("Daily report"),
    "weekly": N_("Weekly report"),
    "monthly": N_("Monthly report"),
}


def _local_today() -> date:
    """
    Return today's date in the configured server timezone.

    Used by the report-period entry points so that "yesterday" / "last week"
    / "last month" line up with the user's local calendar instead of UTC.
    """
    with get_sync_session() as db:
        tz = get_server_timezone(db)
    return datetime.now(tz).date()


def send_daily_reports() -> None:
    """
    Scheduled job: Send daily email reports at 06:00 UTC.

    Queries users with email_report.enabled=True and frequency='daily',
    generates reports for yesterday's data, and queues for delivery.
    """
    logger.info("Starting daily email reports")

    # Report covers yesterday in the server's local timezone
    today = _local_today()
    report_date = today - timedelta(days=1)

    _send_reports_for_frequency(
        frequency='daily',
        start_date=report_date,
        end_date=report_date,
    )


def send_weekly_reports() -> None:
    """
    Scheduled job: Send weekly email reports at 06:00 UTC Monday.

    Queries users with email_report.enabled=True and frequency='weekly',
    generates reports for the previous week's data, and queues for delivery.
    """
    logger.info("Starting weekly email reports")

    # Report covers last 7 days (Mon-Sun) in the server's local timezone
    today = _local_today()
    end_date = today - timedelta(days=1)  # Yesterday (Sunday)
    start_date = end_date - timedelta(days=6)  # Previous Monday

    _send_reports_for_frequency(
        frequency='weekly',
        start_date=start_date,
        end_date=end_date,
    )


def send_monthly_reports() -> None:
    """
    Scheduled job: Send monthly email reports at 06:00 UTC on 1st.

    Queries users with email_report.enabled=True and frequency='monthly',
    generates reports for the previous month's data, and queues for delivery.
    """
    logger.info("Starting monthly email reports")

    # Report covers previous month in the server's local timezone
    today = _local_today()
    # First day of current month
    first_of_month = today.replace(day=1)
    # Last day of previous month
    end_date = first_of_month - timedelta(days=1)
    # First day of previous month
    start_date = end_date.replace(day=1)

    _send_reports_for_frequency(
        frequency='monthly',
        start_date=start_date,
        end_date=end_date,
    )


def _send_reports_for_frequency(
    frequency: str,
    start_date: date,
    end_date: date,
) -> None:
    """
    Send reports for all users with the given frequency setting.

    Args:
        frequency: 'daily', 'weekly', or 'monthly'
        start_date: Start of report period
        end_date: End of report period
    """
    with get_sync_session() as db:
        # Query users with email reports enabled for this frequency
        query = (
            select(
                ProjectNotificationPreference, User, Project,
                ProjectMembership.role, ProjectMembership.site_ids,
            )
            .join(User, ProjectNotificationPreference.user_id == User.id)
            .join(Project, ProjectNotificationPreference.project_id == Project.id)
            .outerjoin(
                ProjectMembership,
                (ProjectMembership.user_id == User.id)
                & (ProjectMembership.project_id == ProjectNotificationPreference.project_id),
            )
            .where(
                User.is_active == True,
                User.is_verified == True
            )
        )

        preferences = list(db.execute(query).all())

        if not preferences:
            logger.info("No users with notification preferences found")
            return

        # Filter to users with email reports enabled at this frequency.
        # The report aggregates over the whole project, so it is skipped
        # for users without a current membership (stale preference rows)
        # and for site-restricted viewers.
        eligible_prefs = []
        for pref, user, project, membership_role, membership_site_ids in preferences:
            skip = project_wide_email_skip_reason(
                user.is_superuser, membership_role, membership_site_ids,
            )
            if skip:
                logger.info(
                    "Skipping email report recipient",
                    user_id=user.id,
                    project_id=project.id,
                    reason=skip,
                )
                continue
            email_config = _get_email_report_config(pref)
            if email_config and email_config.get('frequency') == frequency:
                eligible_prefs.append((pref, user, project, email_config))

        if not eligible_prefs:
            logger.info(
                "No users with email reports enabled for frequency",
                frequency=frequency
            )
            return

        logger.info(
            "Processing email reports",
            frequency=frequency,
            user_project_count=len(eligible_prefs),
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        # Initialize email queue
        email_queue = RedisQueue(QUEUE_NOTIFICATION_EMAIL)
        messages_queued = 0

        for pref, user, project, email_config in eligible_prefs:
            try:
                to_email = user.email

                if not to_email:
                    logger.warning(
                        "No email address for user",
                        user_id=user.id,
                        project_id=project.id
                    )
                    continue

                # Generate report content
                html_content, text_content = generate_report_content(
                    db=db,
                    project_id=project.id,
                    project_name=project.name,
                    names=label_names(project.classification_model, project.label_language),
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    language=user.language,
                    email_config=email_config
                )

                # Build subject line
                title = translations(user.language).gettext(REPORT_TITLES[frequency])
                period = report_period(user.language, frequency, start_date, end_date)
                subject = f"{project.name} - {title} ({period})"

                # Trigger data for audit log
                trigger_data = {
                    'project_id': project.id,
                    'project_name': project.name,
                    'frequency': frequency,
                    'start_date': start_date.isoformat(),
                    'end_date': end_date.isoformat(),
                    # stored, so not translated
                    'period_label': report_period(ENGLISH, frequency, start_date, end_date),
                    'generated_at': datetime.now(timezone.utc).isoformat()
                }

                # Create notification log
                log_id = create_notification_log(
                    user_id=user.id,
                    notification_type='email_report',
                    channel='email',
                    trigger_data=trigger_data,
                    message_content=text_content[:1000]  # Truncate for log
                )

                # Queue for delivery
                email_queue.publish({
                    'notification_log_id': log_id,
                    'to_email': to_email,
                    'subject': subject,
                    'body_text': text_content,
                    'body_html': html_content
                })

                messages_queued += 1

                logger.info(
                    "Queued email report",
                    user_id=user.id,
                    user_email=to_email,
                    project_id=project.id,
                    project_name=project.name,
                    frequency=frequency,
                    log_id=log_id
                )

            except Exception as e:
                logger.error(
                    "Failed to generate report for user",
                    user_id=user.id,
                    project_id=project.id,
                    error=str(e),
                    exc_info=True
                )
                continue

        logger.info(
            "Email reports completed",
            frequency=frequency,
            total_checked=len(eligible_prefs),
            messages_queued=messages_queued
        )


def _get_email_report_config(pref: ProjectNotificationPreference) -> Optional[Dict[str, Any]]:
    """
    Extract email report configuration from notification_channels JSON.

    Args:
        pref: User's notification preference

    Returns:
        Email report config dict or None if not enabled
    """
    channels_config = pref.notification_channels

    if not channels_config or not isinstance(channels_config, dict):
        return None

    email_config = channels_config.get('email_report', {})

    if not isinstance(email_config, dict):
        return None

    if not email_config.get('enabled', False):
        return None

    # Ensure frequency is set
    if 'frequency' not in email_config:
        return None

    return email_config


def generate_report_content(
    db,
    project_id: int,
    project_name: str,
    names: Dict[str, str],
    start_date: date,
    end_date: date,
    frequency: str,
    language: str,
    email_config: Dict[str, Any]
) -> Tuple[str, str]:
    """
    Generate HTML and plain text report content.

    Args:
        db: Database session
        project_id: Project ID
        project_name: Project name
        start_date: Report period start
        end_date: Report period end
        frequency: Report frequency
        language: The language of the receiver
        email_config: User's email report settings

    Returns:
        Tuple of (html_content, text_content)
    """
    project_url = settings.app_url(f"/projects/{project_id}/dashboard")
    settings_url = settings.app_url(f"/projects/{project_id}/notifications")

    # Get overview stats
    overview = get_overview_stats(db, project_id, start_date, end_date)

    # Get activity summary for detection count
    activity = get_activity_summary(db, project_id, start_date, end_date)

    # Build stats object for template
    stats = {
        'new_images': overview['new_images'],
        'detections': activity['total_detections'],
        'species_count': overview['total_species']
    }

    # Get top species (limit to 5 for simplified view)
    species = get_species_distribution(db, project_id, start_date, end_date, limit=5)
    # Shown names from here on, the template prints them as they are.
    for sp in species:
        sp['species'] = display_name(sp['species'], names)

    # Get camera health (always included)
    cameras = get_camera_health_summary(db, project_id)

    # Build template data
    template_data = {
        'project_name': project_name,
        'project_url': project_url,
        'settings_url': settings_url,
        'title': translations(language).gettext(REPORT_TITLES[frequency]),
        'period': report_period(language, frequency, start_date, end_date),
        'stats': stats,
        'species': species,
        'cameras': cameras
    }

    return render_email('email_report.html', language=language, **template_data)
