"""
Image processing utilities

Validation, thumbnails and the privacy blur, and the storing and serving of
project covers and camera reference photos, which are files on the host.
"""
import asyncio
import os
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, List, Optional
from PIL import Image, ImageFilter, ImageOps
from fastapi import HTTPException, Response, UploadFile, status

from shared.logger import get_logger

logger = get_logger("api.image_processing")

# Constants
MAX_FILE_SIZE_MB = 5
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
THUMBNAIL_MAX_WIDTH = 512  # Max width, maintains aspect ratio
# Long side a whole-frame blur reduces to before scaling back up. Small enough
# that a face filling the frame lands around 15px wide, far below recognition,
# large enough that sky, ground and treeline stay readable so the live feed
# still shows whether a camera points the right way.
FULL_BLUR_LONG_SIDE = 32
ALLOWED_FORMATS = {"JPEG", "PNG"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png"}
PROJECT_IMAGES_DIR = "/app/project-images"
REFERENCE_IMAGES_DIR = "/app/reference-images"


async def stored_image_response(directory: str, filename: Optional[str]) -> Response:
    """
    The answer of a route that serves a project cover or a camera reference
    photo. The caller has checked that the user may see it.

    These files are only reachable through such a route. The folders are not
    in the web server, so a file cannot be fetched by guessing its name.

    The content type is one of two image types and never follows the file
    name, so a browser shows the file as a picture whatever it is called.
    """
    path = Path(directory) / os.path.basename(filename or "")
    if not filename or not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    content = await asyncio.to_thread(path.read_bytes)
    return Response(
        content=content,
        media_type="image/png" if path.suffix == ".png" else "image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


def version_suffix(updated_at: Optional[datetime]) -> str:
    """
    Query suffix for the URL of a cover or reference photo. A replaced photo
    keeps its URL, and the browser shows the old one from its cache until the
    URL changes. The upload routes set updated_at for this.
    """
    return f"?v={int(updated_at.timestamp())}" if updated_at else ""


def validate_image_file(file: UploadFile) -> None:
    """
    Validate uploaded image file.

    Args:
        file: Uploaded file from FastAPI

    Raises:
        ValueError: If file is invalid (format, size, etc.)
    """
    # Check MIME type
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise ValueError(
            f"Invalid file type: {file.content_type}. "
            f"Only JPEG and PNG images are allowed."
        )

    # Check file size by reading the file
    file.file.seek(0, os.SEEK_END)
    file_size = file.file.tell()
    file.file.seek(0)  # Reset to beginning

    if file_size > MAX_FILE_SIZE_BYTES:
        size_mb = file_size / (1024 * 1024)
        raise ValueError(
            f"File size ({size_mb:.1f}MB) exceeds maximum allowed size ({MAX_FILE_SIZE_MB}MB)"
        )

    # Validate it's actually an image by trying to open with Pillow
    try:
        # Open and check format (don't use verify() as it closes the file)
        img = Image.open(file.file)
        img_format = img.format

        # Check format
        if img_format not in ALLOWED_FORMATS:
            raise ValueError(
                f"Invalid image format: {img_format}. "
                f"Only JPEG and PNG are allowed."
            )

        # Load the image to ensure it's valid (without verify())
        # This will raise an exception if the image is corrupted
        img.load()

        # Reset file pointer for subsequent operations
        file.file.seek(0)
    except Exception as e:
        raise ValueError(f"Invalid or corrupted image file: {str(e)}")


def generate_thumbnail(image_file: BinaryIO, max_width: int = THUMBNAIL_MAX_WIDTH) -> BytesIO:
    """
    Generate thumbnail from image file.

    Maintains original aspect ratio (camera trap dimensions).
    Resizes to max_width while preserving aspect ratio.

    Args:
        image_file: File-like object containing image data
        max_width: Maximum width in pixels (height scales proportionally)

    Returns:
        BytesIO object containing thumbnail JPEG data

    Raises:
        ValueError: If thumbnail generation fails
    """
    try:
        # Open image
        img = Image.open(image_file)

        # Convert to RGB if necessary (handles PNG with transparency, etc.)
        if img.mode not in ('RGB', 'L'):
            img = img.convert('RGB')

        # Calculate new dimensions maintaining aspect ratio
        aspect_ratio = img.height / img.width
        new_width = min(max_width, img.width)  # Don't upscale
        new_height = int(new_width * aspect_ratio)

        # Resize with high-quality resampling
        img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

        # Save to BytesIO with high quality
        output = BytesIO()
        img.save(output, format='JPEG', quality=95, optimize=True)
        output.seek(0)

        return output

    except Exception as e:
        raise ValueError(f"Failed to generate thumbnail: {str(e)}")


def save_uploaded_image(file: UploadFile, directory: str, name: str) -> tuple[str, str]:
    """
    Store an uploaded project cover or camera reference photo, with its
    thumbnail, as `<name>.jpg` and `<name>_thumb.jpg` in `directory`.

    What is stored is a picture this server made, under a name this server
    chose. Nothing of the upload is kept as it came in:

    - The name. The upload's own file name is never used. It once decided the
      extension, so a real JPEG sent as `x.html` or `x.js` was stored and
      served as a web page or a script (addax-audit #12, finding 2).
    - The bytes. The pixels are saved again as a JPEG, which leaves out the
      EXIF (a phone writes its GPS position there), comment segments and
      anything after the end of the picture. `info.clear()` is what drops the
      comments: Pillow writes those back by itself when they are still there.
    - The rotation. A phone stores a portrait photo lying down with a tag
      that says how to turn it. The tag goes with the EXIF, so the picture is
      turned first.

    Always a JPEG, also for a PNG, so there is one format and one extension.

    Returns (image_filename, thumbnail_filename).

    Raises:
        ValueError: when the upload is not a JPEG or PNG, or is too big.
    """
    validate_image_file(file)

    img = ImageOps.exif_transpose(Image.open(file.file)).convert("RGB")
    img.info.clear()
    image = BytesIO()
    img.save(image, format="JPEG", quality=95, optimize=True)
    thumbnail = generate_thumbnail(BytesIO(image.getvalue()))

    image_filename = f"{name}.jpg"
    thumbnail_filename = f"{name}_thumb.jpg"
    os.makedirs(directory, exist_ok=True)
    Path(directory, image_filename).write_bytes(image.getvalue())
    Path(directory, thumbnail_filename).write_bytes(thumbnail.getvalue())
    logger.info("Saved uploaded image", directory=directory, file_name=image_filename)

    return (image_filename, thumbnail_filename)


def delete_uploaded_images(directory: str, *filenames: Optional[str]) -> None:
    """
    Remove a project cover or camera reference photo and its thumbnail.

    A name that is None or a file that is already gone is skipped. A file that
    cannot be removed is logged and left, because the caller has already
    changed the database and must not fail on a leftover file.
    """
    for filename in filenames:
        if not filename:
            continue
        path = Path(directory) / os.path.basename(filename)
        try:
            path.unlink(missing_ok=True)
        except OSError as e:
            logger.error("Failed to delete uploaded image", path=str(path), error=str(e), exc_info=True)


def _carried_exif(img: Image.Image) -> bytes:
    """
    The EXIF to write onto a blurred copy, empty when the source has none.

    A blurred frame should keep the capture time, the GPS position and the
    camera model. Those are the fields a download is for, and none of them
    show a face.

    Deliberately `getexif().tobytes()` and never `img.info["exif"]`. The raw
    block a camera writes usually ends with an embedded thumbnail (EXIF IFD1),
    which is a small unblurred copy of the very frame we just blurred. Copying
    the block verbatim carries that thumbnail across and puts the leak straight
    back. Rebuilding from the parsed tags drops IFD1 and keeps IFD0 plus the
    Exif and GPS sub-IFDs. Checked on Pillow 10.2.0 (the pinned version) and
    11.3, identical output on both.

    Returns empty bytes rather than None when there is nothing to carry.
    Pillow raises a TypeError on `exif=None`, so the callers would need a
    branch for it otherwise.
    """
    exif = img.getexif()
    if not exif:
        return b""
    return exif.tobytes()


def apply_privacy_blur(image_data: bytes, blur_regions: List[dict]) -> bytes:
    """
    Apply Gaussian blur to specified regions of an image for privacy.

    Used to blur detected people and vehicles in camera trap images.
    Returns the original bytes unchanged if blur_regions is empty.

    Uses normalized bbox coordinates (0-1 range) so blur works correctly
    at any image size (thumbnails, full images, exports).

    Args:
        image_data: Raw image bytes (JPEG/PNG)
        blur_regions: List of detection bbox dicts, each with a
            "normalized" key containing [x_min, y_min, width, height]
            in 0-1 range relative to the original image dimensions

    Returns:
        JPEG image bytes with specified regions blurred
    """
    if not blur_regions:
        return image_data

    img = Image.open(BytesIO(image_data))
    exif = _carried_exif(img)
    if img.mode != 'RGB':
        img = img.convert('RGB')
    img_w, img_h = img.size

    for region in blur_regions:
        normalized = region.get('normalized')
        if not normalized or len(normalized) != 4:
            continue

        x_min_n, y_min_n, width_n, height_n = normalized
        x1 = max(0, int(x_min_n * img_w))
        y1 = max(0, int(y_min_n * img_h))
        x2 = min(img_w, int((x_min_n + width_n) * img_w))
        y2 = min(img_h, int((y_min_n + height_n) * img_h))

        if x2 <= x1 or y2 <= y1:
            continue

        cropped = img.crop((x1, y1, x2, y2))
        blurred = cropped.filter(ImageFilter.GaussianBlur(radius=25))
        img.paste(blurred, (x1, y1))

    output = BytesIO()
    img.save(output, format='JPEG', quality=95, optimize=True, exif=exif)
    return output.getvalue()


def blur_whole_image(image_data: bytes) -> bytes:
    """
    Blur an entire frame, for images where we cannot tell where the people are.

    Used when the detector has not run yet, and for files that were rejected
    before they ever entered the pipeline. Those have no detections, so
    apply_privacy_blur would find no regions and hand out the raw frame.

    Downscales to a fixed long side and scales back up. The strength therefore
    does not depend on the source resolution, a thumbnail and a 12 MP original
    end up equally unreadable, and the discarded detail is gone for good, where
    a Gaussian blur is in principle reversible. The output keeps the source
    dimensions so callers see the size they asked for.

    Args:
        image_data: Raw image bytes (JPEG/PNG)

    Returns:
        JPEG image bytes with the whole frame blurred
    """
    img = Image.open(BytesIO(image_data))
    exif = _carried_exif(img)
    if img.mode != 'RGB':
        img = img.convert('RGB')

    width, height = img.size
    if max(width, height) > FULL_BLUR_LONG_SIDE:
        scale = FULL_BLUR_LONG_SIDE / max(width, height)
        small = img.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.BILINEAR,
        )
        img = small.resize((width, height), Image.Resampling.BICUBIC)

    output = BytesIO()
    img.save(output, format='JPEG', quality=95, optimize=True, exif=exif)
    return output.getvalue()
