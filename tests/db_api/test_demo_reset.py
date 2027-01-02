"""The nightly reset of a demo server (scripts/populate_demo_data.py).

It empties the whole server and builds the demo projects again. Against a
real database, because the wipe is one TRUNCATE over every table and the
projects are written with SQL.
"""
import io
import json
import os
import sys
from dataclasses import replace
from random import Random
from types import SimpleNamespace

import pytest
from PIL import Image
from sqlalchemy.orm import Session

from deployment_db import execute, make_api_key, make_camera, make_project, make_user, rows, scalar

SCRIPTS = os.path.join(os.path.dirname(__file__), "..", "..", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import populate_demo_data as demo  # noqa: E402
from demo_projects import DEMO_PROJECTS, EMPTY_SCENE  # noqa: E402
from shared.classification_models import CLASSIFICATION_MODELS, SPECIESNET  # noqa: E402
from shared.database import engine  # noqa: E402
from shared.camera_status import LOW_BATTERY_PERCENT, SD_NEARLY_FULL_PERCENT  # noqa: E402
from shared.storage import BUCKET_RAW_IMAGES  # noqa: E402
from utils.activity import ACTIONS  # noqa: E402


class FakeStorage:
    """The calls the script makes, on a dict."""

    def __init__(self):
        self.objects: dict = {}

    def upload_fileobj(self, file_obj, bucket, object_name):
        self.objects[(bucket, object_name)] = file_obj.read()

    def download_fileobj(self, bucket, object_name):
        return self.objects[(bucket, object_name)]

    def list_objects(self, bucket, prefix=None):
        return [name for b, name in self.objects if b == bucket and name.startswith(prefix or "")]

    def delete_object_versions(self, bucket, object_name):
        del self.objects[(bucket, object_name)]


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), "green").save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture
def server(tmp_path, monkeypatch):
    """A demo server: settings, storage and the three folders, all made up.
    server_settings is put back afterwards, the other tests count on its row."""
    settings_row = rows("SELECT timezone FROM server_settings")
    flushed = []
    monkeypatch.setattr(demo.redis, "from_url", lambda url: SimpleNamespace(flushdb=lambda: flushed.append(url)))
    monkeypatch.setattr(demo, "PROJECT_IMAGES_DIR", str(tmp_path / "covers"))
    monkeypatch.setattr(demo, "REFERENCE_IMAGES_DIR", str(tmp_path / "references"))
    (tmp_path / "uploads").mkdir()
    yield SimpleNamespace(
        settings=SimpleNamespace(demo_mode=True, redis_url="redis://made-up", ftps_upload_dir=str(tmp_path / "uploads")),
        storage=FakeStorage(),
        uploads=tmp_path / "uploads",
        covers=tmp_path / "covers",
        flushed=flushed,
    )
    execute("TRUNCATE server_settings")
    for row in settings_row:
        execute("INSERT INTO server_settings (timezone) VALUES (:tz)", tz=row.timezone)


def small(p):
    """A spec at a size that runs in a second."""
    return replace(p, cameras=8, days=90)


def photos_of(server, p) -> dict:
    """What seed_photos returns, without fetching anything: per label a photo
    of one animal, and a photo of two for a species that is seen together."""
    one, two = [0.1, 0.2, 0.3, 0.4], [0.5, 0.2, 0.3, 0.4]
    result = {}
    for label in p.photos:
        path = f"{demo.SEED_PREFIX}{p.key}/{label}_1.jpg"
        server.storage.objects[(BUCKET_RAW_IMAGES, path)] = jpeg()
        photo = {"width": 64, "height": 48, "storage_path": path, "thumbnail_path": path}
        result[label] = [{**photo, "boxes": [one]}]
        if p.species.get(label, {}).get("group"):
            result[label].append({**photo, "boxes": [one, two]})
    result[EMPTY_SCENE] = [{**result[EMPTY_SCENE][0], "boxes": []}]
    return result


def test_the_rows_are_made_without_the_database():
    """The reset builds every project before it empties the server, so a
    mistake in a project stops it while yesterday's data is still there.
    That only holds while building needs no database and no stored file."""
    p = small(DEMO_PROJECTS[0])
    fake = SimpleNamespace(storage=SimpleNamespace(objects={}))
    built = demo.build_project(p, photos_of(fake, p), Random(1))
    assert len(built["images"]) > 100
    # A person is an address until the insert gives it an id.
    assert {im["verified_by"] for im in built["images"] if im["is_verified"]} <= set(demo.member_emails(p))


def test_it_refuses_a_server_that_is_no_demo(server):
    project = make_project()
    server.settings.demo_mode = False
    with pytest.raises(SystemExit):
        demo.wipe_everything(engine, server.storage, server.settings)
    assert scalar("SELECT count(*) FROM projects WHERE id = :id", id=project) == 1
    assert server.flushed == []


def test_nothing_a_visitor_made_is_left(server):
    project = make_project("A visitor's project")
    make_camera("VISITOR1", project)
    make_user("visitor@example.org")
    make_api_key(project)
    server.storage.objects[(BUCKET_RAW_IMAGES, "VISITOR1/2027/photo.jpg")] = b"theirs"
    server.storage.objects[(BUCKET_RAW_IMAGES, f"{demo.SEED_PREFIX}nl/fox_1.jpg")] = b"ours"
    (server.uploads / "rejected").mkdir()
    (server.uploads / "rejected" / "broken.jpg").write_bytes(b"x")
    (server.uploads / "waiting.jpg").write_bytes(b"x")

    demo.wipe_everything(engine, server.storage, server.settings)

    for table in ("projects", "cameras", "users", "api_keys", "server_settings"):
        assert scalar(f"SELECT count(*) FROM {table}") == 0, table
    assert list(server.storage.objects) == [(BUCKET_RAW_IMAGES, f"{demo.SEED_PREFIX}nl/fox_1.jpg")]
    assert list(server.uploads.iterdir()) == []
    assert server.flushed == ["redis://made-up"]


def test_the_wipe_covers_every_table():
    """The list comes from the models. A table the models do not know would
    keep its rows, so the database must hold no other table."""
    known = {table.name for table in demo.Base.metadata.sorted_tables}
    in_database = {
        row.tablename for row in rows(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    }
    assert in_database - known == {"alembic_version", "spatial_ref_sys"}


@pytest.mark.parametrize("spec", DEMO_PROJECTS, ids=lambda p: p.key)
def test_a_project_is_built_whole(server, spec):
    p = small(spec)
    demo.wipe_everything(engine, server.storage, server.settings)
    with Session(engine) as session:
        demo.insert_server_settings(session)
        admin = demo.insert_user(session, demo.SEED_ADMIN_EMAIL, superuser=True)
        visitor = demo.insert_user(session, demo.DEMO_VISITOR_EMAIL)
        photos = photos_of(server, p)
        built = demo.build_project(p, photos, Random(1))
        demo.insert_project_rows(session, server.storage, p, built, photos, visitor, admin)

    project = rows("SELECT id, name, classification_model, image_path FROM projects")
    assert [(r.name, r.classification_model) for r in project] == [(p.name, p.model)]
    project_id = project[0].id
    assert (server.covers / project[0].image_path).is_file()

    assert scalar("SELECT count(*) FROM cameras WHERE project_id = :p", p=project_id) == p.cameras
    assert scalar("SELECT count(*) FROM images") == len(built["images"]) > 100
    assert scalar("SELECT count(*) FROM images WHERE deployment_id IS NULL") == 0
    # The SD card upload holds photos the camera has, of one camera.
    assert scalar("SELECT count(DISTINCT camera_id) FROM images WHERE origin = 'bulk'") == 1
    # The data runs up to now and not past it.
    assert scalar("SELECT max(captured_at) > :now - interval '2 days' FROM images", now=demo.NOW)
    assert scalar("SELECT count(*) FROM images WHERE captured_at > :now", now=demo.NOW) == 0
    assert scalar("SELECT count(*) FROM camera_health_reports WHERE reported_at > :now", now=demo.NOW) == 0

    # Every label on a photo is one of the project's own.
    seen = {r.species for r in rows("SELECT DISTINCT species FROM classifications")}
    assert seen and seen <= set(p.species)
    # A photo without an animal shows an empty scene, never an animal.
    empty_scene = {photo_path for photo_path in [f"{demo.SEED_PREFIX}{p.key}/{EMPTY_SCENE}_1.jpg"]}
    without_animal = rows("""
        SELECT DISTINCT i.storage_path FROM images i
        WHERE NOT EXISTS (SELECT 1 FROM detections d WHERE d.image_id = i.id AND d.category = 'animal')
    """)
    assert {r.storage_path for r in without_animal} == empty_scene

    # The visitor runs the project, next to the made-up members with access.
    roles = rows("""
        SELECT u.email, m.role FROM project_memberships m JOIN users u ON u.id = m.user_id
        WHERE m.project_id = :p
    """, p=project_id)
    assert (demo.DEMO_VISITOR_EMAIL, "project-admin") in {(r.email, r.role) for r in roles}
    assert all(r.email.endswith("@" + demo.MEMBER_DOMAIN) for r in roles if r.email != demo.DEMO_VISITOR_EMAIL)
    assert scalar("SELECT count(*) FROM images WHERE is_verified") == scalar(
        "SELECT count(DISTINCT image_id) FROM human_observations h JOIN images i ON i.id = h.image_id WHERE i.is_verified"
    )

    # The figures the charts are made of. A camera counts to its last photo,
    # so every deployment with photos must know when that was.
    assert scalar("""
        SELECT count(*) FROM deployments d
        WHERE last_photo_at IS NULL AND EXISTS (SELECT 1 FROM images i WHERE i.deployment_id = d.id)
    """) == 0
    # A verified photo counts as many animals as it has boxes, or the
    # performance page shows animals the model missed.
    assert scalar("""
        SELECT count(*) FROM human_observations h JOIN images i ON i.id = h.image_id
        WHERE i.is_verified AND h.count <> (
            SELECT count(*) FROM detections d WHERE d.image_id = i.id AND d.category = 'animal'
        )
    """) == 0
    # No species is at every site: each site has its own set.
    per_site = rows("""
        SELECT d.site_id, count(DISTINCT c.species) AS species FROM classifications c
        JOIN detections det ON det.id = c.detection_id JOIN images i ON i.id = det.image_id
        JOIN deployments d ON d.id = i.deployment_id GROUP BY d.site_id
    """)
    assert min(r.species for r in per_site) < len(p.species)

    # The Cameras page has something to show: two cameras that went silent
    # (a third can be in a gap by chance), one with a low battery and one
    # with a nearly full card.
    assert scalar("""
        SELECT count(*) FROM cameras c WHERE c.status = 'active' AND :now - interval '7 days' > (
            SELECT max(captured_at) FROM images i WHERE i.camera_id = c.id
        )
    """, now=demo.NOW) >= 2
    assert scalar("SELECT count(*) FROM cameras WHERE battery_percent < :limit", limit=LOW_BATTERY_PERCENT) == 1
    assert scalar(
        "SELECT count(*) FROM cameras WHERE (config->'last_health_report'->>'sd_utilization_percentage')::float > :limit",
        limit=SD_NEARLY_FULL_PERCENT,
    ) == 1

    # The visitor's own alerts and report, and the species of the area.
    assert scalar("SELECT count(*) FROM detection_alert_rules WHERE created_by_user_id = :v", v=visitor) == len(p.alerts)
    assert scalar("SELECT count(*) FROM scheduled_report_rules WHERE created_by_user_id = :v", v=visitor) == 1
    assert scalar("SELECT included_species::text FROM projects WHERE id = :p", p=project_id) == (
        json.dumps(p.included_species) if p.included_species else None
    )

    # Service work and a log that only holds actions the app knows.
    assert scalar("SELECT count(*) FROM camera_maintenance_events") == len(p.visits)
    assert scalar("SELECT count(*) FROM camera_service_tasks") == len(p.tasks)
    assert scalar("SELECT count(*) FROM camera_service_tasks WHERE assigned_to_user_id = :v", v=visitor) > 0
    logged = {r.action for r in rows("SELECT DISTINCT action FROM activity_events WHERE project_id = :p", p=project_id)}
    assert {"verification.save", "photo.hide", "service.visits_add", "service.tasks_plan", "upload.finalize"} <= logged <= ACTIONS
    assert scalar("SELECT count(*) FROM images WHERE is_hidden") == scalar(
        "SELECT (details->>'count')::int FROM activity_events WHERE action = 'photo.hide'"
    )

    labels = scalar("SELECT count(*) FROM taxonomy_mapping WHERE project_id = :p", p=project_id)
    if CLASSIFICATION_MODELS[p.model].kind == SPECIESNET:
        assert labels == len(p.taxonomy)
    else:
        assert labels == 0
