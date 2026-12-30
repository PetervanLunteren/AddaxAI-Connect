"""Tests for the rejected files helpers in the ingestion monitoring router.

reprocess_destination decides where a rejected file goes back to. Getting
it wrong either re-rejects every path-based (INSTAR) file or, worse, writes
outside the upload tree.

The preview helpers and routes show a rejected file to a server admin. Those
files are untrusted, so the tests guard what keeps a preview safe.
"""
import inspect
import io
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from PIL import Image as PILImage
from PIL import ImageFile

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from routers import ingestion_monitoring as monitoring  # noqa: E402
from routers.ingestion_monitoring import (  # noqa: E402
    PREVIEW_IMAGE_WIDTH,
    PREVIEW_TEXT_BYTES,
    get_rejected_file_image,
    get_rejected_file_text,
    preview_kind,
    read_text_preview,
    render_image_preview,
    reprocess_destination,
)


def test_restores_original_relative_path(tmp_path):
    # The INSTAR case: the profile reads lat/lon from the directory, so the
    # file must go back on exactly that path to be identified again.
    dest = reprocess_destination(
        tmp_path,
        "INSTAR/lat52.02368_lon12.98290/20260409/images/A.jpeg",
        str(tmp_path / "rejected" / "missing_datetime" / "20260806T142530_123456_INSTAR_A.jpeg"),
    )
    assert dest == (tmp_path / "INSTAR/lat52.02368_lon12.98290/20260409/images/A.jpeg").resolve()


def test_flat_upload_goes_back_to_root(tmp_path):
    dest = reprocess_destination(
        tmp_path, "IMG_0001.JPG", str(tmp_path / "rejected" / "missing_gps" / "x_IMG_0001.JPG")
    )
    assert dest == (tmp_path / "IMG_0001.JPG").resolve()


def test_row_without_source_path_falls_back_to_current_name(tmp_path):
    # Rows from before source_path existed. The behaviour reprocess always had.
    disk = tmp_path / "rejected" / "missing_gps" / "20260806T142530_123456_IMG_0001.JPG"
    dest = reprocess_destination(tmp_path, None, str(disk))
    assert dest == (tmp_path.resolve() / "20260806T142530_123456_IMG_0001.JPG")


def test_source_path_escaping_the_root_is_ignored(tmp_path):
    disk = tmp_path / "rejected" / "missing_gps" / "evil.jpg"
    dest = reprocess_destination(tmp_path, "../../etc/evil.jpg", str(disk))
    assert dest == (tmp_path.resolve() / "evil.jpg")
    assert tmp_path.resolve() in dest.parents


def test_absolute_source_path_is_ignored(tmp_path):
    # An absolute path joined onto the root replaces it. Must not be honoured.
    disk = tmp_path / "rejected" / "missing_gps" / "evil.jpg"
    dest = reprocess_destination(tmp_path, "/etc/evil.jpg", str(disk))
    assert dest == (tmp_path.resolve() / "evil.jpg")


# --- Preview of a rejected file ---------------------------------------------
#
# The files under rejected/ are untrusted: every camera shares the FTPS
# password. These tests guard the three rules that make a preview safe: the
# server decides the kind from a fixed list, a photo is decoded and saved
# again, and text is cut at a fixed size.


def _jpeg(width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    PILImage.new("RGB", (width, height), (120, 160, 90)).save(buffer, format="JPEG")
    return buffer.getvalue()


class TestPreviewKind:
    @pytest.mark.parametrize("filename, kind", [
        ("A.JPG", "image"),
        ("a.jpeg", "image"),
        ("IMG_0001.JPG.1", "image"),  # Pure-FTPd's rename suffix
        ("DailyReport.txt", "text"),
        ("DailyReport.txt.3", "text"),
        ("%2e%2e%2fi2787esc_enc.txt", "text"),
    ])
    def test_files_ingestion_accepts_get_a_preview(self, filename, kind):
        assert preview_kind(filename) == kind

    @pytest.mark.parametrize("filename", [
        "x.gif", "x.png", "x.mp4", "x.html", "x.svg", "noextension", "report.txt.exe", "",
    ])
    def test_everything_else_gets_none(self, filename):
        assert preview_kind(filename) is None


class TestRenderImagePreview:
    def test_a_big_photo_is_made_smaller_and_saved_again(self, tmp_path):
        original = _jpeg(4000, 3000)
        path = tmp_path / "big.jpg"
        path.write_bytes(original)

        data = render_image_preview(path)

        preview = PILImage.open(io.BytesIO(data))
        assert preview.format == "JPEG"
        assert preview.size == (PREVIEW_IMAGE_WIDTH, 960)
        assert data != original

    def test_a_small_photo_is_not_made_bigger(self, tmp_path):
        path = tmp_path / "small.jpg"
        path.write_bytes(_jpeg(64, 64))

        assert PILImage.open(io.BytesIO(render_image_preview(path))).size == (64, 64)

    def test_the_uploaded_bytes_never_come_back(self, tmp_path):
        # Bytes after the end of the picture, where something can hide
        path = tmp_path / "trailer.jpg"
        path.write_bytes(_jpeg(64, 64) + b"<script>alert(1)</script>")

        assert b"<script>" not in render_image_preview(path)

    def test_a_photo_that_broke_off_shows_what_arrived(self, tmp_path, monkeypatch):
        # services/api/main.py sets this flag for the whole API
        monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
        whole = _jpeg(800, 600)
        path = tmp_path / "half.jpg"
        path.write_bytes(whole[: len(whole) // 2])

        assert PILImage.open(io.BytesIO(render_image_preview(path))).size == (800, 600)

    def test_a_file_that_is_no_picture_is_refused(self, tmp_path):
        path = tmp_path / "fake.jpg"
        path.write_bytes(b"<html><script>alert(1)</script></html>")

        with pytest.raises(ValueError):
            render_image_preview(path)

    def test_a_file_over_the_size_limit_is_not_opened(self, tmp_path, monkeypatch):
        path = tmp_path / "huge.jpg"
        path.write_bytes(_jpeg(64, 64))
        monkeypatch.setattr(monitoring, "PREVIEW_MAX_FILE_BYTES", 10)

        with pytest.raises(ValueError, match="too large"):
            render_image_preview(path)


class TestReadTextPreview:
    def test_text_comes_back_as_it_is(self, tmp_path):
        path = tmp_path / "report.txt"
        path.write_text("IMEI:860946063660255\n<script>alert(1)</script>\n", encoding="utf-8")

        assert read_text_preview(path) == (
            "IMEI:860946063660255\n<script>alert(1)</script>\n", False,
        )

    def test_bytes_that_are_no_text_become_replacement_characters(self, tmp_path):
        path = tmp_path / "binary.txt"
        path.write_bytes(b"ok\xff\xfe")

        assert read_text_preview(path) == ("ok\ufffd\ufffd", False)

    def test_a_long_file_is_cut_and_flagged(self, tmp_path):
        path = tmp_path / "long.txt"
        path.write_bytes(b"a" * (PREVIEW_TEXT_BYTES + 1))

        text, truncated = read_text_preview(path)

        assert len(text) == PREVIEW_TEXT_BYTES
        assert truncated is True

    def test_a_file_of_exactly_the_limit_is_whole(self, tmp_path):
        path = tmp_path / "limit.txt"
        path.write_bytes(b"a" * PREVIEW_TEXT_BYTES)

        assert read_text_preview(path)[1] is False

    def test_an_empty_file(self, tmp_path):
        path = tmp_path / "empty.txt"
        path.write_bytes(b"")

        assert read_text_preview(path) == ("", False)


class _FakeDb:
    """Answers the one query the preview routes make, with the given rows."""

    def __init__(self, *rows):
        self._rows = list(rows)

    async def execute(self, _statement):
        return self

    def scalars(self):
        return self

    def all(self):
        return self._rows


_ADMIN = SimpleNamespace(id=1, email="admin@example.org")


@pytest.fixture
def rejected_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FTPS_UPLOAD_DIR", str(tmp_path))
    directory = tmp_path / "rejected" / "unsupported_camera"
    directory.mkdir(parents=True)
    return directory


def _row(path, filename=None):
    return SimpleNamespace(id=7, filename=filename or path.name, disk_path=str(path), project_id=None)


class TestPreviewRoutes:
    @pytest.mark.asyncio
    async def test_image(self, rejected_dir):
        path = rejected_dir / "A.JPG"
        path.write_bytes(_jpeg(2000, 1500))

        response = await get_rejected_file_image(7, current_user=_ADMIN, db=_FakeDb(_row(path)))

        assert response.media_type == "image/jpeg"
        assert response.headers["cache-control"] == "private, max-age=0"
        assert PILImage.open(io.BytesIO(response.body)).size == (PREVIEW_IMAGE_WIDTH, 960)

    @pytest.mark.asyncio
    async def test_text(self, rejected_dir):
        path = rejected_dir / "report.txt"
        path.write_text("IMEI:1\n", encoding="utf-8")

        response = await get_rejected_file_text(7, current_user=_ADMIN, db=_FakeDb(_row(path)))

        assert (response.text, response.truncated) == ("IMEI:1\n", False)

    @pytest.mark.asyncio
    async def test_the_kind_follows_the_camera_filename_not_the_name_on_disk(self, rejected_dir):
        path = rejected_dir / "20261228T010937_370994_IMG.JPG.1"
        path.write_bytes(_jpeg(64, 64))

        response = await get_rejected_file_image(
            7, current_user=_ADMIN, db=_FakeDb(_row(path, filename="IMG.JPG.1"))
        )

        assert response.media_type == "image/jpeg"

    @pytest.mark.asyncio
    async def test_unknown_row_is_404(self, rejected_dir):
        with pytest.raises(HTTPException) as error:
            await get_rejected_file_image(7, current_user=_ADMIN, db=_FakeDb())
        assert error.value.status_code == 404

    @pytest.mark.asyncio
    async def test_a_path_outside_the_rejected_tree_is_400(self, rejected_dir, tmp_path):
        outside = tmp_path / "secret.txt"
        outside.write_text("secret", encoding="utf-8")

        with pytest.raises(HTTPException) as error:
            await get_rejected_file_text(7, current_user=_ADMIN, db=_FakeDb(_row(outside)))
        assert error.value.status_code == 400

    @pytest.mark.asyncio
    async def test_a_file_that_is_gone_is_404(self, rejected_dir):
        with pytest.raises(HTTPException) as error:
            await get_rejected_file_image(
                7, current_user=_ADMIN, db=_FakeDb(_row(rejected_dir / "gone.jpg"))
            )
        assert error.value.status_code == 404

    @pytest.mark.asyncio
    async def test_the_image_route_refuses_a_text_file(self, rejected_dir):
        path = rejected_dir / "report.txt"
        path.write_text("IMEI:1\n", encoding="utf-8")

        with pytest.raises(HTTPException) as error:
            await get_rejected_file_image(7, current_user=_ADMIN, db=_FakeDb(_row(path)))
        assert error.value.status_code == 415

    @pytest.mark.asyncio
    async def test_the_text_route_refuses_a_photo(self, rejected_dir):
        # Otherwise the raw bytes of a photo would go out as text
        path = rejected_dir / "A.JPG"
        path.write_bytes(_jpeg(64, 64))

        with pytest.raises(HTTPException) as error:
            await get_rejected_file_text(7, current_user=_ADMIN, db=_FakeDb(_row(path)))
        assert error.value.status_code == 415

    @pytest.mark.asyncio
    async def test_an_unsupported_file_has_no_preview_at_all(self, rejected_dir):
        path = rejected_dir / "x.gif"
        path.write_bytes(b"GIF89a")

        for route in (get_rejected_file_image, get_rejected_file_text):
            with pytest.raises(HTTPException) as error:
                await route(7, current_user=_ADMIN, db=_FakeDb(_row(path)))
            assert error.value.status_code == 415

    @pytest.mark.asyncio
    async def test_a_jpg_that_is_no_picture_is_415(self, rejected_dir):
        path = rejected_dir / "fake.jpg"
        path.write_bytes(b"not a picture")

        with pytest.raises(HTTPException) as error:
            await get_rejected_file_image(7, current_user=_ADMIN, db=_FakeDb(_row(path)))
        assert error.value.status_code == 415

    @pytest.mark.asyncio
    async def test_every_photo_view_is_logged_with_the_viewer(self, rejected_dir, monkeypatch):
        path = rejected_dir / "A.JPG"
        path.write_bytes(_jpeg(64, 64))
        lines = []
        monkeypatch.setattr(
            monitoring.logger, "info", lambda message, **fields: lines.append((message, fields))
        )

        await get_rejected_file_image(7, current_user=_ADMIN, db=_FakeDb(_row(path)))

        assert lines == [(
            "Rejected file preview served",
            {"user_id": 1, "user_email": "admin@example.org", "rejection_id": 7, "project_id": None},
        )]

    @pytest.mark.parametrize("route", [get_rejected_file_image, get_rejected_file_text])
    def test_both_routes_are_for_server_admins_only(self, route):
        guard = inspect.signature(route).parameters["current_user"].default
        assert guard.dependency is monitoring.require_server_admin
