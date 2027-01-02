#!/usr/bin/env python3
"""
Start a demo server fresh: empty it, then fill it with the demo projects.

The demo is a normal server that differs by its data. This script first
removes everything on it (every table, every stored file, the queues), then
builds the projects of scripts/demo_projects.py: sites, cameras, deployments,
images with detections and classifications, health reports and the rest.
The dates are built from today, so the data always looks current.

It refuses to run unless DEMO_MODE is true, because on any other server it
would destroy real data. Everything is fetched and built before the server is
emptied, so a run that fails early leaves yesterday's data in place.

Usage, on the server, through scripts/reset-demo.sh (which also stops and
starts the workers around it):
    docker compose exec -T api python /app/scripts/populate_demo_data.py
"""
import gc
import io
import json
import math
import os
import shutil
import sys
import urllib.request
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from random import Random
from zoneinfo import ZoneInfo

# Add shared module to path
sys.path.insert(0, str(Path(__file__).parent.parent / "shared"))
sys.path.insert(0, str(Path(__file__).parent.parent / "services" / "api"))
sys.path.insert(0, str(Path(__file__).parent))

import redis
from fastapi_users.password import PasswordHelper
from PIL import Image as PILImage, ImageDraw
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

import shared.models  # noqa: F401  (registers every table on Base)
from shared.classification_models import CLASSIFICATION_MODELS, SPECIESNET
from shared.config import get_settings
from shared.database import Base
from shared.taxonomy import normalize_taxon
from shared.storage import (
    BUCKET_BULK_UPLOAD_STAGING, BUCKET_CROPS, BUCKET_PROJECT_DOCUMENTS,
    BUCKET_PROJECT_IMAGES, BUCKET_RAW_IMAGES, BUCKET_THUMBNAILS, StorageClient,
)

from demo_projects import DEMO_PROJECTS, EMPTY_SCENE, DemoProject

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

RANDOM_SEED = 42

# Camera clocks are wall-clock local, stored naive and read under
# ServerSettings.timezone (see DEVELOPERS.md). A server has one timezone, so
# the projects on other continents are read in it too.
SERVER_TIMEZONE = "Europe/Amsterdam"

# The data ends now, on the camera clock: no photo or report is from later
# today. Each project starts `days` before today.
NOW = datetime.now(ZoneInfo(SERVER_TIMEZONE)).replace(tzinfo=None)
DATE_END = NOW.date()

# Detection category distribution (non-empty images)
DETECTION_RATES = {
    "animal": 0.92,
    "person": 0.03,
    "vehicle": 0.005,
    # remaining ~4.5% = empty (no detection)
}

# Seed photos are scaled down to this width. A camera trap photo of 5 MB adds
# nothing to a demo and makes every page slower.
PHOTO_MAX_WIDTH = 1280
THUMB_WIDTH, THUMB_HEIGHT = 300, 225

# Everything the seed stores sits under this prefix. The wipe keeps it, so the
# photos are downloaded once and not every night.
SEED_PREFIX = "demo/"

# Every bucket a visitor can fill. The wipe empties them, except SEED_PREFIX.
VISITOR_BUCKETS = (
    BUCKET_RAW_IMAGES, BUCKET_THUMBNAILS, BUCKET_CROPS, BUCKET_PROJECT_IMAGES,
    BUCKET_PROJECT_DOCUMENTS, BUCKET_BULK_UPLOAD_STAGING,
)

# Folders a visitor can fill, as the api container sees them: project covers
# and camera reference photos. The upload folder is the third, and comes from
# the settings, as ingestion reads it.
PROJECT_IMAGES_DIR = "/app/project-images"
REFERENCE_IMAGES_DIR = "/app/reference-images"

# The shared account behind "Log in as demo visitor" (services/api/auth/users.py)
# and a server admin that owns the seeded rows. Neither has a password anyone
# knows: the visitor comes in through the button, which needs none.
DEMO_VISITOR_EMAIL = "demo@email.com"
SEED_ADMIN_EMAIL = "admin@demo.addaxai.com"

# The made-up members of each project, the project admin first. They sit on a
# domain of our own, so no address can belong to a real person.
MEMBER_DOMAIN = "demo.addaxai.com"
MEMBER_ROLES = ["project-admin", "project-viewer", "project-viewer", "project-viewer"]

# Activity patterns: hour -> relative probability (0-23)
ACTIVITY_PATTERNS = {
    "crepuscular": [
        0.1, 0.1, 0.1, 0.15, 0.3, 0.7, 1.0, 0.9, 0.6, 0.3,
        0.2, 0.15, 0.15, 0.15, 0.2, 0.4, 0.8, 1.0, 0.8, 0.5,
        0.3, 0.15, 0.1, 0.1,
    ],
    "nocturnal": [
        0.8, 0.9, 1.0, 0.9, 0.7, 0.3, 0.1, 0.05, 0.05, 0.05,
        0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.1, 0.2, 0.3, 0.5,
        0.7, 0.9, 1.0, 0.9,
    ],
    "diurnal": [
        0.05, 0.05, 0.05, 0.05, 0.05, 0.1, 0.2, 0.5, 0.8, 1.0,
        1.0, 1.0, 1.0, 1.0, 0.9, 0.7, 0.4, 0.2, 0.1, 0.05,
        0.05, 0.05, 0.05, 0.05,
    ],
    "day_visitor": [
        0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.05, 0.2, 0.6,
        0.8, 1.0, 1.0, 1.0, 0.9, 0.7, 0.4, 0.1, 0.0, 0.0,
        0.0, 0.0, 0.0, 0.0,
    ],
    "all_hours": [
        0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.6, 0.7, 0.8, 0.8,
        0.8, 0.8, 0.8, 0.8, 0.8, 0.8, 0.7, 0.6, 0.6, 0.7,
        0.8, 0.7, 0.6, 0.5,
    ],
}
# How busy the cameras are over the year, so a trend shows seasons and is not
# a flat line.
SEASON_ACTIVITY = {"spring": 1.1, "summer": 1.3, "autumn": 1.0, "winter": 0.65}

# How often a species that is seen together gets a photo of a group.
GROUP_PHOTO_SHARE = {"small": 0.12, "large": 0.25}

# Confidence of a classification when the species gives no range of its own.
DEFAULT_CONFIDENCE = (0.55, 0.90)

# Camera make/model
CAMERA_MAKE = "Willfine"
CAMERA_MODEL = "4.0CG"

# Layout knobs.
P_MULTI_CAMERA_SITE = 0.18   # share of sites that host 2-3 cameras
P_CAMERA_RELOCATED = 0.10    # share of deployed cameras that moved once

# Share of animal images that get a human observation, a verification, a like,
# or a needs-review flag. Kept low so the demo looks worked-on, not fabricated.
OBSERVATION_RATE = 0.05
VERIFIED_RATE = 0.08
LIKED_RATE = 0.025
NEEDS_REVIEW_RATE = 0.02

# How often the human label differs from the model, for the species a project
# lists under `confusion`. Tuned so the performance page lands around 97%
# top-1, which reads as a real model rather than a suspiciously perfect one.
CONFUSION_RATE = 0.05

# Rejection reasons the Live feed and ingestion monitoring know about (see
# services/ingestion/main.py). Weighted toward the everyday setup mistakes.
REJECTION_REASONS = [
    ("missing_gps", "Image has no GPS fix yet (camera sent before first lock)."),
    ("missing_datetime", "EXIF has no DateTimeOriginal, cannot place on the timeline."),
    ("no_camera_exif", "File has no camera EXIF (Make/Model missing)."),
    ("unsupported_camera", "No camera profile matches this make/model."),
    ("missing_device_id", "EXIF carries no serial number to match a camera."),
    ("invalid_gps", "GPS reads (0, 0), dropped before the missing-GPS check."),
    ("file_size", "File is smaller than the minimum valid image size."),
    ("mime_type", "Upload is not a recognised image MIME type."),
]

# One finished bulk upload (SD-card import) per project: what it skipped.
BULK_UPLOAD_DUPLICATES = 22
BULK_UPLOAD_OTHER_SKIPPED = 6

# Password hashing. Uses the same helper the app authenticates with, so a
# hash written here verifies the same way a real signup does.
pwd_context = PasswordHelper()


def date_start(p: DemoProject) -> date:
    return DATE_END - timedelta(days=p.days - 1)


def member_emails(p: DemoProject) -> list:
    """The addresses of a project's made-up members, in the order of
    MEMBER_ROLES. While the data is built a person is an address; the insert
    turns it into the id the database gave."""
    names = ["john.doe", "jane.doe", "john.doe2", "jane.doe2"]
    return [f"{name}.{p.key}@{MEMBER_DOMAIN}" for name in names[:len(MEMBER_ROLES)]]


# ---------------------------------------------------------------------------
# Starting fresh
# ---------------------------------------------------------------------------

def refuse_unless_demo(settings) -> None:
    """The one check between this script and a real server's data."""
    if not settings.demo_mode:
        raise SystemExit(
            "Refusing to run: DEMO_MODE is not true. This script empties the "
            "whole server and is only for a demo server."
        )


def wipe_everything(engine, storage: StorageClient, settings) -> None:
    """Empty the server: every table, every stored file, the queues.

    One rule and no list of what a visitor may have touched. The tables come
    from the models, so a new table is covered the day it is added. Only the
    seed photos stay, which this script put there itself.
    """
    refuse_unless_demo(settings)

    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))

    for bucket in VISITOR_BUCKETS:
        for key in storage.list_objects(bucket):
            if not key.startswith(SEED_PREFIX):
                # Every version, because raw-images keeps the bytes of a
                # deleted object as an older version.
                storage.delete_object_versions(bucket, key)

    upload_dir = settings.ftps_upload_dir or "/uploads"
    for folder in (upload_dir, PROJECT_IMAGES_DIR, REFERENCE_IMAGES_DIR):
        if not os.path.isdir(folder):
            continue
        for entry in os.scandir(folder):
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path)
            else:
                os.remove(entry.path)

    # Queued images, heartbeats, login limits and loaded-model notes.
    redis.from_url(settings.redis_url).flushdb()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def pick_photo(p: DemoProject, species: str, photos: dict, rng: Random) -> dict:
    """One of the photos of a species. Mostly a photo of one animal, and now
    and then a photo of a group for the species that are seen together. The
    number of animals is the number of boxes the photo has: every box is
    around a real animal, none is made up."""
    single = [photo for photo in photos[species] if len(photo["boxes"]) == 1]
    groups = [photo for photo in photos[species] if len(photo["boxes"]) > 1]
    share = GROUP_PHOTO_SHARE.get(p.species[species].get("group"), 0)
    return rng.choice(groups if groups and rng.random() < share else single)


def pick_demographics(p: DemoProject, species: str, season: str, rng: Random):
    """Return (sex, life_stage, behavior) for a human observation.

    Rough field priors: young show up in spring and summer, and small animals
    are usually logged as an adult of unknown sex. Used only to make the
    demographic charts look believable.
    """
    group = p.species[species].get("group")

    if group:
        sex = rng.choices(["unknown", "male", "female"], weights=[2, 4, 4])[0]
    else:
        sex = rng.choices(["unknown", "male", "female"], weights=[6, 2, 2])[0]

    young_weight = 3 if season in ("spring", "summer") else 1
    life_stage = rng.choices(
        ["adult", "subadult", "juvenile", "unknown"],
        weights=[6, 2, young_weight, 1],
    )[0]

    nursing_weight = 2 if (life_stage == "juvenile" and group) else 0
    behavior = rng.choices(
        ["foraging", "traveling", "vigilance", "resting", "grooming",
         "drinking", "marking", "nursing"],
        weights=[6, 5, 3, 2, 1, 1, 1, nursing_weight],
    )[0]
    return sex, life_stage, behavior


def get_season(p: DemoProject, d: date) -> str:
    """The season of a date where the project is. South of the equator the
    year is half a year ahead."""
    month = (d.month + 5) % 12 + 1 if p.southern else d.month
    if month in (3, 4, 5):
        return "spring"
    elif month in (6, 7, 8):
        return "summer"
    elif month in (9, 10, 11):
        return "autumn"
    else:
        return "winter"


def point_in_polygon(x: float, y: float, polygon: list) -> bool:
    """Ray-casting point-in-polygon test. polygon is [(x, y), ...]."""
    n = len(polygon)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def bounds(p: DemoProject) -> tuple:
    """(lat_min, lat_max, lon_min, lon_max) of the project boundary."""
    lats = [lat for _, lat in p.boundary]
    lons = [lon for lon, _ in p.boundary]
    return min(lats), max(lats), min(lons), max(lons)


def camera_zone(p: DemoProject, lat: float, lon: float) -> set:
    """Zone tags for a position, from where it lies in the project area. The
    zones give the species a place they prefer, so the map is not even."""
    lat_min, lat_max, lon_min, lon_max = bounds(p)
    up = (lat - lat_min) / (lat_max - lat_min)       # 0 south, 1 north
    east = (lon - lon_min) / (lon_max - lon_min)     # 0 west, 1 east
    zones = {"everywhere"}
    if up > 0.65:
        zones.add("north")
    if up < 0.30 and east > 0.55:
        zones.add("south_east")
    if 0.30 <= up <= 0.65 and east < 0.40:
        zones.add("central_west")
    if up > 0.88 or up < 0.12 or east > 0.90 or east < 0.10:
        zones.add("edges")
    return zones


def zone_weight(species_zone: str, cam_zones: set) -> float:
    """Spatial weighting: cameras in preferred zone get 2.5x, others get 1x."""
    if species_zone == "everywhere":
        return 1.0
    if species_zone in cam_zones:
        return 2.5
    return 0.4


def sample_hour(activity_type: str, rng: Random) -> int:
    """Weighted random hour from activity pattern."""
    weights = ACTIVITY_PATTERNS[activity_type]
    return rng.choices(range(24), weights=weights, k=1)[0]


def scale_down(raw_bytes: bytes) -> bytes:
    """A photo as the demo stores it: at most PHOTO_MAX_WIDTH wide. Saving it
    again also drops the EXIF of the original, its GPS position included."""
    img = PILImage.open(io.BytesIO(raw_bytes)).convert("RGB")
    if img.width > PHOTO_MAX_WIDTH:
        height = round(img.height * PHOTO_MAX_WIDTH / img.width)
        img = img.resize((PHOTO_MAX_WIDTH, height), PILImage.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def generate_thumbnail(raw_bytes: bytes) -> bytes:
    """Resize image bytes to thumbnail dimensions."""
    img = PILImage.open(io.BytesIO(raw_bytes))
    img = img.resize((THUMB_WIDTH, THUMB_HEIGHT), PILImage.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=60)
    return buf.getvalue()


def make_text_pdf_bytes(title: str, lines: list) -> bytes:
    """Render a simple one-page A4 PDF with a title and text lines via Pillow.

    Pillow writes a real, valid PDF (an image-backed page), which avoids
    hand-rolling PDF structure and works without extra dependencies.
    """
    width, height = 1240, 1754  # A4 at ~150 DPI
    img = PILImage.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    y = 120
    draw.text((100, y), title, fill="black")
    y += 70
    for line in lines:
        draw.text((100, y), line, fill="black")
        y += 38
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    return buf.getvalue()


def demo_documents(p: DemoProject) -> list:
    """Build the example project documents (filename, content_type, description,
    bytes). Showcases the project documents feature with a mix of file types."""
    title = f"{p.name} - camera trap field protocol"
    field_protocol = (
        f"{title}\n{'=' * len(title)}\n\n"
        "1. Mount the camera at 80-100 cm, angled slightly down.\n"
        "2. Clear branches and tall grass from the field of view.\n"
        "3. Note the site name and compass position on the housing.\n"
        "4. Check the SIM and battery, confirm a test image arrives.\n"
        "5. Log the deployment date in the web interface.\n\n"
        "Maintenance every 6 weeks, sooner if the battery alert fires.\n"
    )
    camera_settings = (
        f"# {CAMERA_MAKE} {CAMERA_MODEL} reference settings\n"
        "mode = photo\n"
        "photo_burst = 3\n"
        "interval_seconds = 5\n"
        "sensitivity = high\n"
        "night_mode = balanced\n"
        "daily_report = 08:00\n"
        "ftp_upload = enabled\n"
    )
    species_csv = "common_name,of_interest\n" + "\n".join(
        f"{name.replace('_', ' ')},{'yes' if name in p.alert_species else 'no'}"
        for name in p.species
    ) + "\n"

    monitoring_pdf = make_text_pdf_bytes(
        f"Monitoring plan - {p.name}",
        [
            f"Cameras: {p.cameras}, spread over the area.",
            "Reporting: monthly battery digest, yearly biodiversity report.",
            "Species of interest: " + ", ".join(s.replace("_", " ") for s in p.alert_species) + ".",
            "",
            "This is an example document for the demo dataset.",
        ],
    )
    return [
        ("field-protocol.txt", "text/plain", "Field protocol for deploying and maintaining cameras", field_protocol.encode()),
        ("camera-settings.txt", "text/plain", f"Reference settings for the {CAMERA_MAKE} {CAMERA_MODEL}", camera_settings.encode()),
        ("species-list.csv", "text/csv", "Target species list for the project", species_csv.encode()),
        ("monitoring-plan.pdf", "application/pdf", "Monitoring plan", monitoring_pdf),
    ]


def seed_photos(storage: StorageClient, p: DemoProject) -> dict:
    """Make sure the photos of a project are in storage and describe them.

    Each photo is fetched from its source once, scaled down and kept under
    SEED_PREFIX, which the wipe leaves alone. A later run reads it from
    storage. A photo that cannot be fetched stops the run: this happens before
    the wipe, so the server keeps the data it has.

    Returns {label: [{width, height, storage_path, thumbnail_path, boxes}]},
    with the photos of an empty scene under EMPTY_SCENE. `boxes` holds one
    box per animal on the photo.
    """
    prefix = f"{SEED_PREFIX}{p.key}/"
    stored = set(storage.list_objects(BUCKET_RAW_IMAGES, prefix=prefix))
    result: dict = {}
    for label, photos in p.photos.items():
        result[label] = []
        for number, photo in enumerate(photos, start=1):
            storage_path = f"{prefix}{label}_{number}.jpg"
            thumbnail_path = f"{prefix}{label}_{number}_thumb.jpg"
            if storage_path in stored:
                raw_bytes = storage.download_fileobj(BUCKET_RAW_IMAGES, storage_path)
            else:
                request = urllib.request.Request(photo["url"], headers={"User-Agent": "AddaxAI-Connect-demo"})
                with urllib.request.urlopen(request, timeout=60) as resp:
                    raw_bytes = scale_down(resp.read())
                storage.upload_fileobj(io.BytesIO(raw_bytes), BUCKET_RAW_IMAGES, storage_path)
                storage.upload_fileobj(
                    io.BytesIO(generate_thumbnail(raw_bytes)), BUCKET_THUMBNAILS, thumbnail_path
                )
                print(f"      fetched {label} {number} ({len(raw_bytes) // 1024} KB)")
            width, height = PILImage.open(io.BytesIO(raw_bytes)).size
            result[label].append({
                "width": width,
                "height": height,
                "storage_path": storage_path,
                "thumbnail_path": thumbnail_path,
                "boxes": photo.get("boxes", []),
            })
    return result


# ---------------------------------------------------------------------------
# Data generation functions
# ---------------------------------------------------------------------------

def _habitat_for_zones(p: DemoProject, zones: set, rng: Random) -> str:
    """Pick a habitat label from a position's spatial zones."""
    specific = sorted(z for z in zones if z != "everywhere")
    zone = rng.choice(specific) if specific else "everywhere"
    return p.habitats[zone]


def species_present(p: DemoProject, zones: set, rng: Random) -> list:
    """The species that live at a site. A common one is everywhere, a rare
    one at some sites only, and each is always at the sites in the zone it
    prefers. Without this every species turns up at every site in the end,
    and occupancy is 100% for all of them."""
    return [
        label for label, cfg in p.species.items()
        if cfg["zone"] in zones - {"everywhere"} or rng.random() < 0.35 + 3 * cfg["weight"]
    ]


def _date_in_gaps(d: date, gaps: list) -> bool:
    """True if date d falls inside any (start, end) offline range."""
    return any(gs <= d <= ge for gs, ge in gaps)


def assign_camera_gaps(p: DemoProject, cameras: list, rng: Random) -> None:
    """Give about half the deployed cameras one or more offline periods, so the
    activity timeline shows realistic gaps: some of a few months, some a few
    weeks, some a few days. No images and no health reports land during a gap.
    Stored on each camera as `gaps`, a list of (start_date, end_date)."""
    for cam in cameras:
        cam["gaps"] = []
    deployed = [c for c in cameras if not c["never_deployed"]]
    span = p.days
    for cam in deployed:
        roll = rng.random()
        offsets = []  # (start_offset_days, length_days)
        if roll < 0.12:
            offsets.append((rng.randint(int(span * 0.2), int(span * 0.7)), rng.randint(60, 110)))
        elif roll < 0.30:
            offsets.append((rng.randint(int(span * 0.1), int(span * 0.85)), rng.randint(14, 35)))
        elif roll < 0.55:
            for _ in range(rng.choice([1, 2])):
                offsets.append((rng.randint(0, span - 12), rng.randint(3, 9)))
        for start_off, length in offsets:
            gs = date_start(p) + timedelta(days=start_off)
            ge = min(gs + timedelta(days=length - 1), DATE_END)
            cam["gaps"].append((gs, ge))
        # A silent camera sent nothing for more than CAMERA_SILENCE_DAYS
        # (shared/camera_status.py), which the app shows as inactive.
        if cam["silent"]:
            cam["gaps"].append((DATE_END - timedelta(days=rng.randint(10, 14)), DATE_END))


def assign_camera_showcase_fields(p: DemoProject, cameras: list, rng: Random) -> None:
    """Fill SIM expiry, reference-image species, custom fields and notes.

    Spreads SIM dates so one camera is already expired and two expire within
    two weeks (drives the SIM-expiry alert), and tags a handful of cameras with
    a reference photo and free-form custom fields. Two cameras went silent
    more than a week ago, one has a low battery and one a nearly full SD card,
    so the Cameras page and Needs attention show what those look like.
    """
    deployed = [c for c in cameras if not c["never_deployed"]]

    # SIM expiry: most far out, a few null, one expired, two expiring soon.
    for cam in cameras:
        roll = rng.random()
        if roll < 0.12:
            cam["sim_expiry_date"] = None
        else:
            cam["sim_expiry_date"] = DATE_END + timedelta(days=rng.randint(40, 700))
        cam["silent"] = cam["low_battery"] = cam["sd_nearly_full"] = False
    expired, soon, sooner, silent_a, silent_b, low_battery, sd_full = rng.sample(deployed, 7)
    expired["sim_expiry_date"] = DATE_END - timedelta(days=4)
    soon["sim_expiry_date"] = DATE_END + timedelta(days=6)
    sooner["sim_expiry_date"] = DATE_END + timedelta(days=12)
    silent_a["silent"] = silent_b["silent"] = True
    low_battery["low_battery"] = True
    sd_full["sd_nearly_full"] = True

    # Reference images on a handful of deployed cameras (written as files at
    # insert time from the seed photos).
    for cam in cameras:
        cam["reference_species"] = None
    ref_species = list(p.species)[:8]
    for cam, sp in zip(rng.sample(deployed, min(len(ref_species), len(deployed) // 2)), ref_species):
        cam["reference_species"] = sp

    # Custom fields, hardware revision, tags and notes on a subset.
    mounts = ["tree", "post", "pole", "rock"]
    housings = ["v1 housing", "v2 housing", "steel box"]
    for cam in cameras:
        cam["hardware_revision"] = rng.choice(["Rev A", "Rev B", "Rev C"])
        cam["custom_fields"] = None
        cam["tags"] = None
        cam["notes"] = None
    for cam in rng.sample(deployed, max(1, len(deployed) // 3)):
        cam["custom_fields"] = {
            "mount": rng.choice(mounts),
            "housing": rng.choice(housings),
        }
    for cam in rng.sample(deployed, max(1, len(deployed) // 6)):
        cam["tags"] = rng.choice([["solar"], ["priority"], ["solar", "priority"]])
    for cam in rng.sample(deployed, 3):
        cam["notes"] = rng.choice([
            "Lens fogs up on cold mornings, clean during maintenance.",
            "Mounted low, expect many empty triggers from grass.",
            "Shared view with the neighbouring unit, watch for double counts.",
            "Solar panel angled to the sun, battery holds well through winter.",
        ])


def generate_layout(p: DemoProject, rng: Random):
    """Build sites, cameras and deployments inside the project boundary.

    Most sites hold one camera; about a fifth hold two or three that share a
    view and are told apart by device_id. About a tenth of deployed
    cameras moved once, so they carry a second deployment at a fresh site. One
    camera stays in inventory and is never deployed.

    Returns (sites, cameras, deployments). Deployments reference cameras by
    `camera_index` and sites by `site_key`, and carry their own `key` that
    images link to.
    """
    lat_min, lat_max, lon_min, lon_max = bounds(p)

    # Candidate anchor points evenly spread inside the polygon, each moved a
    # little so the sites do not stand in rows.
    grid_density = 12
    candidates = []
    lat_step = (lat_max - lat_min) / (grid_density - 1)
    lon_step = (lon_max - lon_min) / (grid_density - 1)
    for row in range(grid_density):
        for col in range(grid_density):
            lat = lat_min + row * lat_step + rng.uniform(-0.25, 0.25) * lat_step
            lon = lon_min + col * lon_step + rng.uniform(-0.25, 0.25) * lon_step
            if point_in_polygon(lon, lat, p.boundary):
                candidates.append((round(lat, 6), round(lon, 6)))
    rng.shuffle(candidates)

    # Every site needs a name, so a project that runs out of them is a mistake
    # in its spec, and pop() says so.
    name_pool = list(p.site_names)
    rng.shuffle(name_pool)

    sites: list = []
    cameras: list = []
    deployments: list = []
    cam_index = 0
    dep_key = 1
    anchor_i = 0
    start = date_start(p)

    # The last camera stays in inventory, so deploy one fewer.
    deploy_target = p.cameras - 1

    while cam_index < deploy_target:
        lat, lon = candidates[anchor_i]
        anchor_i += 1
        zones = camera_zone(p, lat, lon)
        site_key = len(sites)

        remaining = deploy_target - cam_index
        if remaining >= 2 and rng.random() < P_MULTI_CAMERA_SITE:
            n_here = min(rng.choice([2, 3]), remaining)
        else:
            n_here = 1

        sites.append({
            "key": site_key,
            "name": name_pool.pop(),
            "habitat": _habitat_for_zones(p, zones, rng),
            "lat": lat,
            "lon": lon,
            "species": species_present(p, zones, rng),
        })

        for k in range(n_here):
            if n_here > 1:
                clat = round(lat + rng.uniform(-0.0003, 0.0003), 6)
                clon = round(lon + rng.uniform(-0.0005, 0.0005), 6)
            else:
                clat, clon = lat, lon
            czones = camera_zone(p, clat, clon)
            cameras.append({
                "index": cam_index,
                "device_id": f"{p.key.upper()}{cam_index + 1:03d}",
                "never_deployed": False,
                "current_lat": clat,
                "current_lon": clon,
            })
            deployments.append({
                "key": dep_key,
                "camera_index": cam_index,
                "deployment_number": 1,
                "site_key": site_key,
                "lat": clat,
                "lon": clon,
                "zones": czones,
                "species": sites[site_key]["species"],
                "start_date": start,
                "end_date": None,
                # Multi-camera sites are human-confirmed (a person split them by
                # position); single-camera sites are GPS-guessed.
                "site_source": "manual" if n_here > 1 else "auto",
            })
            dep_key += 1
            cam_index += 1

    # Relocate a tenth of deployed cameras: close deployment 1 mid-timeline and
    # open deployment 2 at a fresh single-camera site.
    deployed = list(cameras)
    n_movers = max(1, int(len(deployed) * P_CAMERA_RELOCATED))
    for cam in rng.sample(deployed, n_movers):
        dep1 = next(
            d for d in deployments
            if d["camera_index"] == cam["index"] and d["deployment_number"] == 1
        )
        reloc_date = start + timedelta(days=rng.randint(int(p.days * 0.35), int(p.days * 0.70)))
        dep1["end_date"] = reloc_date - timedelta(days=1)

        nlat, nlon = candidates[anchor_i]
        anchor_i += 1
        nzones = camera_zone(p, nlat, nlon)
        site2_key = len(sites)
        sites.append({
            "key": site2_key,
            "name": name_pool.pop(),
            "habitat": _habitat_for_zones(p, nzones, rng),
            "lat": nlat,
            "lon": nlon,
            "species": species_present(p, nzones, rng),
        })
        deployments.append({
            "key": dep_key,
            "camera_index": cam["index"],
            "deployment_number": 2,
            "site_key": site2_key,
            "lat": nlat,
            "lon": nlon,
            "zones": nzones,
            "species": sites[site2_key]["species"],
            "start_date": reloc_date,
            "end_date": None,
            "site_source": "auto",
        })
        cam["current_lat"] = nlat
        cam["current_lon"] = nlon
        dep_key += 1

    # Inventory-only camera: no site, no deployment, no health reports.
    cameras.append({
        "index": cam_index,
        "device_id": f"{p.key.upper()}{cam_index + 1:03d}",
        "never_deployed": True,
        "current_lat": None,
        "current_lon": None,
    })

    assign_camera_showcase_fields(p, cameras, rng)
    assign_camera_gaps(p, cameras, rng)
    return sites, cameras, deployments


def _day_image_count(p: DemoProject, zones: set, season: str, rng: Random) -> int:
    """Poisson draw for the number of images a deployment produces in a day."""
    rate = p.images_per_camera_per_day * SEASON_ACTIVITY[season]
    if "north" in zones:
        rate *= 1.8
    elif "south_east" in zones:
        rate *= 1.5
    elif "edges" in zones:
        rate *= 0.6
    return rng.choices(
        range(6),  # 0 to 5
        weights=[math.exp(-rate) * (rate ** k) / math.factorial(k) for k in range(6)],
        k=1,
    )[0]


def box_record(normalized: list, width: int, height: int) -> str:
    """The bbox of a detection as the pipeline stores it, from a normalised
    [x_min, y_min, width, height]."""
    x_norm, y_norm, w_frac, h_frac = normalized
    return json.dumps({
        "x_min": int(x_norm * width),
        "y_min": int(y_norm * height),
        "width": int(w_frac * width),
        "height": int(h_frac * height),
        "normalized": [round(x_norm, 4), round(y_norm, 4), round(w_frac, 4), round(h_frac, 4)],
    })


def _emit_one_image(p: DemoProject, out, counters, *, device_id, camera_index, dep_key,
                    lat, lon, zones, current_date, photos, rng,
                    present):
    """Create one image plus its detections and classifications and append the
    records to the `out` lists.

    An animal gets one of the photos of its species, with the box that goes
    with that photo. A person, a vehicle and an empty image get a photo of an
    empty scene, the first two with a box somewhere in it, which the app blurs.

    captured_at is naive local (no tzinfo); it is interpreted under
    ServerSettings.timezone. ingested_at is derived from it at insert time.
    """
    season = get_season(p, current_date)

    roll = rng.random()
    if roll < DETECTION_RATES["animal"]:
        category = "animal"
    elif roll < DETECTION_RATES["animal"] + DETECTION_RATES["person"]:
        category = "person"
    elif roll < DETECTION_RATES["animal"] + DETECTION_RATES["person"] + DETECTION_RATES["vehicle"]:
        category = "vehicle"
    else:
        category = None  # empty image

    species = None
    if category == "animal":
        weights = [
            p.species[label]["weight"] * zone_weight(p.species[label]["zone"], zones)
            * p.species[label].get("seasons", {}).get(season, 1.0)
            for label in present
        ]
        species = rng.choices(present, weights=weights, k=1)[0]
        species_activity = p.species[species]["activity"]
        photo = pick_photo(p, species, photos, rng)
    else:
        species_activity = "day_visitor" if category else "diurnal"
        photo = rng.choice(photos[EMPTY_SCENE])

    hour = sample_hour(species_activity, rng)
    capture_dt = datetime(
        current_date.year, current_date.month, current_date.day,
        hour, rng.randint(0, 59), rng.randint(0, 59),
    )  # naive local
    if capture_dt > NOW:
        return  # later today: the camera has not taken it yet

    img_uuid = str(uuid.UUID(int=rng.getrandbits(128), version=4))
    img_w, img_h = photo["width"], photo["height"]

    metadata = {
        "width": img_w,
        "height": img_h,
        "gps_decimal": [lat, lon],
        "DateTimeOriginal": capture_dt.strftime("%Y:%m:%d %H:%M:%S"),
        "Make": CAMERA_MAKE,
        "Model": CAMERA_MODEL,
        "SerialNumber": device_id,
    }

    image_id = counters["image"]
    image_rec = {
        "id": image_id,
        "uuid": img_uuid,
        "filename": f"IMG_{counters['img']:06d}.JPG",
        "camera_index": camera_index,
        "deployment_key": dep_key,
        "captured_at": capture_dt,
        "storage_path": photo["storage_path"],
        "thumbnail_path": photo["thumbnail_path"],
        "status": "classified",
        "image_metadata": json.dumps(metadata),
        "gps_lat": lat,
        "gps_lon": lon,
        "origin": "live",
        "bulk_job_uuid": None,
        # AI result kept for downstream generators (observations, curation); not inserted directly.
        "ai_species": species,
        "ai_category": category,
        "ai_count": 0,
        # Curation, filled in later by generate_curation_and_observations.
        "is_verified": False, "verified_at": None, "verified_by": None, "verification_notes": None,
        "is_liked": False, "liked_at": None, "liked_by": None,
        "needs_review": False, "needs_review_at": None, "needs_review_by": None,
        "is_hidden": False,
    }
    out["images"].append(image_rec)
    counters["image"] += 1
    counters["img"] += 1

    if category is None:
        return

    # Every box is above the project's detection threshold of 0.5. A box
    # under it is not shown, and the photo then counts as empty with an
    # animal in plain sight.
    if category == "animal":
        image_rec["ai_count"] = len(photo["boxes"])
        conf_lo, conf_hi = p.species[species].get("confidence", DEFAULT_CONFIDENCE)
        for box in photo["boxes"]:
            out["detections"].append({
                "id": counters["detection"],
                "image_id": image_id,
                "category": "animal",
                "confidence": round(rng.uniform(0.55, 0.985), 4),
                "bbox": box_record(box, img_w, img_h),
            })
            out["classifications"].append({
                "id": counters["classification"],
                "detection_id": counters["detection"],
                "species": species,
                "confidence": round(rng.uniform(conf_lo, conf_hi), 4),
            })
            counters["detection"] += 1
            counters["classification"] += 1
        return

    det_confidence = round(rng.uniform(0.55, 0.985), 4)
    if category == "person":
        w_frac = rng.uniform(0.10, 0.25)
        h_frac = rng.uniform(0.30, 0.60)
    else:  # vehicle
        w_frac = rng.uniform(0.20, 0.50)
        h_frac = rng.uniform(0.15, 0.30)
    # In the lower part of the photo, where the ground is.
    normalized = [
        rng.uniform(0.0, 1.0 - w_frac), rng.uniform(0.35, 1.0 - h_frac), w_frac, h_frac,
    ]

    out["detections"].append({
        "id": counters["detection"],
        "image_id": image_id,
        "category": category,
        "confidence": det_confidence,
        "bbox": box_record(normalized, img_w, img_h),
    })
    counters["detection"] += 1


def generate_all_data(p: DemoProject, deployments: list, cameras: list, rng: Random, photos: dict):
    """Generate live images, detections and classifications, one deployment at a
    time over the deployment's active date range.

    Returns (images, detections, classifications).
    """
    out = {"images": [], "detections": [], "classifications": []}
    counters = {"image": 1, "detection": 1, "classification": 1, "img": 1}
    device_by_index = {c["index"]: c["device_id"] for c in cameras}
    gaps_by_index = {c["index"]: c.get("gaps", []) for c in cameras}

    for dep in deployments:
        device_id = device_by_index[dep["camera_index"]]
        gaps = gaps_by_index[dep["camera_index"]]
        end = dep["end_date"] or DATE_END
        n_days = (end - dep["start_date"]).days + 1
        for day_offset in range(n_days):
            current_date = dep["start_date"] + timedelta(days=day_offset)
            if _date_in_gaps(current_date, gaps):
                continue  # camera offline: no images this day
            season = get_season(p, current_date)
            for _ in range(_day_image_count(p, dep["zones"], season, rng)):
                _emit_one_image(
                    p, out, counters,
                    device_id=device_id, camera_index=dep["camera_index"],
                    dep_key=dep["key"], lat=dep["lat"], lon=dep["lon"],
                    zones=dep["zones"], current_date=current_date,
                    photos=photos, rng=rng, present=dep["species"],
                )

    return out["images"], out["detections"], out["classifications"]


def mark_bulk_upload(images: list, deployments: list, rng: Random, job_uuid: str):
    """Make six weeks of photos of one camera the photos of an SD card upload.

    They are photos the camera already has, not extra ones: a card holds what
    the camera took, and a pile of extra photos at one site would show as a
    peak in every chart. Returns (camera_index, window_start, window_end,
    number of photos).
    """
    window_end = DATE_END - timedelta(days=10)
    window_start = window_end - timedelta(days=42)

    def on_card(dep: dict) -> list:
        return [
            im for im in images
            if im["deployment_key"] == dep["key"] and window_start <= im["captured_at"].date() <= window_end
        ]

    # The busiest of a few cameras that still stand, so the card is not empty.
    active = [d for d in deployments if d["end_date"] is None]
    dep = max(rng.sample(active, min(4, len(active))), key=lambda d: len(on_card(d)))
    card = on_card(dep)
    for im in card:
        im["origin"] = "bulk"
        im["bulk_job_uuid"] = job_uuid
    return dep["camera_index"], window_start, window_end, len(card)


def generate_health_reports(p: DemoProject, cameras: list, rng: Random) -> list:
    """Generate daily health reports for all cameras."""
    reports = []
    report_id = 1
    start = date_start(p)
    temp_mean, temp_swing = p.temperature

    for cam in cameras:
        # Never-deployed cameras have no health reports at all
        if cam.get("never_deployed"):
            continue

        battery = rng.uniform(85, 90)
        sd_used = rng.uniform(2, 7)
        total_images = 0
        sent_images = 0
        # Per-camera signal baseline
        signal_base = rng.randint(12, 22)
        # How often the sun reaches the panel differs per camera, so the
        # batteries do not all sit at 100%.
        sun = rng.uniform(0.04, 0.40)
        first_report = len(reports)
        # Vary when cameras last reported (not all today).
        days_short = rng.choices([0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 3, 5], k=1)[0]

        for day_offset in range(p.days - days_short):
            current_date = start + timedelta(days=day_offset)
            # Synthetic daily reports arrive at 08:00 local time.
            reported_at = datetime.combine(current_date, time(8, 0))
            if _date_in_gaps(current_date, cam["gaps"]) or reported_at > NOW:
                continue  # camera offline, or later today: no daily report

            # Battery: decay + solar recharge
            battery -= rng.uniform(0.05, 0.25)
            if rng.random() < sun:  # solar recharge
                battery += rng.uniform(1.0, 5.0)
            battery = min(battery, 100.0)
            if battery < 15:
                battery = rng.uniform(85, 100)  # maintenance/replacement

            # Temperature: a sine over the year, warmest in July north of the
            # equator and in January south of it.
            day_of_year = current_date.timetuple().tm_yday + (182 if p.southern else 0)
            temp_base = temp_mean + temp_swing * math.sin(2 * math.pi * (day_of_year - 100) / 365)
            temp = temp_base + rng.uniform(-3, 3)

            # Signal quality: baseline + noise
            signal = signal_base + rng.randint(-3, 3)
            signal = max(5, min(31, signal))

            # SD utilization: track "% used"
            # Target: 3-7% used, occasional card swap resets to near-zero
            daily_imgs = rng.randint(0, 3)
            total_images += daily_imgs
            sent_images += max(0, daily_imgs - rng.randint(0, 1))
            sd_used += daily_imgs * 0.003             # Each image uses ~0.3% of space
            if sd_used > 15 or rng.random() < 0.03:
                sd_used = rng.uniform(2, 7)           # Card swap → near-empty card
            sd_used = min(sd_used, 20.0)              # Cap at 20% used

            reports.append({
                "id": report_id,
                "camera_index": cam["index"],
                "reported_at": reported_at,
                "battery_percent": max(0, min(100, int(battery))),
                "signal_quality": signal,
                "temperature_c": int(round(temp)),
                "sd_utilization_percent": round(sd_used, 1),
                "total_images": total_images,
                "sent_images": min(sent_images, total_images),
            })
            report_id += 1

        # The two cameras that need a visit: the battery ran down over the
        # last weeks, or the card filled up. Both are past the limits of
        # shared/camera_status.py in the newest report.
        recent = reports[first_report:][-30:]
        for step, report in enumerate(reversed(recent)):
            if cam["low_battery"]:
                report["battery_percent"] = min(report["battery_percent"], 14 + 2 * step)
            if cam["sd_nearly_full"]:
                report["sd_utilization_percent"] = max(report["sd_utilization_percent"], 91.0 - 2 * step)

    return reports


def curate_first_page(p: DemoProject, images, detections, classifications, deployments, photos, rng):
    """Make the first page (the 24 most recent photos of one animal) show as
    many species as it can, with no two in a row of the same one. A photo
    only gets a species that lives at its site."""
    FRONT_PAGE_SIZE = 24

    det_of = {det["image_id"]: det for det in detections if det["category"] == "animal"}
    cls_of = {cls["detection_id"]: cls for cls in classifications}
    lives_at = {dep["key"]: dep["species"] for dep in deployments}

    # One animal means one box, which is the box that goes with the new photo.
    single = [img for img in images if img["ai_count"] == 1]
    single.sort(key=lambda img: img["captured_at"], reverse=True)

    not_shown_yet = set(p.species)
    previous = None
    for img in single[:FRONT_PAGE_SIZE]:
        here = lives_at[img["deployment_key"]]
        options = [label for label in here if label != previous] or here
        species = rng.choice([label for label in options if label in not_shown_yet] or options)
        not_shown_yet.discard(species)
        previous = species

        photo = rng.choice([photo for photo in photos[species] if len(photo["boxes"]) == 1])
        det = det_of[img["id"]]
        cls = cls_of[det["id"]]

        # The photo keeps its moment, so the last day of the charts holds no
        # more photos than any other day. Only the animal on it changes.
        img["ai_species"] = species
        img["storage_path"] = photo["storage_path"]
        img["thumbnail_path"] = photo["thumbnail_path"]
        meta = json.loads(img["image_metadata"])
        meta["width"] = photo["width"]
        meta["height"] = photo["height"]
        img["image_metadata"] = json.dumps(meta)
        det["bbox"] = box_record(photo["boxes"][0], photo["width"], photo["height"])

        conf_lo, conf_hi = p.species[species].get("confidence", DEFAULT_CONFIDENCE)
        cls["species"] = species
        cls["confidence"] = round(rng.uniform(conf_lo, conf_hi), 4)


def _recent_utc(rng: Random, max_days_ago: int = 60) -> datetime:
    """An aware UTC timestamp somewhere within the last `max_days_ago` days."""
    return datetime.now(timezone.utc) - timedelta(
        days=rng.randint(0, max_days_ago),
        hours=rng.randint(0, 23),
        minutes=rng.randint(0, 59),
    )


def generate_curation_and_observations(p: DemoProject, images: list, detections: list,
                                       classifications: list, members: list,
                                       rng: Random) -> list:
    """Mark images verified / liked / needs-review and create human observations.

    Every verified image gets exactly one human observation whose species
    matches the model most of the time, and its detection + classification
    confidence is raised above the project thresholds. This makes the
    performance page (verified images only) show a believable top-1
    accuracy and strong per-class F1, instead of comparing the model against
    images that have no human label. The rare disagreement sits on the pairs a
    project lists under `confusion`, species that really look alike; every
    other species the human confirms. A sprinkle of observations on unverified
    images keeps the demographic and behaviour charts rich.

    Mutates the image / detection / classification dicts in place; returns the
    list of observation dicts. Call after the first page is curated.
    """
    animal = [im for im in images if im["ai_category"] == "animal" and im["ai_species"]]
    obs: list = []

    dets_by_image: dict = {}
    for d in detections:
        if d["category"] == "animal":
            dets_by_image.setdefault(d["image_id"], []).append(d)
    cls_by_det = {c["detection_id"]: c for c in classifications}

    verify_notes = [
        "Confirmed, clear broadside view.",
        "Agree with the model.",
        "Reclassified after a second look.",
        "Good capture, identification is certain.",
    ]

    def add_observation(im: dict, species: str, when, by: int) -> None:
        season = get_season(p, im["captured_at"].date())
        sex, life_stage, behavior = pick_demographics(p, species, season, rng)
        obs.append({
            "image_uuid": im["uuid"],
            "species": species,
            # As many as the photo has boxes. The performance page compares
            # animal by animal, so three deer on a photo with one box would
            # count as two deer the model missed.
            "count": im["ai_count"],
            "sex": sex,
            "life_stage": life_stage,
            "behavior": behavior,
            "created_by": by,
            "created_at": when,
        })

    verified_ids = set()
    for im in rng.sample(animal, max(1, int(len(animal) * VERIFIED_RATE))):
        verified_ids.add(id(im))
        im["is_verified"] = True
        im["verified_at"] = _recent_utc(rng)
        im["verified_by"] = rng.choice(members)
        if rng.random() < 0.25:
            im["verification_notes"] = rng.choice(verify_notes)

        # Make the detection unambiguously visible so the AI top-1 is the
        # species (not "empty" from a sub-threshold detection).
        ai_sp = im["ai_species"]
        for det in dets_by_image[im["id"]]:
            det["confidence"] = round(rng.uniform(0.80, 0.985), 4)
            cls_by_det[det["id"]]["confidence"] = round(rng.uniform(0.88, 0.99), 4)

        species = ai_sp if rng.random() >= CONFUSION_RATE else p.confusion.get(ai_sp, ai_sp)
        add_observation(im, species, im["verified_at"], im["verified_by"])

    # Force-like the most recent few so the first page shows favourites.
    by_recent = sorted(animal, key=lambda im: im["captured_at"], reverse=True)
    liked_ids = set()
    for im in by_recent[:6]:
        im["is_liked"] = True
        im["liked_at"] = _recent_utc(rng, 14)
        im["liked_by"] = rng.choice(members)
        liked_ids.add(id(im))
    for im in rng.sample(animal, max(1, int(len(animal) * LIKED_RATE))):
        if id(im) in liked_ids:
            continue
        im["is_liked"] = True
        im["liked_at"] = _recent_utc(rng)
        im["liked_by"] = rng.choice(members)

    for im in rng.sample(animal, max(1, int(len(animal) * NEEDS_REVIEW_RATE))):
        im["needs_review"] = True
        im["needs_review_at"] = _recent_utc(rng, 21)
        im["needs_review_by"] = rng.choice(members)

    # Extra observations on unverified images, for chart richness only (these
    # do not enter the performance matrix, which is verified images only).
    unverified = [im for im in animal if id(im) not in verified_ids]
    for im in rng.sample(unverified, max(1, int(len(unverified) * OBSERVATION_RATE))):
        ai_sp = im["ai_species"]
        species = ai_sp if rng.random() >= 0.10 else p.confusion.get(ai_sp, ai_sp)
        add_observation(im, species, _recent_utc(rng), rng.choice(members))

    return obs


def build_bulk_job_record(p: DemoProject, job_uuid: str, camera_index: int, window_start: date,
                          window_end: date, n_images: int, created_by: int) -> dict:
    """Build the BulkUploadJob row for one finished SD-card import."""
    duplicates = BULK_UPLOAD_DUPLICATES
    other = BULK_UPLOAD_OTHER_SKIPPED
    total = n_images + duplicates + other

    finished = datetime.now(timezone.utc) - timedelta(days=9, hours=3)
    process_started = finished - timedelta(minutes=38)
    started = process_started - timedelta(minutes=4)
    created = started - timedelta(minutes=1)

    manifest = {
        "total_entries": total,
        "valid_count": n_images + duplicates,
        "by_status": {"valid": n_images + duplicates, "skipped_other": other},
        "date_range": {
            "start": datetime.combine(window_start, time(0, 0)).isoformat(),
            "end": datetime.combine(window_end, time(23, 59)).isoformat(),
        },
        "suggested_camera": None,
        "matched_cameras": [],
        "process_summary": {
            "queued_for_pipeline": n_images,
            "duplicates": duplicates,
            "other_skipped": other,
        },
        "file_log": [
            {"filename": "IMG_000001.JPG", "status": "queued"},
            {"filename": "IMG_000002.JPG", "status": "duplicate"},
            {"filename": "Thumbs.db", "status": "skipped_other"},
        ],
    }
    return {
        "uuid": job_uuid,
        "camera_index": camera_index,
        "created_by": created_by,
        "original_filename": p.bulk_filename,
        "staged_object_key": f"{job_uuid}/{p.bulk_filename}",
        "status": "done",
        "total_files": total,
        "processed_files": n_images,
        "skipped_files": duplicates + other,
        "manifest": json.dumps(manifest),
        "created_at": created,
        "started_at": started,
        "process_started_at": process_started,
        "finished_at": finished,
    }


def generate_rejections(p: DemoProject, cameras: list, rng: Random) -> list:
    """Rejected-file rows for the Live feed and ingestion monitoring.

    About a third come from an unregistered device (no camera match, no
    project, server-admin page only); the rest map to a real demo camera.
    """
    deployed = [c for c in cameras if not c["never_deployed"]]
    rejections = []
    for _ in range(8):
        reason, details = rng.choice(REJECTION_REASONS)
        if rng.random() < 0.30:
            device_id = f"UNREG-{p.key.upper()}-{rng.randint(1000, 9999)}"
            known = False
        else:
            device_id = rng.choice(deployed)["device_id"]
            known = True

        # Only the GPS reasons carry a usable capture time (naive local).
        if reason in ("missing_gps", "invalid_gps"):
            captured_at = (datetime.now() - timedelta(
                days=rng.randint(0, 12), hours=rng.randint(0, 23))).replace(microsecond=0)
        else:
            captured_at = None

        filename = "Test-Snapshot.jpeg" if reason == "missing_datetime" else f"IMG_{rng.randint(1, 9999):04d}.JPG"
        rejections.append({
            "filename": filename,
            "disk_path": f"/uploads/rejected/{reason}/{filename}",
            "reason": reason,
            "details": details,
            "device_id": device_id,
            "known_device": known,
            "captured_at": captured_at,
            "exif_metadata": json.dumps({"Make": CAMERA_MAKE, "Model": CAMERA_MODEL}) if known else None,
            "file_size_bytes": rng.randint(180_000, 3_500_000),
            "rejected_at": _recent_utc(rng, 12),
        })
    return rejections


def generate_reminders(p: DemoProject, project_admin: str) -> list:
    """Project reminder digests, as (days from today, message). One in the
    past is already sent."""
    reminders = []
    for in_days, message in p.reminders:
        send_on = DATE_END + timedelta(days=in_days)
        sent_at = None
        if in_days < 0:
            sent_at = datetime.combine(send_on, time(6, 45)).replace(tzinfo=timezone.utc)
        reminders.append({
            "send_on": send_on,
            "message": message,
            "created_by": project_admin,
            "sent_at": sent_at,
        })
    return reminders


# ---------------------------------------------------------------------------
# Database functions
# ---------------------------------------------------------------------------

def insert_server_settings(session: Session) -> None:
    """Set the server timezone (single-row table), so camera-clock timestamps
    read correctly."""
    session.execute(
        text("INSERT INTO server_settings (timezone) VALUES (:tz)"),
        {"tz": SERVER_TIMEZONE},
    )
    session.flush()


def insert_user(session: Session, email: str, *, superuser: bool = False) -> int:
    """Insert one user with a password nobody knows. Returns its id."""
    return session.execute(
        text("""
            INSERT INTO users (email, hashed_password, is_active, is_superuser, is_verified)
            VALUES (:email, :pw, true, :superuser, true)
            RETURNING id
        """),
        {
            "email": email,
            "pw": pwd_context.hash(str(uuid.uuid4())),
            "superuser": superuser,
        },
    ).scalar_one()


def insert_members(session: Session, p: DemoProject, project_id: int,
                   visitor_id: int, admin_id: int) -> dict:
    """Create the made-up members of a project and make the demo visitor one
    of its admins. Returns {email: id} of the members."""
    ids = {email: insert_user(session, email) for email in member_emails(p)}
    roles = [(visitor_id, "project-admin")] + list(zip(ids.values(), MEMBER_ROLES))
    for user_id, role in roles:
        session.execute(
            text("""
                INSERT INTO project_memberships (user_id, project_id, role, added_by_user_id)
                VALUES (:uid, :pid, :role, :admin_id)
            """),
            {"uid": user_id, "pid": project_id, "role": role, "admin_id": admin_id},
        )
    session.flush()
    return ids


def insert_project(session: Session, p: DemoProject) -> int:
    """Create the project, with its boundary, the species that live in its
    area and, for SpeciesNet, its label list."""
    coords = ", ".join(f"{lon} {lat}" for lon, lat in p.boundary)
    # Per-species classification thresholds: a default plus a couple of
    # overrides, to showcase the threshold feature on the project settings page.
    classification_thresholds = {"default": 0.5, "overrides": p.threshold_overrides}
    project_id = session.execute(
        text("""
            INSERT INTO projects (
                name, description, location, included_species,
                classification_model, detection_threshold, classification_thresholds,
                blur_people, blur_vehicles, independence_interval_minutes
            ) VALUES (
                :name, :description, ST_GeogFromText(:boundary), CAST(:included AS json),
                :model, 0.5, CAST(:cls_thresholds AS json),
                true, true, 30
            ) RETURNING id
        """),
        {
            "name": p.name,
            "description": p.description,
            "boundary": f"POLYGON(({coords}))",
            "included": json.dumps(p.included_species) if p.included_species else None,
            "model": p.model,
            "cls_thresholds": json.dumps(classification_thresholds),
        },
    ).scalar_one()

    if CLASSIFICATION_MODELS[p.model].kind == SPECIESNET:
        for latin, common in p.taxonomy.items():
            session.execute(
                text("INSERT INTO taxonomy_mapping (project_id, latin, common) VALUES (:pid, :latin, :common)"),
                {"pid": project_id, "latin": normalize_taxon(latin), "common": common},
            )
    session.flush()
    return project_id


def write_image_files(storage: StorageClient, photo: dict, directory: str, stem: str) -> tuple:
    """Copy a seed photo to one of the folders the API serves covers and
    reference photos from, with its thumbnail. Returns the two file names."""
    os.makedirs(directory, exist_ok=True)
    raw_bytes = storage.download_fileobj(BUCKET_RAW_IMAGES, photo["storage_path"])
    image_filename = f"{stem}.jpg"
    thumbnail_filename = f"{stem}_thumb.jpg"
    with open(os.path.join(directory, image_filename), "wb") as f:
        f.write(raw_bytes)

    # 512px wide at most, the size the upload routes make.
    img = PILImage.open(io.BytesIO(raw_bytes))
    new_width = min(512, img.width)
    img = img.resize((new_width, int(new_width * img.height / img.width)), PILImage.LANCZOS)
    with open(os.path.join(directory, thumbnail_filename), "wb") as f:
        img.save(f, format="JPEG", quality=95, optimize=True)
    return image_filename, thumbnail_filename


def set_project_image(session: Session, storage: StorageClient, p: DemoProject,
                      project_id: int, photos: dict) -> None:
    """Give the project the first photo of its first species as its cover."""
    cover = photos[next(iter(p.species))][0]
    image_filename, thumbnail_filename = write_image_files(
        storage, cover, PROJECT_IMAGES_DIR, f"project_{project_id}",
    )
    session.execute(
        text("UPDATE projects SET image_path = :img, thumbnail_path = :thumb WHERE id = :id"),
        {"img": image_filename, "thumb": thumbnail_filename, "id": project_id},
    )
    session.flush()


def insert_sites(session: Session, sites: list, project_id: int) -> dict:
    """Insert sites. Returns {site_key: db_id}."""
    key_to_id = {}
    for site in sites:
        result = session.execute(
            text("""
                INSERT INTO sites (uuid, project_id, name, location, habitat_type)
                VALUES (:uuid, :pid, :name, ST_GeogFromText(:loc), :habitat)
                RETURNING id
            """),
            {
                "uuid": str(uuid.uuid4()),
                "pid": project_id,
                "name": site["name"],
                "loc": f"POINT({site['lon']} {site['lat']})",
                "habitat": site["habitat"],
            },
        )
        key_to_id[site["key"]] = result.fetchone()[0]
    session.flush()
    return key_to_id


def insert_cameras(session: Session, storage: StorageClient, p: DemoProject, cameras: list,
                   project_id: int, photos: dict) -> dict:
    """Insert cameras (device_id only, no name/location). Returns {camera_index: db_id}.

    Sets SIM expiry, custom fields, tags and notes from the showcase fields on
    each camera dict, and writes the reference photo of the cameras that have
    one.
    """
    index_to_id = {}
    start = date_start(p)
    installed = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    for cam in cameras:
        camera_id = session.execute(
            text("""
                INSERT INTO cameras (
                    device_id, manufacturer, model, hardware_revision, project_id,
                    status, installed_at, sim_expiry_date,
                    custom_fields, tags, notes
                ) VALUES (
                    :device_id, :make, :model, :hw, :pid,
                    :status, :installed, :sim_expiry,
                    CAST(:custom_fields AS json), CAST(:tags AS json), :notes
                ) RETURNING id
            """),
            {
                "device_id": cam["device_id"],
                "make": CAMERA_MAKE,
                "model": CAMERA_MODEL,
                "hw": cam.get("hardware_revision"),
                "pid": project_id,
                "status": "inventory" if cam["never_deployed"] else "active",
                "installed": None if cam["never_deployed"] else installed,
                "sim_expiry": cam.get("sim_expiry_date"),
                "custom_fields": json.dumps(cam["custom_fields"]) if cam.get("custom_fields") else None,
                "tags": json.dumps(cam["tags"]) if cam.get("tags") else None,
                "notes": cam.get("notes"),
            },
        ).scalar_one()
        index_to_id[cam["index"]] = camera_id

        if cam["reference_species"]:
            image_filename, thumbnail_filename = write_image_files(
                storage, photos[cam["reference_species"]][0],
                REFERENCE_IMAGES_DIR, f"camera_{camera_id}",
            )
            session.execute(
                text("""
                    UPDATE cameras SET reference_image_path = :img, reference_thumbnail_path = :thumb
                    WHERE id = :id
                """),
                {"img": image_filename, "thumb": thumbnail_filename, "id": camera_id},
            )
    session.flush()
    return index_to_id


def insert_images_batch(session: Session, images: list, cam_index_to_id: dict,
                        dep_key_to_id: dict, job_uuid_to_id: dict):
    """Batch insert images in chunks. Resolves deployment and bulk-job links,
    derives ingested_at from captured_at under the server timezone, and carries
    the curation columns. Returns {uuid: db_id}."""
    columns = (
        "uuid, filename, camera_id, captured_at, storage_path, thumbnail_path, "
        "status, image_metadata, gps_lat, gps_lon, origin, deployment_id, bulk_upload_job_id, "
        "ingested_at, is_hidden, is_verified, verified_at, verified_by_user_id, "
        "verification_notes, is_liked, liked_at, liked_by_user_id, "
        "needs_review, needs_review_at, needs_review_by_user_id"
    )
    chunk_size = 1000
    for i in range(0, len(images), chunk_size):
        chunk = images[i:i + chunk_size]
        values_parts = []
        params = {}
        for j, img in enumerate(chunk):
            # Chunk-local bind names (not the absolute row index). Every full
            # chunk then compiles to the same SQL, so SQLAlchemy caches one
            # statement instead of one per chunk. Absolute indices made each
            # chunk a unique statement and bloated the compiled cache to ~3 GB.
            k = f"_{j}"
            values_parts.append(
                f"(:uuid{k}, :filename{k}, :camera_id{k}, :captured_at{k}, "
                f":storage_path{k}, :thumbnail_path{k}, :status{k}, "
                f"CAST(:metadata{k} AS jsonb), :gps_lat{k}, :gps_lon{k}, :origin{k}, :deployment_id{k}, "
                f":bulk_job_id{k}, "
                f"(CAST(:captured_at{k} AS timestamp) AT TIME ZONE '{SERVER_TIMEZONE}'), "
                f":is_hidden{k}, :is_verified{k}, :verified_at{k}, :verified_by{k}, "
                f":verification_notes{k}, :is_liked{k}, :liked_at{k}, :liked_by{k}, "
                f":needs_review{k}, :needs_review_at{k}, :needs_review_by{k})"
            )
            bulk_uuid = img.get("bulk_job_uuid")
            params.update({
                f"uuid{k}": img["uuid"],
                f"filename{k}": img["filename"],
                f"camera_id{k}": cam_index_to_id[img["camera_index"]],
                f"captured_at{k}": img["captured_at"],
                f"storage_path{k}": img["storage_path"],
                f"thumbnail_path{k}": img["thumbnail_path"],
                f"status{k}": img["status"],
                f"metadata{k}": img["image_metadata"],
                f"gps_lat{k}": img["gps_lat"],
                f"gps_lon{k}": img["gps_lon"],
                f"origin{k}": img["origin"],
                f"deployment_id{k}": dep_key_to_id.get(img["deployment_key"]),
                f"bulk_job_id{k}": job_uuid_to_id.get(bulk_uuid) if bulk_uuid else None,
                f"is_hidden{k}": img["is_hidden"],
                f"is_verified{k}": img["is_verified"],
                f"verified_at{k}": img["verified_at"],
                f"verified_by{k}": img["verified_by"],
                f"verification_notes{k}": img["verification_notes"],
                f"is_liked{k}": img["is_liked"],
                f"liked_at{k}": img["liked_at"],
                f"liked_by{k}": img["liked_by"],
                f"needs_review{k}": img["needs_review"],
                f"needs_review_at{k}": img["needs_review_at"],
                f"needs_review_by{k}": img["needs_review_by"],
            })

        session.execute(
            text(f"INSERT INTO images ({columns}) VALUES " + ", ".join(values_parts)),
            params,
        )
        # Commit per chunk. The images table carries many indexes, so one big
        # transaction spikes Postgres memory and OOMs a small server.
        session.commit()

    rows = session.execute(
        text("SELECT uuid, id FROM images WHERE camera_id = ANY(:cameras)"),
        {"cameras": list(cam_index_to_id.values())},
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def insert_detections_batch(session: Session, detections: list, image_uuid_to_id: dict, images: list):
    """Batch insert detections. Returns {old_detection_id: db_detection_id} mapping."""
    # Build old_image_id -> uuid mapping
    old_img_id_to_uuid = {img["id"]: img["uuid"] for img in images}

    chunk_size = 2000
    old_to_new_det = {}

    for i in range(0, len(detections), chunk_size):
        chunk = detections[i:i + chunk_size]
        values_parts = []
        params = {}
        for j, det in enumerate(chunk):
            key = f"_{j}"
            img_uuid = old_img_id_to_uuid[det["image_id"]]
            db_image_id = image_uuid_to_id[img_uuid]
            values_parts.append(
                f"(:image_id{key}, :category{key}, CAST(:bbox{key} AS jsonb), :confidence{key})"
            )
            params[f"image_id{key}"] = db_image_id
            params[f"category{key}"] = det["category"]
            params[f"bbox{key}"] = det["bbox"]
            params[f"confidence{key}"] = det["confidence"]

        sql = (
            "INSERT INTO detections (image_id, category, bbox, confidence) VALUES "
            + ", ".join(values_parts)
            + " RETURNING id"
        )
        result = session.execute(text(sql), params)
        new_ids = [r[0] for r in result.fetchall()]

        for j, det in enumerate(chunk):
            old_to_new_det[det["id"]] = new_ids[j]

        session.commit()  # bound transaction size for a small server

    return old_to_new_det


def insert_classifications_batch(session: Session, classifications: list, old_to_new_det: dict):
    """Batch insert classifications."""
    chunk_size = 2000
    for i in range(0, len(classifications), chunk_size):
        chunk = classifications[i:i + chunk_size]
        values_parts = []
        params = {}
        for j, cls in enumerate(chunk):
            key = f"_{j}"
            values_parts.append(
                f"(:detection_id{key}, :species{key}, :confidence{key})"
            )
            params[f"detection_id{key}"] = old_to_new_det[cls["detection_id"]]
            params[f"species{key}"] = cls["species"]
            params[f"confidence{key}"] = cls["confidence"]

        sql = (
            "INSERT INTO classifications (detection_id, species, confidence) VALUES "
            + ", ".join(values_parts)
        )
        session.execute(text(sql), params)
        session.commit()  # bound transaction size for a small server


def insert_health_reports_batch(session: Session, reports: list, cam_index_to_id: dict):
    """Batch insert health reports.

    reported_at is naive camera-clock; created_at is the server receive time
    and is derived from it under the server timezone, the same way image
    ingested_at is. Letting created_at default to now() would stamp every
    report, however old, with the seed moment, and created_at is what drives
    the camera liveness status (see shared/camera_status.py).
    """
    chunk_size = 5000
    for i in range(0, len(reports), chunk_size):
        chunk = reports[i:i + chunk_size]
        values_parts = []
        params = {}
        for j, rep in enumerate(chunk):
            key = f"_{j}"
            values_parts.append(
                f"(:camera_id{key}, :reported_at{key}, :battery{key}, "
                f":signal{key}, :temp{key}, :sd{key}, :total{key}, :sent{key}, "
                f"(CAST(:reported_at{key} AS timestamp) AT TIME ZONE '{SERVER_TIMEZONE}'))"
            )
            params[f"camera_id{key}"] = cam_index_to_id[rep["camera_index"]]
            params[f"reported_at{key}"] = rep["reported_at"]
            params[f"battery{key}"] = rep["battery_percent"]
            params[f"signal{key}"] = rep["signal_quality"]
            params[f"temp{key}"] = rep["temperature_c"]
            params[f"sd{key}"] = rep["sd_utilization_percent"]
            params[f"total{key}"] = rep["total_images"]
            params[f"sent{key}"] = rep["sent_images"]

        sql = (
            "INSERT INTO camera_health_reports "
            "(camera_id, reported_at, battery_percent, signal_quality, "
            "temperature_c, sd_utilization_percent, total_images, sent_images, "
            "created_at) VALUES "
            + ", ".join(values_parts)
        )
        session.execute(text(sql), params)
        session.commit()  # bound transaction size for a small server


def insert_deployments(session: Session, deployments: list, cam_index_to_id: dict,
                       site_key_to_id: dict) -> dict:
    """Insert deployments linked to their site, with the GPS-guessed vs
    human-confirmed source. Returns {deployment_key: db_id}."""
    key_to_id = {}
    for dep in deployments:
        result = session.execute(
            text("""
                INSERT INTO deployments (
                    camera_id, deployment_number, site_id, site_source,
                    start_at, end_at, start_date, end_date, location
                ) VALUES (
                    :camera_id, :num, :site_id, :site_source,
                    CAST(:start AS timestamp), CAST(CAST(:end AS date) + 1 AS timestamp),
                    :start, :end, ST_GeogFromText(:loc)
                ) RETURNING id
            """),
            {
                "camera_id": cam_index_to_id[dep["camera_index"]],
                "num": dep["deployment_number"],
                "site_id": site_key_to_id[dep["site_key"]],
                "site_source": dep["site_source"],
                "start": dep["start_date"],
                "end": dep["end_date"],
                "loc": f"POINT({dep['lon']} {dep['lat']})",
            },
        )
        key_to_id[dep["key"]] = result.fetchone()[0]
    session.flush()
    return key_to_id


def insert_bulk_jobs(session: Session, jobs: list, project_id: int,
                     cam_index_to_id: dict) -> dict:
    """Insert bulk-upload job rows. Returns {uuid: db_id}. Must run before the
    image insert, since bulk images reference the job."""
    uuid_to_id = {}
    for job in jobs:
        result = session.execute(
            text("""
                INSERT INTO bulk_upload_jobs (
                    uuid, project_id, number, created_by_user_id, camera_id,
                    original_filename, staged_object_key, status,
                    total_files, processed_files, skipped_files, manifest,
                    created_at, started_at, process_started_at, finished_at
                ) VALUES (
                    :uuid, :pid,
                    (SELECT coalesce(max(number), 0) + 1 FROM bulk_upload_jobs WHERE project_id = :pid),
                    :created_by, :camera_id,
                    :orig, :staged, :status,
                    :total, :processed, :skipped, CAST(:manifest AS json),
                    :created_at, :started_at, :process_started_at, :finished_at
                ) RETURNING id
            """),
            {
                "uuid": job["uuid"],
                "pid": project_id,
                "created_by": job["created_by"],
                "camera_id": cam_index_to_id[job["camera_index"]],
                "orig": job["original_filename"],
                "staged": job["staged_object_key"],
                "status": job["status"],
                "total": job["total_files"],
                "processed": job["processed_files"],
                "skipped": job["skipped_files"],
                "manifest": job["manifest"],
                "created_at": job["created_at"],
                "started_at": job["started_at"],
                "process_started_at": job["process_started_at"],
                "finished_at": job["finished_at"],
            },
        )
        uuid_to_id[job["uuid"]] = result.fetchone()[0]
    session.flush()
    return uuid_to_id


def insert_human_observations(session: Session, observations: list, image_uuid_to_id: dict):
    """Insert image-level human observations, resolving images by uuid."""
    for obs in observations:
        image_id = image_uuid_to_id.get(obs["image_uuid"])
        if image_id is None:
            continue
        session.execute(
            text("""
                INSERT INTO human_observations (
                    image_id, species, count, sex, life_stage, behavior,
                    created_by_user_id, created_at
                ) VALUES (
                    :image_id, :species, :count, :sex, :life_stage, :behavior,
                    :created_by, :created_at
                )
            """),
            {
                "image_id": image_id,
                "species": obs["species"],
                "count": obs["count"],
                "sex": obs["sex"],
                "life_stage": obs["life_stage"],
                "behavior": obs["behavior"],
                "created_by": obs["created_by"],
                "created_at": obs["created_at"],
            },
        )
    session.flush()


def insert_rejections(session: Session, rejections: list, project_id: int,
                      device_to_cam_id: dict):
    """Insert rejected-file rows. Known devices link to their camera and the
    project; unknown devices stay unlinked (server-admin page only)."""
    for rj in rejections:
        camera_id = device_to_cam_id.get(rj["device_id"]) if rj["known_device"] else None
        pid = project_id if rj["known_device"] else None
        session.execute(
            text("""
                INSERT INTO rejections (
                    filename, disk_path, reason, details, device_id, camera_id,
                    project_id, captured_at, exif_metadata, file_size_bytes, rejected_at
                ) VALUES (
                    :filename, :disk_path, :reason, :details, :device_id, :camera_id,
                    :pid, :captured_at, CAST(:exif AS json), :size, :rejected_at
                )
            """),
            {
                "filename": rj["filename"],
                "disk_path": rj["disk_path"],
                "reason": rj["reason"],
                "details": rj["details"],
                "device_id": rj["device_id"],
                "camera_id": camera_id,
                "pid": pid,
                "captured_at": rj["captured_at"],
                "exif": rj["exif_metadata"],
                "size": rj["file_size_bytes"],
                "rejected_at": rj["rejected_at"],
            },
        )
    session.flush()


def insert_reminders(session: Session, reminders: list, project_id: int):
    """Insert project reminder digests."""
    for r in reminders:
        session.execute(
            text("""
                INSERT INTO project_reminders (
                    project_id, send_on, message, created_by_user_id, sent_at
                ) VALUES (:pid, :send_on, :message, :created_by, :sent_at)
            """),
            {
                "pid": project_id,
                "send_on": r["send_on"],
                "message": r["message"],
                "created_by": r["created_by"],
                "sent_at": r["sent_at"],
            },
        )
    session.flush()


def insert_project_documents(session: Session, storage: StorageClient, docs: list,
                             project_id: int, uploaded_by: int) -> int:
    """Upload a few example documents to storage and register them, to showcase
    the project documents feature. Returns the number inserted."""
    for filename, content_type, description, content in docs:
        storage_path = f"{project_id}/{uuid.uuid4()}_{filename}"
        storage.upload_fileobj(io.BytesIO(content), BUCKET_PROJECT_DOCUMENTS, storage_path)
        session.execute(
            text("""
                INSERT INTO project_documents (
                    project_id, original_filename, storage_path, file_size,
                    content_type, description, uploaded_by_user_id
                ) VALUES (:pid, :name, :path, :size, :ctype, :descr, :uid)
            """),
            {
                "pid": project_id,
                "name": filename,
                "path": storage_path,
                "size": len(content),
                "ctype": content_type,
                "descr": description,
                "uid": uploaded_by,
            },
        )
    session.flush()
    return len(docs)


def update_camera_latest_fields(session: Session, cam_index_to_id: dict, cameras: list):
    """Update cameras with latest health/image data and config JSON."""
    cam_by_index = {cam["index"]: cam for cam in cameras}

    for cam_index, cam_db_id in cam_index_to_id.items():
        cam = cam_by_index[cam_index]

        # Never-deployed cameras stay as inventory with no config/location
        if cam.get("never_deployed"):
            continue

        # Get latest health report for this camera
        latest = session.execute(
            text("""
                SELECT battery_percent, signal_quality, temperature_c,
                       sd_utilization_percent, total_images, sent_images
                FROM camera_health_reports
                WHERE camera_id = :cid
                ORDER BY reported_at DESC LIMIT 1
            """),
            {"cid": cam_db_id},
        ).fetchone()

        config = None
        battery = None
        temp = None
        signal = None

        if latest:
            battery = latest[0]
            signal = latest[1]
            temp = latest[2]

            config = {
                "last_health_report": {
                    "signal_quality": signal,
                    "temperature": temp,
                    "battery_percentage": battery,
                    "sd_utilization_percentage": latest[3],
                    "total_images": latest[4],
                    "sent_images": latest[5],
                },
                "gps_from_report": {
                    "lat": cam["current_lat"],
                    "lon": cam["current_lon"],
                },
            }

        session.execute(
            text("""
                UPDATE cameras SET
                    battery_percent = :battery,
                    temperature_c = :temp,
                    signal_quality = :signal,
                    config = CAST(:config AS json)
                WHERE id = :cid
            """),
            {
                "cid": cam_db_id,
                "battery": battery,
                "temp": temp,
                "signal": signal,
                "config": json.dumps(config) if config else None,
            },
        )
    session.flush()


def generate_service(p: DemoProject, cameras: list, members: list, rng: Random):
    """Service visits that were done and tasks that are still open, from the
    project's own lines. Returns (visits, tasks). Every second task is for
    the demo visitor, so the Service page has something under their name."""
    deployed = [c for c in cameras if not c["never_deployed"]]
    visits = [
        {
            "camera_index": rng.choice(deployed)["index"],
            "event_date": DATE_END - timedelta(days=days_ago),
            "action_types": actions,
            "note": note,
            "performed_by": rng.choice(members),
            "created_by": members[0],
        }
        for days_ago, actions, note in p.visits
    ]
    tasks = [
        {
            "camera_index": rng.choice(deployed)["index"],
            "due_date": DATE_END + timedelta(days=due_in_days),
            "action_types": actions,
            "note": note,
            "assigned_to": DEMO_VISITOR_EMAIL if number % 2 == 0 else rng.choice(members),
            "created_by": members[0],
        }
        for number, (due_in_days, actions, note) in enumerate(p.tasks)
    ]
    return visits, tasks


def hide_a_few(images: list, rng: Random) -> list:
    """Hide a handful of recent photos without an animal, as someone tidying
    up would. Returns them, for the activity log."""
    recent_empty = [
        im for im in images
        if im["ai_category"] is None and (DATE_END - im["captured_at"].date()).days < 45
    ]
    hidden = rng.sample(recent_empty, min(6, len(recent_empty)))
    for im in hidden:
        im["is_hidden"] = True
    return hidden


def generate_activity(p: DemoProject, members: list, images: list, observations: list,
                      hidden: list, visits: list, tasks: list, bulk_job: dict,
                      cameras: list, documents: list, rng: Random) -> list:
    """Lines for the activity log, about what the seed really holds: the
    verifications, the flags, the hidden photos, the service work, the upload
    and the people. Each line is shaped as the route that writes it shapes it
    (services/api/utils/activity.py), so the page shows them like real ones.
    """
    project_admin = members[0]
    device = {c["index"]: c["device_id"] for c in cameras}
    start = datetime.combine(date_start(p), time(9, 0), tzinfo=timezone.utc)
    lines: list = []

    def line(when, who: str, action: str, target: str, details=None) -> None:
        lines.append({
            "created_at": when, "actor_user_id": who, "actor_label": who,
            "action": action, "target_label": target, "details": details,
        })

    line(start, project_admin, "project.create", p.name)
    for number, who in enumerate(members[1:], start=1):
        invited = start + timedelta(days=number, hours=2)
        line(invited, project_admin, "member.invite", who, {"role": "project-viewer", "sites": None})
        line(invited + timedelta(hours=rng.randint(1, 30)), who, "member.join", who, {"role": "project-viewer"})
    for number, (filename, _, _, _) in enumerate(documents):
        line(start + timedelta(days=3, minutes=number), project_admin, "project.document_add", filename)
    line(
        start + timedelta(days=40), project_admin, "project.update", p.name,
        {"changes": {"detection_threshold": [0.4, 0.5]}},
    )

    by_image = {o["image_uuid"]: o for o in observations}
    verified = [im for im in images if im["is_verified"]]
    for im in rng.sample(verified, min(60, len(verified))):
        seen = by_image[im["uuid"]]
        animal = {"species": seen["species"], "count": seen["count"], **{
            field: seen[field] for field in ("sex", "life_stage", "behavior") if seen[field] != "unknown"
        }}
        line(im["verified_at"], im["verified_by"], "verification.save", im["filename"], {
            "photo": im["uuid"],
            "changes": {"observations": [[], [animal]], "verified_by": [None, im["verified_by"]]},
        })
    flagged = [im for im in images if im["needs_review"]]
    for im in rng.sample(flagged, min(12, len(flagged))):
        line(im["needs_review_at"], im["needs_review_by"], "photo.flag", im["filename"], {
            "photo": im["uuid"], "changes": {"needs_review": [False, True]},
        })
    if hidden:
        line(
            _recent_utc(rng, 6), project_admin, "photo.hide",
            "; ".join(im["filename"] for im in hidden), {"count": len(hidden)},
        )

    line(bulk_job["created_at"], project_admin, "upload.create", bulk_job["original_filename"], {
        "upload": 1, "camera": device[bulk_job["camera_index"]], "files": bulk_job["total_files"],
    })
    line(bulk_job["process_started_at"], project_admin, "upload.finalize", bulk_job["original_filename"], {
        "upload": 1, "files": bulk_job["total_files"],
    })

    for visit in visits:
        when = datetime.combine(visit["event_date"], time(rng.randint(15, 19), rng.randint(0, 59)), tzinfo=timezone.utc)
        line(min(when, datetime.now(timezone.utc)), visit["created_by"], "service.visits_add", device[visit["camera_index"]], {
            "date": visit["event_date"].isoformat(), "actions": visit["action_types"],
            "performed_by": visit["performed_by"],
        })
    for task in tasks:
        line(_recent_utc(rng, 5), task["created_by"], "service.tasks_plan", device[task["camera_index"]], {
            "actions": task["action_types"], "due": task["due_date"].isoformat(),
            "assigned_to": task["assigned_to"],
        })

    lines.sort(key=lambda entry: entry["created_at"])
    return lines


def insert_service(session: Session, visits: list, tasks: list, cam_index_to_id: dict) -> None:
    for visit in visits:
        session.execute(
            text("""
                INSERT INTO camera_maintenance_events (
                    camera_id, event_date, action_types, performed_by_user_id, note,
                    created_by_user_id, created_at
                ) VALUES (
                    :camera_id, :event_date, CAST(:actions AS json), :performed_by, :note,
                    :created_by, :event_date
                )
            """),
            {
                "camera_id": cam_index_to_id[visit["camera_index"]],
                "event_date": visit["event_date"],
                "actions": json.dumps(visit["action_types"]),
                "performed_by": visit["performed_by"],
                "note": visit["note"],
                "created_by": visit["created_by"],
            },
        )
    for task in tasks:
        session.execute(
            text("""
                INSERT INTO camera_service_tasks (
                    camera_id, action_types, note, due_date, assigned_to_user_id, created_by_user_id
                ) VALUES (
                    :camera_id, CAST(:actions AS json), :note, :due_date, :assigned_to, :created_by
                )
            """),
            {
                "camera_id": cam_index_to_id[task["camera_index"]],
                "actions": json.dumps(task["action_types"]),
                "note": task["note"],
                "due_date": task["due_date"],
                "assigned_to": task["assigned_to"],
                "created_by": task["created_by"],
            },
        )
    session.flush()


def insert_activity(session: Session, p: DemoProject, project_id: int, lines: list) -> None:
    for entry in lines:
        session.execute(
            text("""
                INSERT INTO activity_events (
                    created_at, actor_user_id, actor_label, project_id, project_name,
                    action, target_label, details
                ) VALUES (
                    :created_at, :actor_user_id, :actor_label, :project_id, :project_name,
                    :action, :target_label, CAST(:details AS json)
                )
            """),
            {
                **entry,
                "project_id": project_id,
                "project_name": p.name,
                "details": json.dumps(entry["details"]) if entry["details"] is not None else None,
            },
        )
    session.flush()


def insert_notification_rules(session: Session, p: DemoProject, project_id: int, visitor_id: int) -> None:
    """The visitor's own alerts and reports, so the Notifications page shows
    what a set-up account looks like. A rule is private to its maker, which
    is why they are the visitor's. No email leaves a demo server, so a rule
    that fires only leaves a line in the notification log."""
    for rule in p.alerts:
        session.execute(
            text("""
                INSERT INTO detection_alert_rules (
                    project_id, created_by_user_id, species, channels,
                    hour_from, hour_to, min_group_size, cooldown_minutes
                ) VALUES (
                    :pid, :uid, CAST(:species AS json), '["email"]',
                    :hour_from, :hour_to, :min_group_size, :cooldown_minutes
                )
            """),
            {
                "pid": project_id, "uid": visitor_id, "species": json.dumps(rule["species"]),
                "hour_from": rule.get("hour_from"), "hour_to": rule.get("hour_to"),
                "min_group_size": rule.get("min_group_size"),
                "cooldown_minutes": rule.get("cooldown_minutes"),
            },
        )
    session.execute(
        text("""
            INSERT INTO scheduled_report_rules (project_id, created_by_user_id, species, frequency)
            VALUES (:pid, :uid, CAST(:species AS json), 'monthly')
        """),
        {"pid": project_id, "uid": visitor_id, "species": json.dumps(p.alert_species)},
    )
    session.flush()


def set_last_photo_of_deployments(session: Session, cam_index_to_id: dict) -> None:
    """Give each deployment the time of its newest photo, as the rebuild
    does. Effort counts a camera from its first day to its last photo
    (shared/effort.py), so without it every camera has run one day and every
    rate per trap night is wrong.

    A camera that still sends counts up to now, also when its newest photo is
    a few days old. Otherwise the last days of every chart have a handful of
    cameras and a rate that shoots up. A camera that went silent stops at its
    last photo, as it would on a real server.
    """
    session.execute(
        text("""
            UPDATE deployments d
            SET last_photo_at = CASE
                WHEN d.end_at IS NULL AND newest.at > CAST(:now AS timestamp) - interval '7 days' THEN :now
                ELSE newest.at
            END
            FROM (
                SELECT deployment_id, max(captured_at) AS at FROM images
                WHERE camera_id = ANY(:cameras) GROUP BY deployment_id
            ) newest
            WHERE d.id = newest.deployment_id
        """),
        {"cameras": list(cam_index_to_id.values()), "now": NOW},
    )
    session.flush()


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------

def build_project(p: DemoProject, photos: dict, rng: Random) -> dict:
    """Everything one project holds, as rows in memory. Nothing here touches
    the database, so it runs before the server is emptied: a mistake in a
    spec or in the generator stops the run while yesterday's data is still
    there. A person is an email address until the insert."""
    members = member_emails(p)
    project_admin = members[0]

    sites, cameras, deployments = generate_layout(p, rng)
    images, detections, classifications = generate_all_data(p, deployments, cameras, rng, photos)
    curate_first_page(p, images, detections, classifications, deployments, photos, rng)
    observations = generate_curation_and_observations(
        p, images, detections, classifications, members, rng
    )

    job_uuid = str(uuid.uuid4())
    bulk_cam_index, win_start, win_end, on_card = mark_bulk_upload(images, deployments, rng, job_uuid)
    bulk_job = build_bulk_job_record(
        p, job_uuid, bulk_cam_index, win_start, win_end, on_card, project_admin
    )

    visits, tasks = generate_service(p, cameras, members, rng)
    hidden = hide_a_few(images, rng)
    documents = demo_documents(p)
    return {
        "sites": sites, "cameras": cameras, "deployments": deployments,
        "images": images, "detections": detections, "classifications": classifications,
        "observations": observations, "bulk_job": bulk_job,
        "health_reports": generate_health_reports(p, cameras, rng),
        "rejections": generate_rejections(p, cameras, rng),
        "reminders": generate_reminders(p, project_admin),
        "visits": visits, "tasks": tasks, "documents": documents,
        "activity": generate_activity(
            p, members, images, observations, hidden, visits, tasks, bulk_job, cameras, documents, rng,
        ),
    }


def people_to_ids(rows: list, ids: dict, *fields: str) -> None:
    """Replace the email address in the named fields by the user's id."""
    for row in rows:
        for field in fields:
            if row[field] is not None:
                row[field] = ids[row[field]]


def insert_project_rows(session: Session, storage: StorageClient, p: DemoProject, built: dict,
                        photos: dict, visitor_id: int, admin_id: int) -> None:
    """Write what build_project made. In foreign key order; the big inserts
    commit per chunk, so Postgres never holds one transaction of a hundred
    thousand rows."""
    project_id = insert_project(session, p)
    set_project_image(session, storage, p, project_id, photos)
    ids = insert_members(session, p, project_id, visitor_id, admin_id)
    ids[DEMO_VISITOR_EMAIL] = visitor_id
    project_admin = ids[member_emails(p)[0]]

    people_to_ids(built["images"], ids, "verified_by", "liked_by", "needs_review_by")
    people_to_ids(built["observations"] + built["reminders"] + [built["bulk_job"]], ids, "created_by")
    people_to_ids(built["visits"], ids, "performed_by", "created_by")
    people_to_ids(built["tasks"], ids, "assigned_to", "created_by")
    people_to_ids(built["activity"], ids, "actor_user_id")

    cameras = built["cameras"]
    site_key_to_id = insert_sites(session, built["sites"], project_id)
    cam_index_to_id = insert_cameras(session, storage, p, cameras, project_id, photos)
    dep_key_to_id = insert_deployments(session, built["deployments"], cam_index_to_id, site_key_to_id)
    job_uuid_to_id = insert_bulk_jobs(session, [built["bulk_job"]], project_id, cam_index_to_id)
    device_to_cam_id = {cam["device_id"]: cam_index_to_id[cam["index"]] for cam in cameras}
    session.commit()

    image_uuid_to_id = insert_images_batch(
        session, built["images"], cam_index_to_id, dep_key_to_id, job_uuid_to_id
    )
    old_to_new_det = insert_detections_batch(session, built["detections"], image_uuid_to_id, built["images"])
    insert_classifications_batch(session, built["classifications"], old_to_new_det)
    set_last_photo_of_deployments(session, cam_index_to_id)
    insert_human_observations(session, built["observations"], image_uuid_to_id)
    insert_health_reports_batch(session, built["health_reports"], cam_index_to_id)
    update_camera_latest_fields(session, cam_index_to_id, cameras)
    insert_rejections(session, built["rejections"], project_id, device_to_cam_id)
    insert_reminders(session, built["reminders"], project_id)
    insert_project_documents(session, storage, built["documents"], project_id, project_admin)
    insert_service(session, built["visits"], built["tasks"], cam_index_to_id)
    insert_notification_rules(session, p, project_id, visitor_id)
    insert_activity(session, p, project_id, built["activity"])
    session.commit()


def main():
    settings = get_settings()
    refuse_unless_demo(settings)
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    storage = StorageClient()

    # The photos and the rows first: a photo that cannot be fetched or a
    # mistake in a project stops the run here, while the server still holds
    # yesterday's data.
    print("[1/3] Seed photos and the rows of each project...")
    photos = {p.key: seed_photos(storage, p) for p in DEMO_PROJECTS}
    # A seed per project, so a change to one leaves the others as they were.
    built = {
        p.key: build_project(p, photos[p.key], Random(RANDOM_SEED + number))
        for number, p in enumerate(DEMO_PROJECTS)
    }

    print("[2/3] Emptying the server...")
    wipe_everything(engine, storage, settings)

    print("[3/3] Writing the projects...")
    with Session(engine) as session:
        insert_server_settings(session)
        admin_id = insert_user(session, SEED_ADMIN_EMAIL, superuser=True)
        visitor_id = insert_user(session, DEMO_VISITOR_EMAIL)
        session.commit()

        for p in DEMO_PROJECTS:
            rows = built.pop(p.key)
            insert_project_rows(session, storage, p, rows, photos[p.key], visitor_id, admin_id)
            print(f"   {p.name}: " + ", ".join(
                f"{len(rows[what])} {what}" for what in ("sites", "cameras", "images", "detections")
            ))
            del rows
            gc.collect()

    print(f"Done. The data runs to {NOW:%Y-%m-%d %H:%M}.")


if __name__ == "__main__":
    main()
