"""
The bulk worker only runs a job that waits for it.

With up to 50 jobs per project in the worker's queue, two cases are normal:

- A job stopped while it waited still has its message in the queue. When
  the worker gets to it, it stays stopped.
- After a restart the worker publishes a message for every job still in
  'processing', also for jobs that still have theirs. The second message
  finds nothing staged and must leave the finished job's totals alone.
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
