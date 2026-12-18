"""
Tells the notifications service what a live photo shows.

One species_detection event per species, and one per person or vehicle
category. Animals, people and vehicles are each judged on their own box, so
a weak box of one never silences another. No torch in here, so the tests run
the real code.
"""
from io import BytesIO
from typing import Dict, List, Optional

from PIL import Image as PILImage
from PIL import ImageFilter

from shared.database import get_db_session
from shared.label_names import label_names
from shared.logger import get_logger
from shared.models import Camera, Image, Project
from shared.nothing_here import is_nothing_here
from shared.privacy import PRIVACY_CATEGORIES
from shared.queue import RedisQueue, QUEUE_NOTIFICATION_EVENTS
from shared.storage import StorageClient, BUCKET_RAW_IMAGES

from annotated_image import (
    generate_annotated_image,
    upload_annotated_image_to_minio,
    Detection as AnnotatedDetection,
    Classification as AnnotatedClassification,
)
from records import Classification, DetectionInfo

logger = get_logger("classification.live_alerts")


def event_location_and_timestamp(image_record, fallback_timestamp):
    """Where and when for a species_detection event.

    GPS is the photo's own reading (images.gps_lat and gps_lon), never the
    camera row, and never the raw EXIF: an invalid reading such as (0, 0) is
    stored as empty there, so it is not sent on. The timestamp is
    DateTimeOriginal, or the queue message's timestamp when the photo carries
    none.
    """
    metadata = image_record.image_metadata or {}
    location = None
    if image_record.gps_lat is not None:
        location = {"lat": image_record.gps_lat, "lon": image_record.gps_lon}
    timestamp = metadata.get('DateTimeOriginal') or fallback_timestamp
    return location, timestamp


def publish_person_vehicle_events(camera, image_record, image_uuid, pv_dets,
                                  annotated_minio_path, fallback_timestamp) -> None:
    """Publish one species_detection event per person/vehicle category.

    pv_dets are the person and vehicle detections at or above the project
    threshold. annotated_minio_path is None when there is no photo to attach
    (privacy removal, or making the alert photo failed); the delivery workers
    then send text only.
    """
    location, timestamp = event_location_and_timestamp(image_record, fallback_timestamp)
    notification_queue = RedisQueue(QUEUE_NOTIFICATION_EVENTS)
    for category in sorted(set(d.category for d in pv_dets)):
        best_det = max(
            (d for d in pv_dets if d.category == category),
            key=lambda d: d.confidence
        )
        notification_queue.publish({
            "event_type": "species_detection",
            "project_id": camera.project_id,
            "image_uuid": image_uuid,
            "camera_id": camera.id,
            "camera_name": camera.device_id,
            "camera_location": location,
            "species": category,
            "confidence": best_det.confidence,
            "detection_confidence": best_det.confidence,
            "detection_count": len(pv_dets),
            "species_count": sum(1 for d in pv_dets if d.category == category),
            "annotated_minio_path": annotated_minio_path,
            "timestamp": timestamp
        })
        logger.info(
            "Published person/vehicle detection notification",
            species=category,
            confidence=best_det.confidence,
            annotated_minio_path=annotated_minio_path
        )


def send_live_alerts(
    image_uuid: str,
    detections: List[DetectionInfo],
    classifications: List[Classification],
    fallback_timestamp: Optional[str],
) -> None:
    """Publish the events of one live photo. Never call this for a bulk
    upload: an SD card would fire thousands of stale alerts at once.

    classifications is empty for a photo without animals. A photo that cannot
    be downloaded, blurred or drawn on costs the attachment, not the alert.
    """
    with get_db_session() as db:
        image = db.query(Image).filter(Image.uuid == image_uuid).first()
        camera = db.query(Camera).filter(Camera.id == image.camera_id).first() if image else None
        project = db.query(Project).filter(Project.id == camera.project_id).first() if camera else None
        if not project:
            return

        # The boxes the app shows. Detection stores everything from 0.1 up.
        visible = {d.detection_id: d for d in detections if d.confidence >= project.detection_threshold}
        # A box the species model saw no animal in is no animal: no event,
        # and no label on the alert photo.
        animals = [
            c for c in classifications
            if c.detection_id in visible and not is_nothing_here(c.species)
        ]
        pv_dets = [d for d in visible.values() if d.category in PRIVACY_CATEGORIES]
        if not animals and not pv_dets:
            logger.info(
                "All detections below threshold, skipping notifications",
                image_uuid=image_uuid,
                detection_threshold=project.detection_threshold
            )
            return

        annotated_minio_path = None
        try:
            annotated_minio_path = _upload_alert_photo(image, project, visible, animals, pv_dets)
        except Exception as e:
            logger.warning(
                "Failed to make the alert photo, notifications will be sent without it",
                image_uuid=image_uuid,
                error=str(e)
            )

        location, timestamp = event_location_and_timestamp(image, fallback_timestamp)
        notification_queue = RedisQueue(QUEUE_NOTIFICATION_EVENTS)
        by_species: Dict[str, List[Classification]] = {}
        for classification in animals:
            by_species.setdefault(classification.species, []).append(classification)
        for species, found in by_species.items():
            best = max(found, key=lambda c: c.confidence)
            notification_queue.publish({
                "event_type": "species_detection",
                "project_id": camera.project_id,
                "image_uuid": image_uuid,
                "camera_id": camera.id,
                "camera_name": camera.device_id,
                "camera_location": location,
                "species": species,
                "confidence": best.confidence,
                "detection_confidence": visible[best.detection_id].confidence,
                "detection_count": len(classifications),
                "species_count": len(found),
                "annotated_minio_path": annotated_minio_path,
                "timestamp": timestamp
            })
            logger.info(
                "Published species detection notification",
                species=species,
                confidence=best.confidence,
                annotated_minio_path=annotated_minio_path
            )

        publish_person_vehicle_events(
            camera, image, image_uuid, pv_dets, annotated_minio_path, fallback_timestamp
        )


def _upload_alert_photo(image, project, visible: Dict[int, DetectionInfo],
                        animals: List[Classification], pv_dets: List[DetectionInfo]) -> str:
    """The photo of the alert: people and vehicles blurred as the project
    asks, and every visible box drawn. Returns its path in storage. The
    delivery workers read it from there, it has no public URL."""
    photo = StorageClient().download_fileobj(BUCKET_RAW_IMAGES, image.storage_path)
    blur_categories = project.blur_categories()
    photo = _blur(photo, [d for d in pv_dets if d.category in blur_categories])

    labelled = [(visible[c.detection_id], c.species, c.confidence) for c in animals]
    labelled += [(d, d.category, d.confidence) for d in pv_dets]
    annotated = generate_annotated_image(
        image_path=BytesIO(photo),
        detections=[
            (
                AnnotatedDetection(_pixel_box(d), d.category, d.confidence),
                AnnotatedClassification(species, confidence),
            )
            for d, species, confidence in labelled
        ],
        names=label_names(project.classification_model, project.label_language),
    )
    return upload_annotated_image_to_minio(image_bytes=annotated, image_uuid=image.uuid)


def _pixel_box(detection: DetectionInfo) -> Dict[str, int]:
    x, y, width, height = detection.bbox_normalized
    return {
        'x': int(x * detection.image_width),
        'y': int(y * detection.image_height),
        'width': int(width * detection.image_width),
        'height': int(height * detection.image_height),
    }


def _blur(photo: bytes, detections: List[DetectionInfo]) -> bytes:
    """The photo with the boxes of these detections blurred."""
    if not detections:
        return photo
    img = PILImage.open(BytesIO(photo)).convert('RGB')
    for detection in detections:
        x, y, width, height = detection.bbox_normalized
        box = (
            max(0, int(x * img.width)),
            max(0, int(y * img.height)),
            min(img.width, int((x + width) * img.width)),
            min(img.height, int((y + height) * img.height)),
        )
        if box[2] > box[0] and box[3] > box[1]:
            img.paste(img.crop(box).filter(ImageFilter.GaussianBlur(radius=25)), box[:2])
    output = BytesIO()
    img.save(output, format='JPEG', quality=90)
    return output.getvalue()
