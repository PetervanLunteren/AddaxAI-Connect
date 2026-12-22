"""
SPARROW receiver: takes photos from SPARROW units and hands them to ingestion.

A SPARROW unit (Microsoft's edge device) talks to a server with the device API
of Sparrow Studio. Microsoft's sparrow-comm package serves that API. This
service plugs Connect into it at two points:

- The sink writes every photo into the upload folder, under SPARROW/, with the
  file name the camera gave it. From there ingestion treats it like any
  other camera (the SPARROW profile in shared/shared/camera_profiles.py).
- The registry is sparrow-comm's own SQLite store, for onboarding keys and
  units, with the model settings of this server and no metrics.

See "SPARROW units" in DEVELOPERS.md.
"""
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from sparrow_comm.device_api import make_device_router
from sparrow_comm.hooks import Device
from sparrow_comm.items import CommitResult, Item
from sparrow_comm.store import Store
from sparrow_comm.util import atomic_write

# The upload folder that ingestion watches; photos go in its SPARROW folder.
SPARROW_FOLDER = "SPARROW"


def _env_bool(name: str) -> bool:
    """A required true/false setting. Anything else stops the service."""
    value = os.environ[name].strip().lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false, got {value!r}")
    return value == "true"


def model_settings_from_env() -> dict[str, Any]:
    """
    What the units on this server detect and send, read once at start.

    Keys are Sparrow Studio's column names, which sparrow-comm turns into the
    answer to the unit's model settings call. With a threshold above 1 the
    unit detects nothing, so with blanks kept it sends every photo without
    boxes drawn in, and none is dropped as a person.
    """
    return {
        "model_keep_blanks": _env_bool("SPARROW_KEEP_BLANKS"),
        "model_detection_threshold": float(os.environ["SPARROW_DETECTION_THRESHOLD"]),
        "model_classification_enabled": _env_bool("SPARROW_CLASSIFICATION_ENABLED"),
    }


class UploadFolderSink:
    """Writes each photo into the upload folder, where ingestion picks it up."""

    def __init__(self, upload_dir: Path) -> None:
        self.folder = upload_dir / SPARROW_FOLDER

    def seen(self, item: Item) -> bool:
        # Only the pull channels (IMAP, FTPS) ask this; the device API does not.
        return False

    def commit(self, item: Item) -> CommitResult:
        if item.kind != "image":
            raise ValueError(f"Only photos are accepted, not {item.kind}")
        # item.name is already reduced to letters, digits and -_. by
        # sparrow-comm. A leading dot would hide the file from ingestion.
        if item.name.startswith("."):
            raise ValueError(f"Invalid file name: {item.name!r}")
        # Write to a hidden name and rename, as Pure-FTPd does, so ingestion
        # never reads half a photo. atomic_write also makes the folder, which
        # ingestion removes when it is empty.
        atomic_write(self.folder / f".{item.name}", item.data)
        os.replace(self.folder / f".{item.name}", self.folder / item.name)
        return CommitResult(id=item.name)


class ConnectRegistry(Store):
    """sparrow-comm's SQLite store, with this server's settings and no metrics."""

    def __init__(self, db_path: Path, model_settings: dict[str, Any]) -> None:
        # The store's own file folder is unused: photos go through the sink.
        super().__init__(db_path, data_dir=db_path.parent)
        self.model_settings = model_settings

    def device_settings(self, device_id: int) -> dict[str, Any]:
        return self.model_settings

    def record_metrics(
        self,
        device: Device,
        metric_type: str,
        reading_ts: Any,
        battery_voltage: float | None,
        cpu_temp_c: float | None,
        payload: dict[str, Any],
    ) -> int:
        # A unit posts metrics every minute and nothing reads them yet.
        return 0


def create_app(upload_dir: Path, db_path: Path, model_settings: dict[str, Any]) -> FastAPI:
    app = FastAPI(title="sparrow-receiver")
    registry = ConnectRegistry(db_path, model_settings)
    app.include_router(make_device_router(registry, UploadFolderSink(upload_dir)))

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    return app


def app_from_env() -> FastAPI:
    """Factory for ``uvicorn --factory main:app_from_env``."""
    return create_app(
        upload_dir=Path(os.environ["FTPS_UPLOAD_DIR"]),
        db_path=Path(os.environ["SPARROW_COMM_DB"]),
        model_settings=model_settings_from_env(),
    )
