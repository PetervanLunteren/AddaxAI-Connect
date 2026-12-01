"""
The bulk worker only runs a job that waits for it.

With up to 50 jobs per project in the worker's queue, these cases are normal:

- A job stopped while it waited still has its message in the queue. When
  the worker gets to it, it stays stopped.
- After a restart the worker publishes a message for every job still in
  'processing', also for jobs that still have theirs. The second message
  finds nothing staged and must leave the finished job's totals alone.
- A restart also finds every job that only waits for its analysis. Its
  total is the photos it created, analysed or not.
"""
import importlib.util
import json
import os
import uuid

import pytest

from deployment_db import execute, make_camera, make_project, make_user, rows

WORKER = os.path.join(os.path.dirname(__file__), "..", "..", "services", "bulk-upload", "worker.py")


@pytest.fixture
def worker(monkeypatch):
    """The bulk worker with an empty staging bucket, so no MinIO or Redis is needed."""
    spec = importlib.util.spec_from_file_location("bulk_worker", WORKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class EmptyStorage:
        def list_objects(self, bucket, prefix):
            return []

    monkeypatch.setattr(module, "StorageClient", EmptyStorage)
    return module


def make_job(status: str, manifest: dict) -> str:
    project_id = make_project()
    camera_id = make_camera("cam-1", project_id)
    job_uuid = str(uuid.uuid4())
    execute(
        """INSERT INTO bulk_upload_jobs
             (uuid, project_id, number, created_by_user_id, camera_id, original_filename,
              staged_object_key, status, total_files, skipped_files, manifest)
           VALUES (:u, :p, 1, :usr, :c, 'card', 'staging/', :s, 30, 4, CAST(:m AS json))
           RETURNING id""",
        u=job_uuid, p=project_id, usr=make_user(), c=camera_id, s=status, m=json.dumps(manifest),
    )
    return job_uuid


def job_row(job_uuid: str):
    return rows(
        """SELECT status, total_files, skipped_files, process_started_at, manifest
           FROM bulk_upload_jobs WHERE uuid = :u""",
        u=job_uuid,
    )[0]


def test_a_job_stopped_while_it_waited_stays_stopped(worker):
    job_uuid = make_job("cancelled", {})

    worker.dispatch({"job_uuid": job_uuid})

    job = job_row(job_uuid)
    assert job.status == "cancelled"
    assert job.process_started_at is None


def test_a_second_message_for_a_finished_job_changes_nothing(worker):
    summary = {"queued_for_pipeline": 26, "duplicates": 4, "other_skipped": 0, "skip_reasons": {}}
    job_uuid = make_job("processing", {"process_summary": summary, "file_log": [{"filename": "a.jpg"}]})

    worker.dispatch({"job_uuid": job_uuid})

    job = job_row(job_uuid)
    assert job.status == "processing"
    assert (job.total_files, job.skipped_files) == (30, 4)
    assert job.process_started_at is None
    assert job.manifest["process_summary"] == summary
    assert job.manifest["file_log"] == [{"filename": "a.jpg"}]


def add_photos(job_uuid: str, status: str, count: int) -> None:
    for _ in range(count):
        execute(
            """INSERT INTO images
                 (uuid, filename, camera_id, captured_at, storage_path, status, bulk_upload_job_id)
               SELECT :u, 'x.jpg', camera_id, '2026-03-01 12:00', 'x', :s, id
               FROM bulk_upload_jobs WHERE uuid = :j""",
            u=str(uuid.uuid4()), s=status, j=job_uuid,
        )


def test_a_restart_keeps_the_total_of_a_job_that_waits_for_its_analysis(worker):
    # All 26 photos were handed to the pipeline, 10 are analysed. Counting
    # the analysed ones alone set the total to 14 and closed the job early.
    job_uuid = make_job("processing", {})
    add_photos(job_uuid, "classified", 9)
    add_photos(job_uuid, "failed", 1)
    add_photos(job_uuid, "pending", 16)

    worker._recover_stuck_jobs()

    job = job_row(job_uuid)
    assert job.status == "processing"
    assert (job.total_files, job.skipped_files) == (30, 4)


def test_a_restart_before_any_photo_is_analysed_does_not_empty_the_job(worker):
    job_uuid = make_job("processing", {})
    add_photos(job_uuid, "pending", 26)

    worker._recover_stuck_jobs()

    assert job_row(job_uuid).total_files == 30
