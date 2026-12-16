"""Retiring a camera: out of the project, data kept, device id freed.

What this guards:

1. The retire helper stamps retired_at, rebuilds the camera's deployments
   and removes the open service tasks. The rebuild closes the open
   deployment at the day of the last photo (tests/shared/test_deployment_build.py,
   closed_at). Without the close the old project keeps counting trap nights for
   a camera that left.

2. Storage cleanup goes per image, never by camera prefix. A retired camera
   and its re-registration share one device id, so a prefix wipe for the new
   camera would take the old project's photos with it.

3. Every lookup that treats a camera as live skips retired rows. The device
   id is only unique among live cameras, so a lookup without the filter can
   return the retired row, or raise on two rows.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from shared.models import Camera  # noqa: E402
from routers.cameras import (  # noqa: E402
    _retire_camera,
    camera_delete_counts,
)
from utils.image_delete import ImageFiles, delete_image_files  # noqa: E402
import routers.cameras as cameras_module  # noqa: E402
import utils.image_delete as image_delete_module  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


class _Scalar:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalars(self):
        return self

    def all(self):
        return list(self._value or [])


class _Rowcount:
    def __init__(self, count):
        self.rowcount = count


class _FakeSession:
    """SELECTs return the queued values in order, DELETEs return a rowcount."""

    def __init__(self, selects=(), deleted_tasks=0):
        self._selects = list(selects)
        self._deleted_tasks = deleted_tasks
        self.statements = []

    async def flush(self):
        self.statements.append("FLUSH")

    async def execute(self, query, params=None):
        sql = str(query).strip()
        self.statements.append(sql)
        if sql.upper().startswith("DELETE FROM"):
            return _Rowcount(self._deleted_tasks)
        return _Scalar(self._selects.pop(0) if self._selects else None)


def _camera(camera_id: int = 1) -> Camera:
    return Camera(id=camera_id, device_id="CAM-1", project_id=1)


@pytest.fixture
def rebuilt(monkeypatch):
    """The camera ids the retire helper rebuilt."""
    seen = []

    async def fake_rebuild(db, camera_ids):
        seen.extend(camera_ids)

    monkeypatch.setattr(cameras_module, "rebuild", fake_rebuild)
    return seen


class TestRetireCamera:
    @pytest.mark.asyncio
    async def test_stamps_retired_at_as_aware_utc(self, rebuilt):
        camera = _camera()
        await _retire_camera(_FakeSession(), camera)
        assert camera.retired_at is not None
        assert camera.retired_at.tzinfo is not None

    @pytest.mark.asyncio
    async def test_rebuilds_the_camera_after_the_stamp_is_saved(self, rebuilt):
        """The rebuild reads retired_at from the database, so the flush comes first."""
        db = _FakeSession()
        await _retire_camera(db, _camera(7))
        assert rebuilt == [7]
        assert db.statements[0] == "FLUSH"

    @pytest.mark.asyncio
    async def test_returns_how_many_open_tasks_went(self, rebuilt):
        db = _FakeSession(deleted_tasks=3)
        assert await _retire_camera(db, _camera()) == 3
        assert any("camera_service_tasks" in s for s in db.statements if s.upper().startswith("DELETE"))


class TestPreviewCountsOpenTasks:
    @pytest.mark.asyncio
    async def test_open_tasks_per_camera(self):
        cameras = [_camera(1), Camera(id=2, device_id="CAM-2", project_id=1)]
        db = _FakeSession(selects=[[(1, 10, 4)], [(2, 2)]])
        items = await camera_delete_counts(db, cameras)
        by_id = {i.camera_id: i for i in items}
        assert (by_id[1].images, by_id[1].verified_images, by_id[1].open_tasks) == (10, 4, 0)
        assert (by_id[2].images, by_id[2].verified_images, by_id[2].open_tasks) == (0, 0, 2)


class _FakeStorage:
    instances: list = []

    def __init__(self):
        self.calls = []
        _FakeStorage.instances.append(self)

    def delete_object_versions(self, bucket, key):
        self.calls.append(("versions", bucket, key))

    def delete_object(self, bucket, key):
        if key == "boom":
            raise RuntimeError("storage down")
        self.calls.append(("delete", bucket, key))

    def list_objects(self, bucket, prefix=None):
        self.calls.append(("list", bucket, prefix))
        return [f"{prefix}0.jpg", f"{prefix}1.jpg"] if bucket == "crops" else []


class TestStorageDeletionIsPerImage:
    @pytest.fixture(autouse=True)
    def _fake_storage(self, monkeypatch):
        _FakeStorage.instances = []
        monkeypatch.setattr(image_delete_module, "StorageClient", _FakeStorage)

    def test_only_the_deleted_images_objects_go(self):
        delete_image_files([ImageFiles("u-1", "CAM-1/2026/10/u-1_a.jpg", "CAM-1/2026/10/u-1_a.jpg")])
        calls = _FakeStorage.instances[0].calls
        assert ("versions", "raw-images", "CAM-1/2026/10/u-1_a.jpg") in calls
        assert ("delete", "thumbnails", "CAM-1/2026/10/u-1_a.jpg") in calls
        assert ("list", "crops", "u-1_") in calls
        assert ("delete", "crops", "u-1_0.jpg") in calls
        # Never a camera-wide prefix listing on the image buckets.
        assert not any(c[0] == "list" and c[1] != "crops" for c in calls)

    def test_one_failing_image_does_not_stop_the_rest(self):
        delete_image_files([
            ImageFiles("u-1", None, "boom"),
            ImageFiles("u-2", "CAM-1/u-2.jpg", None),
        ])
        calls = _FakeStorage.instances[0].calls
        assert ("versions", "raw-images", "CAM-1/u-2.jpg") in calls
        assert ("delete", "crops", "u-2_1.jpg") in calls

    def test_missing_paths_are_skipped(self):
        delete_image_files([ImageFiles("u-9", None, None)])
        calls = _FakeStorage.instances[0].calls
        assert [c[0] for c in calls] == ["list", "delete", "delete"]  # crops only


class TestLiveLookupsSkipRetiredCameras:
    """The device id is unique among live cameras only. Any lookup by device
    id that does not filter on retired_at can hit the retired row (ingestion
    would then write a new photo onto a camera that left) or two rows."""

    LOOKUP_FILES = [
        REPO / "services/ingestion/db_operations.py",
        REPO / "services/api/routers/cameras.py",
        REPO / "services/api/routers/bulk_upload.py",
    ]

    def test_every_device_id_lookup_filters_retired(self):
        offenders = []
        for path in self.LOOKUP_FILES:
            lines = path.read_text().splitlines()
            for i, line in enumerate(lines):
                if "filter_by(device_id=" in line or re.search(r"Camera\.device_id\s*==", line):
                    window = "\n".join(lines[i: i + 4])
                    if "retired_at" not in window:
                        offenders.append(f"{path.relative_to(REPO)}:{i + 1}")
        assert offenders == [], f"device id lookups without a retired filter: {offenders}"

    SCAN_FILES = [
        REPO / "services/notifications/camera_alerts.py",
        REPO / "services/notifications/theft_watch.py",
        REPO / "services/notifications/sim_expiry.py",
    ]

    def test_live_camera_scans_filter_retired(self):
        """The jobs that alarm on silent cameras must not see retired ones."""
        for path in self.SCAN_FILES:
            assert "Camera.retired_at.is_(None)" in path.read_text(), path.name


class TestDeleteEndpointsOfferKeepData:
    def test_both_delete_paths_can_retire(self):
        source = (REPO / "services/api/routers/cameras.py").read_text()
        for name in ("async def delete_camera", "async def bulk_delete"):
            body = source.split(name, 1)[1].split("\n@router", 1)[0]
            assert "keep_data" in body, name
            assert "await _retire_camera(" in body, name
            # A running bulk upload blocks a retire too, the worker would
            # otherwise write images onto a camera that is leaving.
            assert body.index("await _assert_no_live_bulk_jobs(") < body.index("await _retire_camera("), name


class TestDeviceIdInUseDetail:
    """The refusal when a Camera ID is live elsewhere must say what to do,
    and must only name the other project to someone who can see it."""

    @pytest.fixture(autouse=True)
    def _imports(self):
        from shared.models import Project, User  # noqa: F401
        from routers.cameras import device_id_in_use_detail
        self.detail = device_id_in_use_detail
        self.Project = Project
        self.User = User

    def _existing(self, project_id=1):
        return Camera(id=3, device_id="861943070143788", project_id=project_id)

    @pytest.mark.asyncio
    async def test_same_project_says_so(self):
        text = await self.detail(_FakeSession(), self._existing(1), None, 1)
        assert text == "Camera ID 861943070143788 is already in use in this project."

    @pytest.mark.asyncio
    async def test_member_of_the_other_project_sees_its_name(self, monkeypatch):
        async def can_access(user, project_id, db):
            return True
        monkeypatch.setattr(cameras_module, "can_access_project", can_access)
        db = _FakeSession(selects=[self.Project(id=1, name="Forêt d'Anlier")])
        text = await self.detail(db, self._existing(1), self.User(id=5), 2)
        assert text == (
            "Camera ID 861943070143788 is already in use in project Forêt d'Anlier. "
            "Retire it there first, then add it here."
        )

    @pytest.mark.asyncio
    async def test_outsider_does_not_learn_the_project_name(self, monkeypatch):
        async def can_access(user, project_id, db):
            return False
        monkeypatch.setattr(cameras_module, "can_access_project", can_access)
        db = _FakeSession()
        text = await self.detail(db, self._existing(1), self.User(id=5), 2)
        assert "another project" in text
        assert "Anlier" not in text
        assert db.statements == []  # no project lookup for an outsider

    @pytest.mark.asyncio
    async def test_no_user_means_generic(self):
        text = await self.detail(_FakeSession(), self._existing(1), None, 2)
        assert text.startswith("Camera ID 861943070143788 is already in use in another project.")
        # UI copy carries no colons, see the repo conventions.
        assert ":" not in text
