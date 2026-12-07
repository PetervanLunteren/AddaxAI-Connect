"""Cover images and camera reference photos are never public.

They used to sit in the web folder of the frontend container, under names
made of the camera or project id. Anyone could fetch them by counting, with
no login, and a reference photo shows where a camera hangs (addax-audit #12,
finding 1). Now the api serves them, after the same checks as the camera or
project itself. Who gets which photo is tested against a real database in
tests/db_api/test_uploaded_image_access.py.
"""
from __future__ import annotations

import ast
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

REPO = Path(__file__).resolve().parents[2]
_api = str(REPO / "services" / "api")
if _api not in sys.path:
    sys.path.insert(0, _api)

from shared.models import Camera, Project  # noqa: E402
from routers import cameras as cameras_module  # noqa: E402
from routers.cameras import camera_to_response, delete_reference_files  # noqa: E402
from routers.projects import build_project_image_urls  # noqa: E402
from utils.image_processing import stored_image_response, version_suffix  # noqa: E402

ROUTERS = Path(_api) / "routers"
CHANGED = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
SUFFIX = f"?v={int(CHANGED.timestamp())}"


class TestStoredImageResponse:
    @pytest.mark.asyncio
    async def test_serves_the_file(self, tmp_path):
        (tmp_path / "camera_1.jpg").write_bytes(b"\xff\xd8 pixels\n more")

        response = await stored_image_response(str(tmp_path), "camera_1.jpg")

        assert response.body == b"\xff\xd8 pixels\n more"
        assert response.media_type == "image/jpeg"
        assert response.headers["cache-control"].startswith("private")

    @pytest.mark.asyncio
    async def test_png_keeps_its_type(self, tmp_path):
        (tmp_path / "project_1.png").write_bytes(b"png")

        response = await stored_image_response(str(tmp_path), "project_1.png")

        assert response.media_type == "image/png"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", ["camera_3.html", "camera_5.js", "camera_7.svg"])
    async def test_the_type_never_follows_the_file_name(self, tmp_path, name):
        """A file stored under another extension before the upload was fixed
        goes out as a picture, so a browser never runs it."""
        (tmp_path / name).write_bytes(b"<script>")

        response = await stored_image_response(str(tmp_path), name)

        assert response.media_type == "image/jpeg"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", [None, "", "camera_9.jpg"])
    async def test_no_photo_is_a_404(self, tmp_path, name):
        with pytest.raises(HTTPException) as exc:
            await stored_image_response(str(tmp_path), name)
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_a_stored_name_cannot_leave_the_folder(self, tmp_path):
        folder = tmp_path / "reference-images"
        folder.mkdir()
        (tmp_path / "secret.jpg").write_bytes(b"secret")

        with pytest.raises(HTTPException) as exc:
            await stored_image_response(str(folder), "../secret.jpg")
        assert exc.value.status_code == 404


class TestUrls:
    def test_version_suffix(self):
        assert version_suffix(CHANGED) == SUFFIX
        assert version_suffix(None) == ""

    def test_camera_urls_point_at_the_api(self):
        camera = Camera(
            id=7, device_id="CAM-7", project_id=1, config={}, updated_at=CHANGED,
            reference_image_path="camera_7.jpg", reference_thumbnail_path="camera_7_thumb.jpg",
        )

        out = camera_to_response(camera, tz=timezone.utc)

        assert out.reference_image_url == f"/api/cameras/7/reference-image{SUFFIX}"
        assert out.reference_thumbnail_url == f"/api/cameras/7/reference-image/thumbnail{SUFFIX}"

    def test_camera_without_a_photo_has_no_urls(self):
        out = camera_to_response(Camera(id=7, device_id="CAM-7", project_id=1, config={}), tz=timezone.utc)

        assert out.reference_image_url is None
        assert out.reference_thumbnail_url is None

    def test_project_urls_point_at_the_api(self):
        project = Project(
            id=3, name="Griend", updated_at=CHANGED,
            image_path="project_3.jpg", thumbnail_path="project_3_thumb.jpg",
        )

        assert build_project_image_urls(project) == (
            f"/api/projects/3/image{SUFFIX}",
            f"/api/projects/3/image/thumbnail{SUFFIX}",
        )
        assert build_project_image_urls(Project(id=3, name="Griend")) == (None, None)


class TestNothingUploadedIsStatic:
    def test_the_frontend_container_mounts_no_folder(self):
        """Everything in the web root of that container is public. The two
        folders were mounted there, that was the leak."""
        compose = (REPO / "docker-compose.yml").read_text()
        service = compose.split("\n  frontend:\n", 1)[1].split("\n\n", 1)[0]

        assert "container_name: addaxai-frontend" in service
        assert "\n    volumes:" not in service

    @pytest.mark.parametrize("path", [
        ROUTERS / "cameras.py", ROUTERS / "projects.py",
        ROUTERS / "project_images.py", ROUTERS / "camera_reference_images.py",
    ])
    def test_no_route_hands_out_a_static_address(self, path):
        source = path.read_text()

        assert 'f"/reference-images/' not in source
        assert 'f"/project-images/' not in source


def _function_source(path: Path, name: str) -> str:
    text = path.read_text()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(text, node)
    raise AssertionError(f"{name} not found in {path}")


class TestReferencePhotoGoesWithItsCamera:
    def test_files_are_removed(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cameras_module, "REFERENCE_IMAGES_DIR", str(tmp_path))
        for name in ("camera_7.jpg", "camera_7_thumb.jpg", "camera_8.jpg"):
            (tmp_path / name).write_bytes(b"x")
        with_photo = Camera(
            id=7, reference_image_path="camera_7.jpg", reference_thumbnail_path="camera_7_thumb.jpg",
        )

        delete_reference_files([with_photo, Camera(id=9)])

        assert os.listdir(tmp_path) == ["camera_8.jpg"]

    @pytest.mark.parametrize("path,func", [
        (ROUTERS / "cameras.py", "delete_camera"),
        (ROUTERS / "cameras.py", "bulk_delete"),
        (ROUTERS / "projects.py", "delete_project"),
    ])
    def test_every_delete_path_removes_them_after_the_commit(self, path, func):
        source = _function_source(path, func)

        assert "delete_reference_files(" in source, f"{func} leaves the reference photos on disk"
        assert source.rindex("db.commit()") < source.index("delete_reference_files("), (
            f"{func} removes the reference photos before the commit"
        )

    def test_retiring_keeps_the_photo(self):
        """A retired camera keeps its row and its history, so also its photo."""
        assert "delete_reference" not in _function_source(ROUTERS / "cameras.py", "_retire_camera")
