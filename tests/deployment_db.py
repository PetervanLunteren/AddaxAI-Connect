"""
Shared helpers for the database tests in tests/db_ingestion and tests/db_api.

These tests run the deployment code (shared/deployment_rebuild.py and the
routes that write statements) against a real PostGIS, because the rules live
in SQL as much as in Python. Run them with scripts/test-db.sh, which starts a
throwaway database. CI runs them in the db job of .github/workflows/tests.yml.

use_test_database() must run before anything imports shared.database: it
points DATABASE_URL at the throwaway database, and refuses any other, because
every test empties the tables.
"""
import hashlib
import inspect
import math
import os
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

import pytest

TEST_DATABASE_NAME = "deployment_tests"


def use_test_database() -> None:
    url = os.environ.get("DEPLOYMENT_TEST_DATABASE_URL", "")
    if not url.rsplit("/", 1)[-1] == TEST_DATABASE_NAME:
        raise RuntimeError(
            "These tests need the throwaway database. Run them with scripts/test-db.sh "
            f"(DEPLOYMENT_TEST_DATABASE_URL must end in /{TEST_DATABASE_NAME}, got {url!r})."
        )
    os.environ["DATABASE_URL"] = url


use_test_database()

from sqlalchemy import text  # noqa: E402
from shared.database import engine  # noqa: E402


@pytest.fixture(autouse=True)
def empty_tables():
    """Every test starts from an empty project space. CASCADE takes every
    table that points at these (deployments, statements, images, health
    reports, memberships). The activity log points at nothing, so it is
    named. server_settings stays, as the migrations made it."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE projects, cameras, users, sites, activity_events RESTART IDENTITY CASCADE"))
    yield


# A quiet spot on Griend in the Wadden Sea.
HOME = (53.2600, 5.1800)
DAY = date(2026, 3, 1)


def offset(point: tuple[float, float], east_m: float = 0.0, north_m: float = 0.0) -> tuple[float, float]:
    """A point east_m east and north_m north of point. Good to well under a
    metre at these distances, which is all the 250 m rule needs."""
    lat, lon = point
    return (
        lat + north_m / 111_320.0,
        lon + east_m / (111_320.0 * math.cos(math.radians(lat))),
    )


def at(day: int, hour: int = 12, second: int = 0) -> datetime:
    """Camera clock time on day `day` of March 2026."""
    return datetime(2026, 3, day, hour, 0, second)


def day(n: int) -> date:
    """Day n of March 2026, the day `at(n)` falls on."""
    return DAY + timedelta(days=n - 1)


def rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return list(conn.execute(text(sql), params).mappings())


def scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def execute(sql: str, **params):
    with engine.begin() as conn:
        result = conn.execute(text(sql), params)
        return result.scalar() if result.returns_rows else None


def make_project(name: str = "Griend", model: str = "SPECIESNET-v4-0-1-A-v1") -> int:
    return execute(
        "INSERT INTO projects (name, classification_model) VALUES (:n, :m) RETURNING id",
        n=name, m=model,
    )


def make_camera(device_id: str, project_id: Optional[int], placeholder: bool = False) -> int:
    return execute(
        "INSERT INTO cameras (device_id, project_id, is_placeholder) VALUES (:d, :p, :ph) RETURNING id",
        d=device_id, p=project_id, ph=placeholder,
    )


def make_user(email: str = "admin@example.org") -> int:
    return execute(
        """INSERT INTO users (email, hashed_password, is_active, is_superuser, is_verified)
           VALUES (:e, 'x', true, true, true) RETURNING id""",
        e=email,
    )


def make_member(project_id: int, role: str = "project-viewer", site_ids: Optional[list] = None,
                email: str = "member@example.org") -> int:
    """A user who is not a server admin, with one membership."""
    user = execute(
        """INSERT INTO users (email, hashed_password, is_active, is_superuser, is_verified)
           VALUES (:e, 'x', true, false, true) RETURNING id""",
        e=email,
    )
    execute(
        """INSERT INTO project_memberships (user_id, project_id, role, site_ids)
           VALUES (:u, :p, :r, CAST(:s AS json))""",
        u=user, p=project_id, r=role, s=None if site_ids is None else json.dumps(site_ids),
    )
    return user


def make_task(camera_id: int, assigned_to: Optional[int] = None, due: Optional[date] = None) -> int:
    return execute(
        """INSERT INTO camera_service_tasks (camera_id, action_types, due_date, assigned_to_user_id)
           VALUES (:c, CAST('["battery_change"]' AS json), :d, :a) RETURNING id""",
        c=camera_id, d=due, a=assigned_to,
    )


def set_health(camera_id: int, battery: Optional[float] = None, sd: Optional[float] = None) -> None:
    """The camera's last health report, as ingestion keeps it in its config."""
    report = {"battery_percentage": battery, "sd_utilization_percentage": sd}
    execute("UPDATE cameras SET config = CAST(:c AS json) WHERE id = :i",
            c=json.dumps({"last_health_report": report}), i=camera_id)


def make_api_key(project_id: Optional[int], key: str = "aac_test", scopes: tuple = ("cameras:read",),
                 expires_in_days: Optional[float] = None) -> int:
    """An API key of a project, or of the server when project_id is None,
    stored as the API stores it: a SHA-256 of `key`."""
    return execute(
        """INSERT INTO api_keys (project_id, name, key_hash, key_hint, scopes, expires_at)
           VALUES (:p, :n, :h, :hint, CAST(:s AS json),
                   CASE WHEN CAST(:d AS float) IS NULL THEN NULL
                        ELSE now() + make_interval(secs => CAST(:d AS float) * 86400) END)
           RETURNING id""",
        p=project_id, n=key, h=hashlib.sha256(key.encode()).hexdigest(), hint=key[-4:],
        s=json.dumps(list(scopes)), d=expires_in_days,
    )


def make_rejection(camera_id: Optional[int], project_id: Optional[int], days_ago: float = 0) -> int:
    return execute(
        """INSERT INTO rejections (filename, disk_path, reason, camera_id, project_id, rejected_at)
           VALUES ('x.jpg', 'x', 'no_gps', :c, :p, now() - make_interval(secs => :s)) RETURNING id""",
        c=camera_id, p=project_id, s=days_ago * 86400,
    )


def make_site(project_id: int, name: str, point: tuple[float, float]) -> int:
    return execute(
        """INSERT INTO sites (uuid, project_id, name, location)
           VALUES (:u, :p, :n, ST_GeogFromText(:wkt)) RETURNING id""",
        u=str(uuid.uuid4()), p=project_id, n=name, wkt=f"POINT({point[1]} {point[0]})",
    )


def make_deployment(
    camera_id: int, number: int, site_id: Optional[int], start: date,
    end: Optional[date], point: tuple[float, float], site_source: str = "auto",
) -> int:
    return execute(
        """INSERT INTO deployments
             (camera_id, deployment_number, site_id, site_source,
              start_at, end_at, start_date, end_date, location)
           VALUES (:c, :n, :s, :src, CAST(:start AS timestamp),
                   CAST(CAST(:end AS date) + 1 AS timestamp), :start, :end, ST_GeogFromText(:wkt))
           RETURNING id""",
        c=camera_id, n=number, s=site_id, src=site_source, start=start, end=end,
        wkt=f"POINT({point[1]} {point[0]})",
    )


def make_statement(camera_id: int, site_id: int, from_at: datetime,
                   until_at: Optional[datetime] = None, source: str = "person",
                   fixed_until_at: Optional[datetime] = None) -> int:
    return execute(
        """INSERT INTO deployment_statements (camera_id, site_id, from_at, until_at, fixed_until_at, source)
           VALUES (:c, :s, :f, :u, :fx, :src) RETURNING id""",
        c=camera_id, s=site_id, f=from_at, u=until_at, fx=fixed_until_at, src=source,
    )


def make_image(camera_id: int, deployment_id: Optional[int], captured_at: datetime,
               gps: Optional[tuple[float, float]] = None) -> str:
    image_uuid = str(uuid.uuid4())
    execute(
        """INSERT INTO images (uuid, filename, camera_id, captured_at, storage_path, status,
                               deployment_id, gps_lat, gps_lon)
           VALUES (:u, 'x.jpg', :c, :t, 'x', 'classified', :d, :lat, :lon)""",
        u=image_uuid, c=camera_id, t=captured_at, d=deployment_id,
        lat=gps[0] if gps else None, lon=gps[1] if gps else None,
    )
    return image_uuid


def make_observation(image_uuid: str, user_id: int, species: str = "fox", count: int = 1) -> None:
    """Person user_id checked the photo and saw `count` animals. Verified
    photos count from their observations in every statistic, so no
    detections or classifications are needed."""
    execute("UPDATE images SET is_verified = true WHERE uuid = :u", u=image_uuid)
    execute(
        """INSERT INTO human_observations (image_id, species, count, created_by_user_id)
           SELECT id, :s, :n, :by FROM images WHERE uuid = :u""",
        s=species, n=count, by=user_id, u=image_uuid,
    )


def make_detection(image_uuid: str, category: str = "animal", confidence: float = 0.9,
                   species: Optional[str] = None, species_confidence: float = 0.9) -> None:
    """The AI found a box on the photo. An animal box gets a species when
    one is given; person and vehicle boxes have none."""
    detection_id = execute(
        """INSERT INTO detections (image_id, category, bbox, confidence)
           SELECT id, :c, '{}', :conf FROM images WHERE uuid = :u RETURNING id""",
        c=category, conf=confidence, u=image_uuid,
    )
    if species:
        execute(
            "INSERT INTO classifications (detection_id, species, confidence) VALUES (:d, :s, :c)",
            d=detection_id, s=species, c=species_confidence,
        )


def hide(image_uuid: str) -> None:
    """A project admin hid the photo in Curation."""
    execute("UPDATE images SET is_hidden = true WHERE uuid = :u", u=image_uuid)


def call_route(route, **given):
    """Call a route function directly. FastAPI fills each parameter that is
    left out from its Query default; here that is done by hand, so a test
    passes only what it is about."""
    defaults = {
        name: getattr(param.default, "default", param.default)
        for name, param in inspect.signature(route).parameters.items()
    }
    return route(**{**defaults, **given})


def deployments(camera_id: int) -> list:
    """The camera's deployments in time order, with the pin as lat and lon.
    Numbers are given once and never reshuffled, so after an old SD card
    they do not follow time."""
    return rows(
        """SELECT id, deployment_number AS number, site_id, site_source,
                  start_at, end_at, start_date, end_date, gps_reading_count AS readings,
                  ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon
           FROM deployments WHERE camera_id = :c ORDER BY start_at, deployment_number""",
        c=camera_id,
    )


def sites(project_id: int) -> list:
    return rows(
        """SELECT id, name, ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon
           FROM sites WHERE project_id = :p ORDER BY id""",
        p=project_id,
    )


def site(site_id: int):
    found = rows(
        """SELECT id, name, ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon
           FROM sites WHERE id = :s""",
        s=site_id,
    )
    return found[0] if found else None


def rebuild(camera_id: int) -> None:
    """Rebuild the camera's deployments, as ingestion does after a photo."""
    from shared.database import get_db_session
    from shared.deployment_rebuild import rebuild_camera
    with get_db_session() as session:
        rebuild_camera(session, camera_id)


def history(camera_id: int, photos: list) -> list[str]:
    """Photos as (gps, taken) pairs, then the rebuild, as live ingestion
    leaves them. Returns the photos' uuids."""
    uuids = [make_image(camera_id, None, taken, gps) for gps, taken in photos]
    rebuild(camera_id)
    return uuids


def image_deployment(image_uuid: str) -> Optional[int]:
    return scalar("SELECT deployment_id FROM images WHERE uuid = :u", u=image_uuid)


def camera_config(camera_id: int) -> dict:
    return scalar("SELECT config FROM cameras WHERE id = :c", c=camera_id) or {}


def close(a: float, b: float, metres: float = 0.5) -> bool:
    """Two latitudes or longitudes within about `metres` of each other."""
    return abs(a - b) < metres / 111_320.0
