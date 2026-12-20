"""The logged routes that touch files, storage or another service.

Same goal as test_activity_routes.py: run each route once with its activity
log call. The storage, the queue and Telegram are stand-ins, and the upload
folder is a temporary one. The database is real.
"""
import io
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from fastapi import BackgroundTasks, UploadFile

from deployment_db import execute, make_camera, make_image, make_project, make_user, rows, scalar, at
from auth.schemas import UserCreate
from auth.user_manager import MIN_PASSWORD_LENGTH, SQLAlchemyUserDatabase, UserManager
from routers import (
    admin, bulk_upload, camera_reference_images, ingestion_monitoring, project_documents, project_images,
    project_taxonomy,
)
from routers.admin import TelegramConfigureRequest
from routers.bulk_upload import CreateBulkUploadRequest, FinalizeRequest
from routers.ingestion_monitoring import BulkActionRequest, DeleteUploadFileRequest
from shared.models import User

pytestmark = pytest.mark.asyncio


def lines() -> list:
    return rows("SELECT * FROM activity_events ORDER BY id")


def logged() -> list:
    return [(line["action"], line["target_label"]) for line in lines()]


def upload(name: str, content: bytes = b"x") -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=name)


@pytest_asyncio.fixture
async def boss(session):
    return await session.get(User, make_user("boss@example.org"))


# Bulk uploads


@pytest.fixture
def no_storage(monkeypatch):
    """The upload routes without a disk check, staging files or a queue."""
    storage = MagicMock()
    storage.list_objects.return_value = ["a.jpg", "b.jpg"]
    monkeypatch.setattr(bulk_upload, "_check_disk_headroom", lambda upload_bytes: None)
    monkeypatch.setattr(bulk_upload, "_delete_staging", lambda key: None)
    monkeypatch.setattr(bulk_upload, "StorageClient", lambda: storage)
    monkeypatch.setattr(bulk_upload, "RedisQueue", lambda name: MagicMock())


async def new_job(session, boss, project, folder="SD-card-1"):
    return await bulk_upload.create_bulk_upload_job(
        project, CreateBulkUploadRequest(folder_name=folder, device_id="CAM-1", total_files=2, total_bytes=10),
        boss, session,
    )


async def test_an_upload_from_start_to_photos_deleted(session, boss, no_storage):
    project = make_project()
    job = await new_job(session, boss, project)

    await bulk_upload.finalize_bulk_upload(project, job.uuid, FinalizeRequest(expected_files=2), boss, session)
    await bulk_upload.cancel_bulk_upload(project, job.uuid, boss, session)
    # No photos yet: nothing to delete, no line.
    await bulk_upload.delete_bulk_upload_images(project, job.uuid, BackgroundTasks(), boss, session)
    photo = make_image(scalar("SELECT id FROM cameras"), None, at(2))
    execute("UPDATE images SET bulk_upload_job_id = (SELECT id FROM bulk_upload_jobs) WHERE uuid = :u", u=photo)
    await bulk_upload.delete_bulk_upload_images(project, job.uuid, BackgroundTasks(), boss, session)
    await bulk_upload.discard_bulk_upload_job(project, job.uuid, boss, session)

    assert logged() == [
        ("upload.create", "SD-card-1"),
        ("upload.finalize", "SD-card-1"),
        ("upload.cancel", "SD-card-1"),
        ("upload.photos_delete", "SD-card-1"),
        ("upload.discard", "SD-card-1"),
    ]
    assert lines()[0]["details"] == {"upload": 1, "camera": "CAM-1", "files": 2}
    assert lines()[3]["details"] == {"upload": 1, "count": 1}


# Rejected files and the upload folder


@pytest.fixture
def upload_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FTPS_UPLOAD_DIR", str(tmp_path))
    (tmp_path / "rejected").mkdir()
    return tmp_path


def rejected(folder, name, project):
    path = folder / "rejected" / name
    path.write_bytes(b"x")
    return execute(
        """INSERT INTO rejections (filename, disk_path, source_path, reason, project_id)
           VALUES (:n, :d, :s, 'no_gps', :p) RETURNING id""",
        n=name, d=str(path), s=f"CAM/{name}", p=project,
    )


async def test_rejected_files_are_a_line_per_project(session, boss, upload_folder):
    project = make_project("Griend")
    ours, nobodys = rejected(upload_folder, "a.jpg", project), rejected(upload_folder, "b.jpg", None)
    again = rejected(upload_folder, "c.jpg", project)

    await ingestion_monitoring.delete_rejected_files(BulkActionRequest(ids=[ours, nobodys]), boss, session)
    await ingestion_monitoring.reprocess_rejected_files(BulkActionRequest(ids=[again]), boss, session)

    assert [(line["action"], line["project_name"], line["target_label"]) for line in lines()] == [
        ("server.rejected_delete", "Griend", "a.jpg"),
        ("server.rejected_delete", None, "b.jpg"),
        ("server.rejected_reprocess", "Griend", "c.jpg"),
    ]
    assert (upload_folder / "CAM" / "c.jpg").exists()


async def test_a_file_deleted_from_the_upload_folder(session, boss, upload_folder):
    (upload_folder / "CAM").mkdir()
    (upload_folder / "CAM" / "stuck.jpg").write_bytes(b"x")

    await ingestion_monitoring.delete_upload_file(DeleteUploadFileRequest(filepath="CAM/stuck.jpg"), boss, session)

    assert logged() == [("server.upload_file_delete", "CAM/stuck.jpg")]
    assert lines()[0]["project_id"] is None


# Documents, pictures and the label list


async def test_a_document_added_and_deleted(session, boss, monkeypatch):
    monkeypatch.setattr(project_documents, "StorageClient", lambda: MagicMock())
    project = make_project()

    await project_documents.upload_document(project, upload("plan.pdf"), None, boss, session)
    await project_documents.delete_document(project, scalar("SELECT id FROM project_documents"), boss, session)

    assert logged() == [("project.document_add", "plan.pdf"), ("project.document_delete", "plan.pdf")]


async def test_the_project_image_and_a_reference_photo(session, boss, monkeypatch):
    for module in (project_images, camera_reference_images):
        monkeypatch.setattr(module, "save_uploaded_image", lambda file, folder, name: (f"{name}.jpg", f"{name}_t.jpg"))
        monkeypatch.setattr(module, "delete_uploaded_images", lambda folder, *names: None)
    project = make_project()
    camera = make_camera("CAM-1", project)

    await project_images.upload_project_image(project, upload("cover.jpg"), session, boss)
    await project_images.delete_project_image(project, session, boss)
    await camera_reference_images.upload_camera_reference_image(camera, upload("view.jpg"), session, boss)
    await camera_reference_images.delete_camera_reference_image(camera, session, boss)

    assert logged() == [
        ("project.image_add", "cover.jpg"),
        ("project.image_delete", None),
        ("camera.reference_add", "CAM-1"),
        ("camera.reference_delete", "CAM-1"),
    ]


async def test_a_new_label_list_names_what_came_and_went(session, boss, monkeypatch):
    async def no_emails(*args):
        pass

    monkeypatch.setattr(project_taxonomy, "send_label_change_emails", no_emails)
    project = make_project()
    execute("INSERT INTO taxonomy_mapping (project_id, latin, common) VALUES (:p, 'aves', 'bird')", p=project)

    await project_taxonomy.upload_project_taxonomy(
        project, upload("labels.csv", b"latin,common\nvulpes vulpes,fox\n"), True, session, boss)

    [line] = lines()
    assert (line["action"], line["target_label"]) == ("project.taxonomy", "labels.csv")
    assert line["details"] == {
        "labels": 1, "labels_added": ["fox"], "labels_removed": ["bird"], "photos_relabelled": 0,
    }


# Telegram


async def test_the_telegram_bot_set_up_and_removed(session, boss, monkeypatch):
    class Telegram:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, timeout):
            return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": {"username": "AddaxBot"}})

    monkeypatch.setattr(admin.httpx, "AsyncClient", Telegram)

    await admin.configure_telegram(
        TelegramConfigureRequest(bot_token="123:secret-token", bot_username="AddaxBot"), session, boss)
    await admin.unconfigure_telegram(session, boss)

    assert logged() == [("server.telegram_set", "AddaxBot"), ("server.telegram_remove", "AddaxBot")]
    assert "secret-token" not in str(lines())


# Joining


async def test_accepting_an_invitation_is_a_line_of_the_project(session, boss):
    project = make_project("Griend")
    execute(
        """INSERT INTO user_invitations (email, invited_by_user_id, project_id, role, token, used)
           VALUES ('new@example.org', :by, :p, 'project-viewer', 'the-token', false)""",
        by=boss.id, p=project,
    )
    body = UserCreate.model_validate(
        {"email": "new@example.org", "password": "x" * MIN_PASSWORD_LENGTH, "token": "the-token"})

    # A stand-in hasher, as in tests/api/test_register_language.py.
    hasher = SimpleNamespace(hash=lambda password: "hashed")
    await UserManager(SQLAlchemyUserDatabase(session, User), hasher).create(
        body, safe=True, request=SimpleNamespace(state=SimpleNamespace(db=session)))

    [line] = lines()
    assert (line["action"], line["actor_label"], line["target_label"]) == ("member.join", "new@example.org", "new@example.org")
    assert (line["project_name"], line["details"]) == ("Griend", {"role": "project-viewer"})
