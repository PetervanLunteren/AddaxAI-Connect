"""What is stored of an uploaded project cover or camera reference photo.

The stored file used to be the upload itself, under a name that ended in the
extension of the upload's own file name. A real JPEG sent as `x.html` or
`x.js` was stored and served as a web page or a script, and every photo kept
the GPS position its phone wrote into it (addax-audit #12, finding 2). Now
the server stores a picture it made, under a name it chose.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi import UploadFile
from PIL import Image
from starlette.datastructures import Headers

_api = str(Path(__file__).resolve().parents[2] / "services" / "api")
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.image_processing import (  # noqa: E402
    MAX_FILE_SIZE_BYTES, delete_uploaded_images, save_uploaded_image,
)

ORIENTATION = 0x0112
GPS_IFD = 0x8825
MARKUP = b"<script src=/reference-images/camera_5.js></script>"


def phone_photo() -> bytes:
    """A JPEG as a phone makes it: stored lying down (40 wide, 20 high) with
    a tag that says to turn it, a GPS position, and here also markup in a
    comment segment and bytes after the end of the picture."""
    img = Image.new("RGB", (40, 20), "green")
    exif = img.getexif()
    exif[ORIENTATION] = 6
    exif.get_ifd(GPS_IFD)[2] = (52.0, 5.0, 30.0)
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif.tobytes(), comment=MARKUP)
    return out.getvalue() + b"/*trailing*/alert(1)"


def upload(content: bytes, filename: str, content_type: str = "image/jpeg") -> UploadFile:
    return UploadFile(
        io.BytesIO(content), filename=filename, headers=Headers({"content-type": content_type}),
    )


@pytest.mark.parametrize("sent_as", ["post.html", "tree.js", "photo.JPG", "noextension", "a/../b.svg"])
def test_the_name_never_comes_from_the_upload(tmp_path, sent_as):
    names = save_uploaded_image(upload(phone_photo(), sent_as), str(tmp_path), "camera_3")

    assert names == ("camera_3.jpg", "camera_3_thumb.jpg")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["camera_3.jpg", "camera_3_thumb.jpg"]


def test_nothing_but_the_picture_is_stored(tmp_path):
    save_uploaded_image(upload(phone_photo(), "tree.jpg"), str(tmp_path), "camera_3")

    for name in ("camera_3.jpg", "camera_3_thumb.jpg"):
        stored = (tmp_path / name).read_bytes()
        assert b"<script" not in stored, f"{name} kept the comment segment"
        assert b"alert(1)" not in stored, f"{name} kept the bytes after the picture"
        assert not Image.open(io.BytesIO(stored)).getexif(), f"{name} kept its EXIF"


def test_a_portrait_photo_is_stored_upright(tmp_path):
    save_uploaded_image(upload(phone_photo(), "tree.jpg"), str(tmp_path), "camera_3")

    assert Image.open(tmp_path / "camera_3.jpg").size == (20, 40)
    assert Image.open(tmp_path / "camera_3_thumb.jpg").size == (20, 40)


def test_a_png_is_stored_as_a_jpeg(tmp_path):
    out = io.BytesIO()
    Image.new("RGBA", (30, 30), (255, 0, 0, 0)).save(out, format="PNG")

    names = save_uploaded_image(upload(out.getvalue(), "logo.png", "image/png"), str(tmp_path), "project_1")

    assert names == ("project_1.jpg", "project_1_thumb.jpg")
    assert Image.open(tmp_path / "project_1.jpg").format == "JPEG"


@pytest.mark.parametrize("content,content_type", [
    (b"<html><script>alert(1)</script></html>", "image/jpeg"),
    (b"GIF89a" + b"\x00" * 20, "image/jpeg"),
    (phone_photo(), "text/html"),
    (phone_photo() + b"\x00" * MAX_FILE_SIZE_BYTES, "image/jpeg"),
])
def test_what_is_not_a_small_jpeg_or_png_is_refused_and_stores_nothing(tmp_path, content, content_type):
    with pytest.raises(ValueError):
        save_uploaded_image(upload(content, "photo.jpg", content_type), str(tmp_path), "camera_3")

    assert list(tmp_path.iterdir()) == []


def test_delete_removes_the_named_files_and_skips_what_is_not_there(tmp_path):
    for name in ("camera_3.jpg", "camera_3_thumb.jpg", "camera_4.jpg"):
        (tmp_path / name).write_bytes(b"x")

    delete_uploaded_images(str(tmp_path), "camera_3.jpg", "camera_3_thumb.jpg", None, "gone.jpg")

    assert [p.name for p in tmp_path.iterdir()] == ["camera_4.jpg"]


def test_delete_cannot_leave_the_folder(tmp_path):
    folder = tmp_path / "reference-images"
    folder.mkdir()
    (tmp_path / "keep.jpg").write_bytes(b"x")

    delete_uploaded_images(str(folder), "../keep.jpg")

    assert (tmp_path / "keep.jpg").exists()
