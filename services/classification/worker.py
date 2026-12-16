"""
Classification Worker

Consumes detections from the detection queue, runs the species model of the
image's project on its animal detections, and stores the results. The
models are held by registry.ModelRegistry; which one an image gets is the
project's choice at creation.
"""
import os

from shared.bulk_jobs import is_bulk_image_cancelled
from shared.logger import get_logger, set_image_id
from shared.queue import (
    RedisQueue,
    QUEUE_DETECTION_COMPLETE,
    QUEUE_DETECTION_COMPLETE_BULK,
    HEARTBEAT_KEY_CLASSIFICATION,
    DEVICE_KEY_CLASSIFICATION,
    MODELS_KEY_CLASSIFICATION,
)
from config import get_settings
import torch
from shared.device import select_device
from registry import ModelRegistry, available_memory_mb
from storage_operations import download_image_from_minio
from db_operations import get_detections_for_image, insert_classifications, update_image_status, models_in_use
from live_alerts import publish_person_vehicle_events, send_live_alerts

# Enable PIL to load truncated images from camera traps
from PIL import ImageFile
ImageFile.LOAD_TRUNCATED_IMAGES = True

logger = get_logger("classification")
settings = get_settings()


def tier_bulk_raw_cold(image_uuid: str) -> None:
    """Push a finished bulk image's raw straight to the cold tier.

    Bulk uploads are old SD-card data that nobody browses in real time, so
    there is no reason to keep the raw on local disk waiting for the daily
    disk-budget watchdog. Once classification is done the raw is no longer
    read by the pipeline, so tag it cold here and let the ILM rule move it
    off-box. Best-effort: a tagging failure must not fail an already
    classified image. Inert when the cold tier is disabled.
    """
    from shared.database import get_db_session
    from shared.models import Image as ImageModel
    from shared.storage import StorageClient, BUCKET_RAW_IMAGES
    try:
        with get_db_session() as db:
            record = db.query(ImageModel).filter(ImageModel.uuid == image_uuid).first()
            storage_path = record.storage_path if record else None
        if storage_path:
            StorageClient().tag_object_cold(BUCKET_RAW_IMAGES, storage_path)
            logger.info("Tagged bulk raw image for cold tier", image_uuid=image_uuid)
    except Exception as e:
        logger.warning("Failed to tag bulk image cold", image_uuid=image_uuid, error=str(e))


def remove_private_image(image_uuid: str, detections, message: dict, is_bulk: bool) -> bool:
    """Replace the photo with the privacy placeholder when the project asks for it.

    Runs before anything is downloaded. True means the image is finished
    here: the placeholder is in storage, the row is stamped and classified,
    and the person/vehicle alerts went out without a photo. False means the
    photo is kept and the normal pipeline continues. See shared/privacy.py.
    """
    from datetime import datetime, timezone
    from shared.database import get_db_session
    from shared.models import Image as ImageModel, Camera, Project
    from shared.privacy import PRIVACY_CATEGORIES, removed_categories, replace_with_placeholder
    from shared.storage import StorageClient

    with get_db_session() as db:
        image_record = db.query(ImageModel).filter(ImageModel.uuid == image_uuid).first()
        camera = db.query(Camera).filter(Camera.id == image_record.camera_id).first() if image_record else None
        project = db.query(Project).filter(Project.id == camera.project_id).first() if camera else None
        if not (image_record and camera and project):
            return False
        categories = removed_categories(detections, project)
        if not categories:
            return False

        # Objects first, stamp second. A failed upload raises here and leaves
        # an unstamped row (the image ends up failed, visible), never a
        # stamped row with the bytes still in storage.
        replace_with_placeholder(StorageClient(), image_record, categories)
        image_record.privacy_removed_at = datetime.now(timezone.utc)
        db.commit()
        logger.info(
            "Replaced photo with privacy placeholder",
            image_uuid=image_uuid,
            project_id=project.id,
            categories=categories,
        )

        # Same fan-out rule as a kept photo: live images alert, bulk never.
        # A failed publish loses the alert, not the image, like the branches
        # below: the placeholder is written and the row stamped by now.
        if not is_bulk:
            pv_dets = [d for d in detections
                       if d.category in PRIVACY_CATEGORIES and d.confidence >= project.detection_threshold]
            try:
                publish_person_vehicle_events(
                    camera, image_record, image_uuid, pv_dets, None, message.get("timestamp")
                )
            except Exception as e:
                logger.error("Failed to publish pv notification event", error=str(e))

    update_image_status(image_uuid, "classified")
    return True


def process_detection_complete(message: dict, registry: ModelRegistry) -> None:
    """
    Process detection-complete message through classification pipeline.

    Args:
        message: Queue message with detection metadata
        registry: The loaded models, one per project model in use

    Raises:
        Exception: If processing fails (crashes worker)
    """
    image_uuid = message.get("image_uuid")
    num_detections = message.get("num_detections", 0)
    detection_ids = message.get("detection_ids", [])
    is_bulk = message.get("origin") == "bulk"

    if not image_uuid:
        raise ValueError(f"Invalid message format: {message}")

    # Set correlation ID for logging
    set_image_id(image_uuid)

    # Cooperative stop: skip images of a cancelled bulk job before any download
    # or classification. Only bulk-origin images can belong to a job.
    if is_bulk and is_bulk_image_cancelled(image_uuid):
        logger.info("Skipping cancelled bulk image", image_uuid=image_uuid)
        return

    logger.info(
        "Processing classification request",
        image_uuid=image_uuid,
        num_detections=num_detections,
        origin=message.get("origin", "live"),
    )

    temp_files = []

    try:
        # Step 1: Update status to classifying
        update_image_status(image_uuid, "classifying")

        # If no detections, skip classification
        if num_detections == 0:
            logger.info("No detections to classify, skipping", image_uuid=image_uuid)
            update_image_status(image_uuid, "classified")
            logger.info("Image processing complete (no detections)", image_uuid=image_uuid)
            return

        # Step 2: Fetch detection records and project config from database
        image_id, image_width, image_height, detections, project = get_detections_for_image(image_uuid)

        # Privacy removal comes first, before any download: a project that
        # deletes photos of people or vehicles never has this photo touched
        # again, and nothing below runs for it.
        if remove_private_image(image_uuid, detections, message, is_bulk):
            logger.info("Image processing complete (photo removed for privacy)", image_uuid=image_uuid)
            return

        # Check if any detections are animals
        animal_detections = [d for d in detections if d.category == "animal"]

        if not animal_detections:
            logger.info(
                "No animal detections to classify",
                image_uuid=image_uuid,
                num_detections=len(detections)
            )
            update_image_status(image_uuid, "classified")

            # Bulk uploads never alert. A failed publish loses the alert, not the image.
            if not is_bulk:
                try:
                    send_live_alerts(image_uuid, detections, [], message.get("timestamp"))
                except Exception as e:
                    logger.error("Failed to publish notification event", error=str(e))

            logger.info("Image processing complete (no animals)", image_uuid=image_uuid)
            return

        # The project's model is needed only now, after every early return,
        # so images without animals never depend on it. The first image of a
        # model a new project picked loads it here.
        if project is None:
            raise ValueError("Image has no project, cannot classify")
        model = registry.get(project.classification_model)

        # Step 3: Download full image from MinIO
        # Note: We need to fetch storage_path from database since it's not in queue message
        from shared.database import get_db_session
        from shared.models import Image
        with get_db_session() as db:
            image_record = db.query(Image).filter(Image.uuid == image_uuid).first()
            if not image_record:
                raise ValueError(f"Image not found: {image_uuid}")
            storage_path = image_record.storage_path

        image_path = download_image_from_minio(storage_path)
        temp_files.append(image_path)

        # Step 4: Run classification on animal detections
        classifications = model.classify(image_path, detections, project)

        logger.info(
            "Classifications generated",
            image_uuid=image_uuid,
            num_classifications=len(classifications)
        )

        # Step 5: Insert classifications into database
        classification_ids = insert_classifications(classifications)

        # Step 6: Update image status to classified
        update_image_status(image_uuid, "classified")

        # Step 7: Publish the notification events. Same rule as above.
        if not is_bulk:
            try:
                send_live_alerts(image_uuid, detections, classifications, message.get("timestamp"))
            except Exception as e:
                logger.error("Failed to publish notification event", error=str(e))

        logger.info(
            "Image processing complete",
            image_uuid=image_uuid,
            num_classifications=len(classifications),
            classification_ids=classification_ids
        )

    except Exception as e:
        # Update status to failed
        try:
            update_image_status(image_uuid, "failed")
        except Exception as db_error:
            logger.error("Failed to update status to failed", error=str(db_error))

        logger.error(
            "Image classification failed",
            image_uuid=image_uuid,
            error=str(e),
            exc_info=True
        )
        raise

    finally:
        # Cleanup temporary files
        for temp_file in temp_files:
            try:
                os.unlink(temp_file)
            except Exception:
                pass


def report_models(queue: RedisQueue, registry: ModelRegistry) -> None:
    """Tell the API which models are loaded and how much memory is free, so
    the create dialog knows which models a new project can still pick. Runs
    on every heartbeat tick, so the report outlives a Redis restart and picks
    up a model loaded on first use within a minute."""
    try:
        queue.record_models(MODELS_KEY_CLASSIFICATION, available_memory_mb(), registry.loaded)
    except Exception as e:
        logger.warning("Failed to report loaded models", error=str(e))


def main():
    """Main entry point for the classification worker"""
    logger.info("Classification worker starting", log_level=settings.log_level)

    # Decide the device before any model download, so a GPU server that
    # cannot see its card fails in a second instead of after the download.
    device = select_device(settings.use_gpu, torch.cuda.is_available())
    registry = ModelRegistry(device, settings.models_dir)
    registry.load_all(models_in_use())

    # Initialize queue consumer. Priority BRPOP keeps live ahead of bulk.
    queue = RedisQueue(QUEUE_DETECTION_COMPLETE)
    queue.record_device(DEVICE_KEY_CLASSIFICATION, device)
    priority_queues = [QUEUE_DETECTION_COMPLETE, QUEUE_DETECTION_COMPLETE_BULK]

    # Process messages forever. Each image reads its own project's config.
    def handle_message(msg):
        process_detection_complete(msg, registry)
        # Only reached when classification succeeded (it raises on failure).
        if msg.get("origin") == "bulk":
            tier_bulk_raw_cold(msg.get("image_uuid"))

    logger.info("Listening for messages", queues=priority_queues)
    queue.consume_forever_priority(
        priority_queues, handle_message, heartbeat_key=HEARTBEAT_KEY_CLASSIFICATION,
        on_tick=lambda: report_models(queue, registry),
    )


if __name__ == "__main__":
    main()
