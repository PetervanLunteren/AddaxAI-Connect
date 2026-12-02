"""
WildlifeNL notifications worker

Consumes QUEUE_NOTIFICATION_WILDLIFENL and posts each detection to the
WildlifeNL API with the token saved on the project. Facts only: no photo
and no link go to WildlifeNL, so the message's attachment path is not used.

One message is one detection. The coordinator already decided that the
rule matched and wrote the notification log row; this worker only
delivers and records the outcome, on the log row and on the project's
integration row (last_sent_at, events_sent, last_error, health_status) so
the integration page can show whether the connection works.

Like the other delivery workers there is no retry: a failed send is
logged as failed with the reason and the message is dropped. The token is
read from the project's row per message, so a new login takes effect on
the next detection without a restart.

A development server needs no guard here: scripts/restore.sh deletes the
restored project_integrations rows on a dev box, so dev only holds logins
someone made there on purpose.
"""
from functools import partial
from typing import Any, Dict

from shared import integration_delivery
from shared.config import get_settings
from shared.integration_delivery import update_notification_status
from shared.logger import get_logger
from shared.project_channels import WILDLIFENL
from shared.queue import (
    RedisQueue,
    QUEUE_NOTIFICATION_WILDLIFENL,
    HEARTBEAT_KEY_NOTIFICATIONS_WILDLIFENL,
)
from shared.wildlifenl import WildlifeNLClient, WildlifeNLError, is_configured

logger = get_logger("notifications-wildlifenl")

load_config = partial(integration_delivery.load_config, WILDLIFENL)
record_success = partial(integration_delivery.record_success, WILDLIFENL)
record_failure = partial(integration_delivery.record_failure, WILDLIFENL)

NOT_SET_UP = "WildlifeNL is not set up for this project"
LOGIN_REFUSED = "WildlifeNL no longer accepts the login. Connect again on the WildlifeNL page."


def process_message(message: Dict[str, Any]) -> None:
    """
    Expected message structure:
    {
        'notification_log_id': int,
        'project_id': int,
        'event': dict,                          # WildlifeNL detection payload
        'attachment_minio_path': str | None,    # not used, no photo is sent
    }
    """
    log_id = message.get('notification_log_id')
    project_id = message.get('project_id')
    detection = message.get('event')

    if not log_id or not project_id or not isinstance(detection, dict):
        logger.error(
            "Invalid message format",
            has_log_id=log_id is not None,
            has_project_id=project_id is not None,
            has_event=isinstance(detection, dict),
        )
        return

    logger.info(
        "Processing wildlifenl detection",
        log_id=log_id,
        project_id=project_id,
        species=detection.get('speciesName'),
    )

    config = load_config(project_id)
    if not is_configured(config):
        logger.warning(NOT_SET_UP, log_id=log_id, project_id=project_id)
        update_notification_status(log_id, 'failed', error_message=NOT_SET_UP)
        return

    client = WildlifeNLClient(get_settings().wildlifenl_base_url, config["token"])
    try:
        detection_id = client.create_detection(detection)
    except WildlifeNLError as e:
        # A refused login is the one failure the admin can fix, so it says how
        reason = LOGIN_REFUSED if e.status == 401 else str(e)
        logger.error(
            "Failed to post wildlifenl detection",
            log_id=log_id,
            project_id=project_id,
            status=e.status,
            error=str(e),
        )
        update_notification_status(log_id, 'failed', error_message=reason)
        record_failure(project_id, reason)
        return

    update_notification_status(log_id, 'sent')
    record_success(project_id)
    logger.info(
        "Wildlifenl detection sent",
        log_id=log_id,
        project_id=project_id,
        detection_id=detection_id,
    )


def main() -> None:
    logger.info("Starting wildlifenl notifications worker")

    queue = RedisQueue(QUEUE_NOTIFICATION_WILDLIFENL)
    logger.info("Listening for wildlifenl detections", queue=QUEUE_NOTIFICATION_WILDLIFENL)

    try:
        queue.consume_forever(
            process_message, heartbeat_key=HEARTBEAT_KEY_NOTIFICATIONS_WILDLIFENL
        )
    except KeyboardInterrupt:
        logger.info("Shutting down wildlifenl notifications worker")


if __name__ == "__main__":
    main()
