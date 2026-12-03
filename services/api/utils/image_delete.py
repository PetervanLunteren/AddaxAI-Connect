"""
Deleting photos for good: the rows first, the stored files after the commit.

One place for every path that deletes photos (a camera, a project, a
selection in Curation, the photos of a bulk upload), so they cannot drift.

The two halves run at different times on purpose. Object storage has no
rollback: a file deleted before the commit is gone for good when the commit
fails, while its row comes back and points at nothing. So the caller deletes
the rows, commits, and only then hands the files to delete_image_files,
as a background task, because removing the files of a few thousand photos
takes minutes and nobody should wait for it.
"""
from typing import List, NamedTuple, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.logger import get_logger
from shared.models import Classification, Detection, Image
from shared.storage import BUCKET_CROPS, BUCKET_RAW_IMAGES, BUCKET_THUMBNAILS, StorageClient

logger = get_logger("api.image_delete")


class ImageFiles(NamedTuple):
    """The stored files of one deleted photo."""
    uuid: str
    storage_path: Optional[str]
    thumbnail_path: Optional[str]


async def delete_image_rows(db: AsyncSession, which) -> tuple[dict, List[ImageFiles]]:
    """
    Delete the photos that match `which`, a condition on Image such as
    `Image.camera_id == 7` or `Image.id.in_(ids)`, with their detections and
    classifications. Human observations go with them through ON DELETE
    CASCADE. Three statements, whatever the number of photos.

    Does not commit. Returns the counts and the files of the deleted photos,
    taken from the delete itself, for delete_image_files after the commit.
    """
    photos = select(Image.id).where(which)
    detections = select(Detection.id).where(Detection.image_id.in_(photos))
    # Nothing these statements touch is loaded in the session, so it needs no update.
    plain = {"synchronize_session": False}

    classifications = await db.execute(
        delete(Classification).where(Classification.detection_id.in_(detections)).execution_options(**plain)
    )
    deleted_detections = await db.execute(
        delete(Detection).where(Detection.image_id.in_(photos)).execution_options(**plain)
    )
    files = [
        ImageFiles(*row)
        for row in await db.execute(
            delete(Image).where(which)
            .returning(Image.uuid, Image.storage_path, Image.thumbnail_path)
            .execution_options(**plain)
        )
    ]
    counts = {
        "images": len(files),
        "detections": deleted_detections.rowcount,
        "classifications": classifications.rowcount,
    }
    return counts, files


def delete_image_files(files: List[ImageFiles]) -> None:
    """
    Remove the raw photo, thumbnail and crops of every deleted photo. Run it
    after the commit, as a background task: it makes three or more storage
    calls per photo, about 30 ms each.

    Per photo, never by camera prefix. Files are stored under the device id,
    and a retired camera and its re-registration share one, so a prefix wipe
    would take the other camera's photos with it. The crops have no device
    prefix at all (`{uuid}_{idx}.jpg`). The raw bucket is versioned, so the
    raw photo needs every version gone.

    A failure leaves unused files, never a row without its file. One failing
    photo does not stop the rest, and the totals go to the log.
    """
    try:
        storage = StorageClient()
    except Exception as e:
        logger.error("Could not reach object storage to delete photo files",
                     photos=len(files), error=str(e))
        return
    deleted = 0
    failed = 0
    for f in files:
        try:
            if f.storage_path:
                storage.delete_object_versions(BUCKET_RAW_IMAGES, f.storage_path)
                deleted += 1
            if f.thumbnail_path:
                storage.delete_object(BUCKET_THUMBNAILS, f.thumbnail_path)
                deleted += 1
            for name in storage.list_objects(BUCKET_CROPS, prefix=f"{f.uuid}_"):
                storage.delete_object(BUCKET_CROPS, name)
                deleted += 1
        except Exception as e:
            failed += 1
            logger.error("Failed to delete some files of a photo", image_uuid=f.uuid, error=str(e))
    logger.info("Deleted photo files", photos=len(files), files=deleted, failed_photos=failed)
