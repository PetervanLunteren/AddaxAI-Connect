"""
Export endpoints for project data.

Supports:
- CamTrap DP: Camera Trap Data Package (https://camtrap-dp.tdwg.org/) as a ZIP file
- Observations: CSV, TSV, or XLSX spreadsheet for analysis in Excel or R
- Spatial: GeoJSON, Shapefile, or GeoPackage for GIS tools
"""
from typing import List, Dict, Optional, Any
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import io
import json
import re
import sqlite3
import struct
import uuid
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, text
from sqlalchemy.orm import selectinload, aliased

from shared.models import (
    User, Image, Camera, Detection, Classification, Project,
    HumanObservation, CameraMaintenanceEvent,
    ServerSettings,
)
from shared import effort
from shared.database import get_async_session
from shared.storage import StorageClient, BUCKET_THUMBNAILS
from shared.logger import get_logger
from shared.classification_models import get_model
from auth.users import current_verified_user
from auth.project_access import get_accessible_project_ids, get_allowed_site_ids
from utils.site_scope import site_image_clause, cameras_current_site_clause
from shared.classification_visibility import effective_classification_threshold, visible_classification_sql
from shared.nothing_here import is_nothing_here
from shared.camera_status import camera_status
from utils.camera_recency import fetch_camera_recency
from utils.server_time import get_server_timezone
from utils.spreadsheet import SafeCsvWriter, write_xlsx_rows
from utils.taxonomy_lookup import load_taxonomy_lookup
from shared.label_names import LANGUAGES, display_name, label_names

router = APIRouter(prefix="/api/projects/{project_id}/export", tags=["export"])
logger = get_logger("api.export")
CAMTRAP_DP_VERSION = "1.0"
CAMTRAP_DP_PROFILE = f"https://raw.githubusercontent.com/tdwg/camtrap-dp/{CAMTRAP_DP_VERSION}/camtrap-dp-profile.json"
DEPLOYMENTS_SCHEMA = f"https://raw.githubusercontent.com/tdwg/camtrap-dp/{CAMTRAP_DP_VERSION}/deployments-table-schema.json"
MEDIA_SCHEMA = f"https://raw.githubusercontent.com/tdwg/camtrap-dp/{CAMTRAP_DP_VERSION}/media-table-schema.json"
OBSERVATIONS_SCHEMA = f"https://raw.githubusercontent.com/tdwg/camtrap-dp/{CAMTRAP_DP_VERSION}/observations-table-schema.json"

# Every column of the three tables, in the order of the standard. The ones we
# have no value for are written empty: readers such as the R package
# camtrapdp go by position, so a missing column shifts all columns after it.
DEPLOYMENTS_COLUMNS = [
    "deploymentID", "locationID", "locationName", "latitude", "longitude",
    "coordinateUncertainty", "deploymentStart", "deploymentEnd", "setupBy",
    "cameraID", "cameraModel", "cameraDelay", "cameraHeight", "cameraDepth",
    "cameraTilt", "cameraHeading", "detectionDistance", "timestampIssues",
    "baitUse", "featureType", "habitat", "deploymentGroups", "deploymentTags",
    "deploymentComments",
]
MEDIA_COLUMNS = [
    "mediaID", "deploymentID", "captureMethod", "timestamp", "filePath",
    "filePublic", "fileName", "fileMediatype", "exifData", "favorite",
    "mediaComments",
]
OBSERVATIONS_COLUMNS = [
    "observationID", "deploymentID", "mediaID", "eventID", "eventStart",
    "eventEnd", "observationLevel", "observationType", "cameraSetupType",
    "scientificName", "count", "lifeStage", "sex", "behavior", "individualID",
    "individualPositionRadius", "individualPositionAngle", "individualSpeed",
    "bboxX", "bboxY", "bboxWidth", "bboxHeight", "classificationMethod",
    "classifiedBy", "classificationTimestamp", "classificationProbability",
    "observationTags", "observationComments",
]

# Detector category, or the label a person gave, to observationType. Any
# other label is an animal.
OBSERVATION_TYPES = {"animal": "animal", "person": "human", "vehicle": "vehicle"}


def _camtrap_dp_table(columns: List[str], rows: List[Dict[str, Any]]) -> str:
    """The rows as CSV text. A column a row does not name is empty."""
    output = io.StringIO()
    writer = SafeCsvWriter(output)
    writer.writerow(columns)
    for row in rows:
        if unknown := row.keys() - set(columns):
            raise ValueError(f"Not a Camtrap DP column: {sorted(unknown)}")
        writer.writerow([row.get(column, "") for column in columns])
    return output.getvalue()


def _scientific_name(label: str, taxonomy_lookup: Dict[str, dict]) -> str:
    """The scientific name of a label, or the label itself when it has none."""
    return taxonomy_lookup.get(label, {}).get("scientific_name") or label


def _known(value: str) -> str:
    """Empty for "unknown", which Camtrap DP does not allow for sex and life stage."""
    return "" if value == "unknown" else value


def _parse_timestamp(image: Image, tz: ZoneInfo) -> Optional[datetime]:
    """
    Return the image's capture timestamp as a timezone-aware datetime in ``tz``.

    ``captured_at`` is the canonical camera wall-clock value, stored naive and
    interpreted under ``ServerSettings.timezone`` (passed in here as ``tz``).
    """
    if image.captured_at is None:
        return None
    return image.captured_at.replace(tzinfo=tz)


def _format_dt(dt: Optional[datetime]) -> str:
    """Format datetime as ISO 8601 with timezone offset."""
    if dt is None:
        return ""
    return dt.isoformat()


def _format_camera_time(dt: Optional[datetime], tz: ZoneInfo) -> str:
    """A naive camera clock time as ISO 8601 with the server timezone offset."""
    if dt is None:
        return ""
    return dt.replace(tzinfo=tz).isoformat()


def _slugify(text: str) -> str:
    """Convert text to a URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    return text


def _build_deployments_csv(deployments: list, tz: ZoneInfo) -> str:
    """Build deployments.csv content."""
    rows = []
    for dep in deployments:
        camera_model = ""
        if dep["manufacturer"] and dep["model"]:
            camera_model = f"{dep['manufacturer']}-{dep['model']}"
        elif dep["manufacturer"]:
            camera_model = dep["manufacturer"]
        elif dep["model"]:
            camera_model = dep["model"]

        rows.append({
            "deploymentID": dep["deployment_id_str"],
            "locationID": dep["location_id"],
            "locationName": dep["location_name"],
            "latitude": dep["latitude"],
            "longitude": dep["longitude"],
            # The exact period. An open deployment ends at its last photo,
            # the same end as its effort (shared/effort.py).
            "deploymentStart": _format_camera_time(dep["start_at"], tz),
            "deploymentEnd": _format_camera_time(dep["end_at"] or dep["last_photo_at"] or dep["start_at"], tz),
            "cameraID": dep["camera_identifier"],
            "cameraModel": camera_model,
        })

    return _camtrap_dp_table(DEPLOYMENTS_COLUMNS, rows)


def _build_media_csv(
    images: list,
    deployment_ids: Dict[int, str],
    camera_identifiers: Dict[int, str],
    tz: ZoneInfo,
    include_media: bool,
) -> tuple[str, list]:
    """
    Build media.csv content and return (csv_string, media_entries).

    media_entries is a list of dicts with keys needed for observations and thumbnail download.
    Filenames are prefixed with {cameraID}_ to avoid collisions across cameras.
    """
    rows = []
    media_entries = []
    without_deployment = 0
    for image in images:
        ts = _parse_timestamp(image, tz)
        # The deployment the rebuild linked the photo to. A photo without
        # one has no site yet and cannot be in a Camtrap DP package.
        dep_id = deployment_ids.get(image.deployment_id)
        if dep_id is None:
            without_deployment += 1
            continue

        cam_id = camera_identifiers.get(image.camera_id, str(image.camera_id))
        short_uuid = image.uuid.split("-")[0]  # first 8 chars of UUID
        name, ext = image.filename.rsplit(".", 1) if "." in image.filename else (image.filename, "")
        unique_filename = f"{cam_id}_{name}_{short_uuid}.{ext}" if ext else f"{cam_id}_{name}_{short_uuid}"
        file_path = f"media/{unique_filename}" if include_media else unique_filename

        rows.append({
            "mediaID": image.uuid,
            "deploymentID": dep_id,
            "captureMethod": "activityDetection",
            "timestamp": _format_dt(ts),
            "filePath": file_path,
            "filePublic": "false",
            "fileMediatype": "image/jpeg",
        })

        media_entries.append({
            "image": image,
            "deployment_id": dep_id,
            "timestamp": ts,
            "unique_filename": unique_filename,
        })

    if without_deployment:
        logger.info("Photos without a deployment left out of the export", count=without_deployment)
    return _camtrap_dp_table(MEDIA_COLUMNS, rows), media_entries


def _build_observations_csv(
    media_entries: list,
    taxonomy_lookup: Dict[str, dict],
    classifier: str,
    detection_threshold: float,
    classification_thresholds: Optional[Dict[str, Any]],
    tz: ZoneInfo,
    event_assignments: Optional[dict] = None,
) -> tuple[str, set]:
    """
    Build observations.csv content.

    Returns (csv_string, observed_species_set) where observed_species_set
    contains the labels of all animals in the export.
    """
    rows = []
    observed_species = set()

    for entry in media_entries:
        image = entry["image"]
        dep_id = entry["deployment_id"]
        ts_str = _format_dt(entry["timestamp"])
        has_observations = False

        if image.is_verified:
            # Human observations for verified images
            for ho in image.human_observations:
                has_observations = True
                obs_type = OBSERVATION_TYPES.get(ho.species, "animal")
                sci_name = ""
                if obs_type == "animal":
                    observed_species.add(ho.species)
                    sci_name = _scientific_name(ho.species, taxonomy_lookup)

                # Use event-based IDs when independence interval is active
                evt = event_assignments.get((image.uuid, ho.species)) if event_assignments else None
                event_id = evt["event_id"] if evt else image.uuid
                event_start = _format_dt(evt["event_start"]) if evt else ts_str
                event_end = _format_dt(evt["event_end"]) if evt else ts_str

                rows.append({
                    "observationID": f"obs-human-{ho.id}",
                    "deploymentID": dep_id,
                    "mediaID": image.uuid,
                    "eventID": event_id,
                    "eventStart": event_start,
                    "eventEnd": event_end,
                    "observationLevel": "media",
                    "observationType": obs_type,
                    "scientificName": sci_name,
                    "count": ho.count,
                    "lifeStage": _known(ho.life_stage),
                    "sex": _known(ho.sex),
                    "behavior": _known(ho.behavior),
                    # No classifiedBy, for the privacy of the user
                    "classificationMethod": "human",
                    "observationComments": "Human identification",
                })
        else:
            # AI detections for unverified images
            for detection in image.detections:
                if detection.confidence < detection_threshold:
                    continue

                # Get species and bbox for animal detections
                sci_name = ""
                class_confidence = ""
                classified_by = "MegaDetector v1000"
                species_name = ""

                if detection.category == "animal" and detection.classifications:
                    classification = detection.classifications[0]
                    # The species model saw no animal in this box, so it is
                    # no observation at all.
                    if is_nothing_here(classification.species):
                        continue
                    # Skip the species label if the classification is below the
                    # project's per-species threshold. The detection itself is
                    # still exported as a raw animal observation.
                    threshold = effective_classification_threshold(
                        classification_thresholds, classification.species,
                    )
                    if classification.confidence >= threshold:
                        species_name = classification.species
                        observed_species.add(species_name)
                        class_confidence = str(round(classification.confidence, 6))
                        classified_by = f"MegaDetector v1000 + {classifier}"

                    sci_name = _scientific_name(species_name, taxonomy_lookup)

                # Extract normalized bounding box (already in 0-1 range)
                bbox_x = bbox_y = bbox_w = bbox_h = ""
                normalized = detection.bbox.get("normalized") if detection.bbox else None
                if normalized and len(normalized) == 4:
                    bbox_x = str(round(normalized[0], 6))
                    bbox_y = str(round(normalized[1], 6))
                    bbox_w = str(round(normalized[2], 6))
                    bbox_h = str(round(normalized[3], 6))

                has_observations = True
                observation_comments = f"{classified_by}, not reviewed"

                # Use event-based IDs when independence interval is active
                evt_key_species = species_name if species_name else detection.category
                evt = event_assignments.get((image.uuid, evt_key_species)) if event_assignments else None
                event_id = evt["event_id"] if evt else image.uuid
                event_start_str = _format_dt(evt["event_start"]) if evt else ts_str
                event_end_str = _format_dt(evt["event_end"]) if evt else ts_str

                # No sex, life stage or behaviour, the AI does not predict them
                rows.append({
                    "observationID": f"obs-ai-{detection.id}",
                    "deploymentID": dep_id,
                    "mediaID": image.uuid,
                    "eventID": event_id,
                    "eventStart": event_start_str,
                    "eventEnd": event_end_str,
                    "observationLevel": "media",
                    "observationType": OBSERVATION_TYPES.get(detection.category, "unknown"),
                    "scientificName": sci_name,
                    "count": 1,
                    "bboxX": bbox_x,
                    "bboxY": bbox_y,
                    "bboxWidth": bbox_w,
                    "bboxHeight": bbox_h,
                    "classificationMethod": "machine",
                    "classifiedBy": classified_by,
                    "classificationProbability": class_confidence,
                    "observationComments": observation_comments,
                })

        # Blank observation for images with no detections/observations
        if not has_observations:
            if image.is_verified:
                blank_method = "human"
                blank_comments = "Human identification"
            else:
                blank_method = "machine"
                blank_comments = "MegaDetector v1000, not reviewed"

            rows.append({
                "observationID": f"obs-blank-{image.uuid}",
                "deploymentID": dep_id,
                "mediaID": image.uuid,
                "eventID": image.uuid,  # blank images keep image-level eventID
                "eventStart": ts_str,
                "eventEnd": ts_str,
                "observationLevel": "media",
                "observationType": "blank",
                "classificationMethod": blank_method,
                "observationComments": blank_comments,
            })

    return _camtrap_dp_table(OBSERVATIONS_COLUMNS, rows), observed_species


def _build_datapackage_json(
    project: Project,
    deployments: list,
    media_entries: list,
    observed_species: set,
    taxonomy_lookup: Dict[str, dict],
    tz: ZoneInfo,
) -> str:
    """Build datapackage.json content."""
    # Compute spatial bounding box from deployment locations
    lats = [d["latitude"] for d in deployments if d["latitude"] is not None]
    lons = [d["longitude"] for d in deployments if d["longitude"] is not None]

    spatial = {}
    if lats and lons:
        min_lat, max_lat = min(lats), max(lats)
        min_lon, max_lon = min(lons), max(lons)
        spatial = {
            "type": "Polygon",
            "bbox": [min_lon, min_lat, max_lon, max_lat],
            "coordinates": [[
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]],
        }

    # Compute temporal range
    dep_starts = [d["start_date"] for d in deployments if d["start_date"]]
    timestamps = [e["timestamp"] for e in media_entries if e["timestamp"]]

    temporal = {}
    if dep_starts:
        temporal["start"] = str(min(dep_starts))
    if timestamps:
        temporal["end"] = str(max(ts.date() for ts in timestamps))
    elif dep_starts:
        dep_ends = [d["end_date"] for d in deployments if d["end_date"]]
        if dep_ends:
            temporal["end"] = str(max(dep_ends))

    # Build taxonomic list from observed species
    names = label_names(project.classification_model, project.label_language)
    english = label_names(project.classification_model, "en")
    taxonomic = []
    for common_name in sorted(observed_species):
        tax = taxonomy_lookup.get(common_name, {})
        entry = {"scientificName": _scientific_name(common_name, taxonomy_lookup)}
        if tax.get("taxon_rank"):
            entry["taxonRank"] = tax["taxon_rank"]
        # English always, and the project's language when it has a name.
        # Camtrap DP asks for ISO 639-3 codes.
        vernacular = {"eng": english.get(common_name.lower()) or common_name.replace("_", " ")}
        if common_name.lower() in names:
            vernacular[LANGUAGES[project.label_language]] = names[common_name.lower()]
        entry["vernacularNames"] = vernacular
        if tax.get("taxon_id"):
            entry["taxonID"] = tax["taxon_id"]
        taxonomic.append(entry)

    package = {
        "profile": CAMTRAP_DP_PROFILE,
        "name": f"addaxai-{_slugify(project.name)}",
        "id": str(uuid.uuid4()),
        "created": datetime.now(tz=ZoneInfo("UTC")).isoformat(),
        "title": project.name,
        "description": project.description or "",
        "version": "1.0.0",
        "contributors": [
            {"title": "AddaxAI Connect", "role": "publisher"},
        ],
        "licenses": [
            {"name": "CC-BY-4.0", "scope": "data"},
            {"name": "CC-BY-4.0", "scope": "media"},
        ],
        "project": {
            "id": str(project.id),
            "title": project.name,
            "samplingDesign": "opportunistic",
            "captureMethod": ["activityDetection"],
            "individualAnimals": False,
            "observationLevel": ["media"],
        },
        "spatial": spatial,
        "temporal": temporal,
        "taxonomic": taxonomic,
        "resources": [
            {
                "name": "deployments",
                "path": "deployments.csv",
                "profile": "tabular-data-resource",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": DEPLOYMENTS_SCHEMA,
            },
            {
                "name": "media",
                "path": "media.csv",
                "profile": "tabular-data-resource",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": MEDIA_SCHEMA,
            },
            {
                "name": "observations",
                "path": "observations.csv",
                "profile": "tabular-data-resource",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": OBSERVATIONS_SCHEMA,
            },
        ],
    }

    return json.dumps(package, indent=2, ensure_ascii=False)


@router.get("/camtrap-dp")
async def export_camtrap_dp(
    project_id: int,
    include_media: bool = Query(True, description="Include thumbnail images in the ZIP"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """
    Export project data as a CamTrap DP package (ZIP file).

    The package follows the Camera Trap Data Package standard v1.0
    (https://camtrap-dp.tdwg.org/) and contains:
    - datapackage.json: package metadata
    - deployments.csv: camera deployment periods
    - media.csv: image metadata
    - observations.csv: species observations (AI + human + blank)
    - media/ folder: thumbnail images (when include_media=true)
    """
    # Verify project access
    if project_id not in accessible_project_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this project")

    site_scope = await get_allowed_site_ids(current_user, project_id, db)

    # Load project
    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    server_tz = await get_server_timezone(db)
    tz = ZoneInfo(server_tz)

    taxonomy_lookup = await load_taxonomy_lookup(db, project)

    # Load deployment periods with camera info via raw SQL for PostGIS extraction
    # Report the site's coordinates and identity for deployments that have a
    # site, so deployments at one place share a locationID and coordinates as
    # CamTrap DP expects. Fall back to the deployment's own point when it has no
    # site (legacy or missing-GPS rows).
    scope_sql = " AND cdp.site_id = ANY(:scope)" if site_scope is not None else ""
    dep_params: Dict[str, Any] = {"project_id": project_id}
    if site_scope is not None:
        dep_params["scope"] = site_scope
    dep_query = text(f"""
        SELECT
            cdp.id, cdp.camera_id, cdp.deployment_number, cdp.start_date, cdp.end_date,
            cdp.start_at, cdp.end_at, cdp.last_photo_at,
            cdp.site_id,
            s.name AS site_name,
            COALESCE(ST_Y(s.location::geometry), ST_Y(cdp.location::geometry)) as latitude,
            COALESCE(ST_X(s.location::geometry), ST_X(cdp.location::geometry)) as longitude,
            c.device_id as camera_name, c.device_id,
            c.manufacturer, c.model as camera_model
        FROM deployments cdp
        JOIN cameras c ON cdp.camera_id = c.id
        LEFT JOIN sites s ON s.id = cdp.site_id
        WHERE c.project_id = :project_id{scope_sql}
        ORDER BY cdp.camera_id, cdp.start_at, cdp.id
    """)
    dep_result = await db.execute(dep_query, dep_params)
    dep_rows = dep_result.mappings().all()

    if not dep_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No deployment periods found for this project. CamTrap DP requires at least one camera deployment.",
        )

    # Build deployment data structures
    deployments = []
    deployment_ids: Dict[int, str] = {}
    camera_identifiers: Dict[int, str] = {}

    for row in dep_rows:
        camera_identifier = row["device_id"] or row["camera_name"]
        dep_data = {
            "deployment_id_str": f"dep-{row['camera_id']}-{row['deployment_number']}",
            "camera_id": row["camera_id"],
            "location_id": f"site-{row['site_id']}" if row["site_id"] else "",
            "location_name": row["site_name"] or "",
            "latitude": float(row["latitude"]) if row["latitude"] is not None else None,
            "longitude": float(row["longitude"]) if row["longitude"] is not None else None,
            "start_date": row["start_date"],
            "end_date": row["end_date"],
            "start_at": row["start_at"],
            "end_at": row["end_at"],
            "last_photo_at": row["last_photo_at"],
            "camera_identifier": camera_identifier,
            "manufacturer": row["manufacturer"] or "",
            "model": row["camera_model"] or "",
        }
        deployments.append(dep_data)
        deployment_ids[row["id"]] = dep_data["deployment_id_str"]
        camera_identifiers[row["camera_id"]] = camera_identifier

    # Load all classified images for this project with related data
    images_query = (
        select(Image)
        .join(Camera)
        .where(
            and_(
                Camera.project_id == project_id,
                Image.status == "classified",
                Image.is_hidden == False,
            )
        )
        .options(
            selectinload(Image.detections).selectinload(Detection.classifications),
            selectinload(Image.human_observations),
        )
        .order_by(Image.captured_at)
    )
    if site_scope is not None:
        images_query = images_query.where(site_image_clause(site_scope))
    images_result = await db.execute(images_query)
    images = images_result.scalars().unique().all()

    logger.info(
        "Starting CamTrap DP export",
        project_id=project_id,
        num_deployments=len(deployments),
        num_images=len(images),
        include_media=include_media,
    )

    # Pre-compute event assignments if independence interval is active. The
    # independence CTE returns naive event_start/event_end values derived from
    # Image.captured_at. Localize them to the project timezone here so every
    # consumer serializes ISO 8601 with the correct DST-aware offset.
    event_assignments = None
    if project.independence_interval_minutes > 0:
        from shared.independence_filter import compute_event_assignments
        event_assignments = await compute_event_assignments(
            db=db,
            project_id=project_id,
            interval_minutes=project.independence_interval_minutes,
        )
        for evt in event_assignments.values():
            if evt["event_start"] is not None:
                evt["event_start"] = evt["event_start"].replace(tzinfo=tz)
            if evt["event_end"] is not None:
                evt["event_end"] = evt["event_end"].replace(tzinfo=tz)

    # Build CSV contents
    deployments_csv = _build_deployments_csv(deployments, tz)
    media_csv, media_entries = _build_media_csv(
        images, deployment_ids, camera_identifiers, tz, include_media,
    )
    observations_csv, observed_species = _build_observations_csv(
        media_entries, taxonomy_lookup, get_model(project.classification_model).name, project.detection_threshold,
        project.classification_thresholds, tz,
        event_assignments=event_assignments,
    )
    datapackage_json = _build_datapackage_json(
        project, deployments, media_entries, observed_species, taxonomy_lookup, tz,
    )

    # Assemble ZIP in memory
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("datapackage.json", datapackage_json)
        zf.writestr("deployments.csv", deployments_csv)
        zf.writestr("media.csv", media_csv)
        zf.writestr("observations.csv", observations_csv)

        # Add thumbnails if requested
        if include_media:
            from utils.image_processing import apply_privacy_blur

            storage_client = StorageClient()
            for entry in media_entries:
                image = entry["image"]
                if not image.thumbnail_path:
                    continue
                try:
                    thumb_data = storage_client.download_fileobj(BUCKET_THUMBNAILS, image.thumbnail_path)

                    # Apply privacy blur to the categories the project blurs
                    blur_cats = project.blur_categories()
                    if blur_cats:
                        blur_regions = [
                            d.bbox for d in image.detections
                            if d.category in blur_cats
                            and d.confidence >= project.detection_threshold
                        ]
                        thumb_data = apply_privacy_blur(thumb_data, blur_regions)

                    zf.writestr(f"media/{entry['unique_filename']}", thumb_data)
                except Exception as e:
                    logger.warning(
                        "Failed to download thumbnail, skipping",
                        image_uuid=image.uuid,
                        thumbnail_path=image.thumbnail_path,
                        error=str(e),
                    )

    zip_buffer.seek(0)

    today = date.today().isoformat()
    filename = f"camtrap-dp-{_slugify(project.name)}-{today}.zip"

    logger.info(
        "CamTrap DP export complete",
        project_id=project_id,
        num_media=len(media_entries),
        num_species=len(observed_species),
        zip_size_mb=round(zip_buffer.getbuffer().nbytes / 1024 / 1024, 2),
    )

    return Response(
        content=zip_buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


def _build_observation_rows(
    images: list,
    camera_names: Dict[int, str],
    sites_by_deployment: Dict[int, tuple],
    taxonomy_lookup: Dict[str, dict],
    names: Dict[str, str],
    classifier: str,
    detection_threshold: float,
    classification_thresholds: Optional[Dict[str, Any]],
    tz: ZoneInfo,
) -> tuple:
    """
    Build observation data as (headers, rows) for export in any tabular format.

    One row per species per image, grouped by species (animals) or category
    (person/vehicle). Blank images get a single row with species="blank".

    `species` is the stored label, the stable key. `common_name` is the name
    the project shows for it (shared.label_names), in the project's language.

    `camera_id` is the device id (the physical camera). `site_id`/`site_name`
    are the place, resolved through the image's deployment; both are blank when
    the image has no resolved site.
    """
    headers = [
        "image_uuid", "filename", "datetime", "camera_id", "site_id", "site_name",
        "latitude", "longitude",
        "species", "common_name", "scientific_name", "count", "sex", "life_stage", "behavior",
        "max_confidence",
        "classification_method", "observation_comments", "is_verified",
        "image_tags",
    ]
    rows = []

    for image in images:
        ts = _parse_timestamp(image, tz)
        ts_str = _format_dt(ts)
        camera_name = camera_names.get(image.camera_id, "")
        site_id, site_name = sites_by_deployment.get(image.deployment_id, ("", ""))

        # The photo's own GPS reading, empty when it had none or an invalid one.
        lat, lon = "", ""
        if image.gps_lat is not None:
            lat, lon = image.gps_lat, image.gps_lon

        is_verified = "TRUE" if image.is_verified else "FALSE"
        has_observations = False

        if image.is_verified:
            for ho in image.human_observations:
                has_observations = True
                tax = taxonomy_lookup.get(ho.species, {})
                sci_name = tax.get("scientific_name") or ho.species

                rows.append([
                    image.uuid, image.filename, ts_str, camera_name, site_id, site_name,
                    lat, lon,
                    ho.species, display_name(ho.species, names), sci_name,
                    ho.count, ho.sex, ho.life_stage, ho.behavior,
                    "",
                    "human", "Human identification", is_verified,
                    ",".join(image.tags) if image.tags else "",
                ])
        else:
            groups: Dict[str, Dict[str, Any]] = {}

            for det in image.detections:
                if det.confidence < detection_threshold:
                    continue

                if det.category == "animal" and det.classifications:
                    cls = det.classifications[0]
                    if is_nothing_here(cls.species):
                        continue
                    cls_threshold = effective_classification_threshold(
                        classification_thresholds, cls.species,
                    )
                    if cls.confidence >= cls_threshold:
                        species = cls.species
                        confidence = cls.confidence
                        classified_by = f"MegaDetector v1000 + {classifier}"
                    else:
                        # Sub-threshold classification: degrade to a raw
                        # animal detection without a species label.
                        species = det.category
                        confidence = det.confidence
                        classified_by = "MegaDetector v1000"
                else:
                    species = det.category
                    confidence = det.confidence
                    classified_by = "MegaDetector v1000"

                if species not in groups:
                    groups[species] = {"count": 0, "max_confidence": 0.0, "classified_by": classified_by}
                groups[species]["count"] += 1
                groups[species]["max_confidence"] = max(groups[species]["max_confidence"], confidence)

            for species, data in groups.items():
                has_observations = True
                tax = taxonomy_lookup.get(species, {})
                sci_name = tax.get("scientific_name") or ""

                rows.append([
                    image.uuid, image.filename, ts_str, camera_name, site_id, site_name,
                    lat, lon,
                    species, display_name(species, names), sci_name,
                    data["count"], "unknown", "unknown", "unknown",
                    round(data["max_confidence"], 6),
                    "machine", f"{data['classified_by']}, not reviewed", is_verified,
                    ",".join(image.tags) if image.tags else "",
                ])

        if not has_observations:
            if image.is_verified:
                blank_method = "human"
                blank_comments = "Human identification"
            else:
                blank_method = "machine"
                blank_comments = "MegaDetector v1000, not reviewed"

            rows.append([
                image.uuid, image.filename, ts_str, camera_name, site_id, site_name,
                lat, lon,
                "blank", display_name("blank", names), "", "", "", "", "",
                "",
                blank_method, blank_comments, is_verified,
                ",".join(image.tags) if image.tags else "",
            ])

    return headers, rows


def _serialize_csv(headers: list, rows: list) -> str:
    output = io.StringIO()
    writer = SafeCsvWriter(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue()


def _serialize_tsv(headers: list, rows: list) -> str:
    output = io.StringIO()
    writer = SafeCsvWriter(output, delimiter="\t")
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue()


def _serialize_xlsx(headers: list, rows: list) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Observations"
    write_xlsx_rows(ws, [headers, *rows])
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


@router.get("/observations")
async def export_observations(
    project_id: int,
    format: str = Query("csv", pattern="^(csv|tsv|xlsx)$"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """
    Export project observations as CSV, TSV, or XLSX.

    One row per species per image, grouped by species (animals) or category
    (person/vehicle). Includes blank images, applies detection threshold.
    """
    if project_id not in accessible_project_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this project")

    site_scope = await get_allowed_site_ids(current_user, project_id, db)

    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    server_tz = await get_server_timezone(db)
    tz = ZoneInfo(server_tz)

    taxonomy_lookup = await load_taxonomy_lookup(db, project)

    cam_result = await db.execute(
        select(Camera.id, Camera.device_id).where(Camera.project_id == project_id)
    )
    camera_names = {row.id: row.device_id for row in cam_result.all()}

    # deployment_id -> (site_id, site_name). Each observation reaches its place
    # through the image's deployment, so a moved camera reports the right site.
    from shared.models import Deployment, Site
    dep_site_result = await db.execute(
        select(Deployment.id, Site.id, Site.name)
        .join(Site, Deployment.site_id == Site.id)
        .join(Camera, Deployment.camera_id == Camera.id)
        .where(Camera.project_id == project_id)
    )
    sites_by_deployment = {
        row[0]: (row[1], row[2]) for row in dep_site_result.all()
    }

    images_query = (
        select(Image)
        .join(Camera)
        .where(
            and_(
                Camera.project_id == project_id,
                Image.status == "classified",
                Image.is_hidden == False,
            )
        )
        .options(
            selectinload(Image.detections).selectinload(Detection.classifications),
            selectinload(Image.human_observations),
        )
        .order_by(Image.captured_at)
    )
    if site_scope is not None:
        images_query = images_query.where(site_image_clause(site_scope))
    images_result = await db.execute(images_query)
    images = images_result.scalars().unique().all()

    logger.info(
        "Starting observations export",
        project_id=project_id,
        format=format,
        num_images=len(images),
    )

    headers, rows = _build_observation_rows(
        images, camera_names, sites_by_deployment, taxonomy_lookup,
        label_names(project.classification_model, project.label_language),
        get_model(project.classification_model).name,
        project.detection_threshold, project.classification_thresholds, tz,
    )

    today = date.today().isoformat()
    slug = _slugify(project.name)

    if format == "xlsx":
        content = _serialize_xlsx(headers, rows)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="observations-{slug}-{today}.xlsx"'},
        )
    elif format == "tsv":
        content = _serialize_tsv(headers, rows)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/tab-separated-values",
            headers={"Content-Disposition": f'attachment; filename="observations-{slug}-{today}.tsv"'},
        )
    else:
        content = _serialize_csv(headers, rows)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="observations-{slug}-{today}.csv"'},
        )


# ---------------------------------------------------------------------------
# Cameras export (CSV, TSV, XLSX). One row per camera with identity columns,
# the operational snapshot from the last health report, and one column per
# unique custom_fields key seen in the project. The CSV identity columns
# mirror the bulk-import shape so a snapshot round-trips through Import CSV.
# ---------------------------------------------------------------------------


def _localize_naive(dt: Optional[datetime], tz: ZoneInfo) -> Optional[str]:
    """Localize a naive camera-clock datetime under the server tz and return ISO 8601."""
    if dt is None:
        return None
    return dt.replace(tzinfo=tz).isoformat()


async def _build_camera_rows(
    db: AsyncSession,
    project_id: int,
    tz: ZoneInfo,
    site_scope: Optional[List[int]] = None,
) -> tuple[list, list]:
    cameras_query = (
        select(Camera)
        .where(Camera.project_id == project_id, Camera.is_placeholder.is_(False))
        .order_by(Camera.device_id)
    )
    if site_scope is not None:
        cameras_query = cameras_query.where(cameras_current_site_clause(site_scope))
    cameras = (await db.execute(cameras_query)).scalars().all()

    camera_ids = [c.id for c in cameras]
    recency = await fetch_camera_recency(db, camera_ids)
    last_maintenance_map: Dict[int, date] = {}
    if camera_ids:
        maintenance_rows = await db.execute(
            select(CameraMaintenanceEvent.camera_id, func.max(CameraMaintenanceEvent.event_date))
            .where(CameraMaintenanceEvent.camera_id.in_(camera_ids))
            .group_by(CameraMaintenanceEvent.camera_id)
        )
        last_maintenance_map = {cam_id: d for cam_id, d in maintenance_rows.all()}

    custom_keys = sorted({
        key
        for c in cameras
        if isinstance(c.custom_fields, dict)
        for key in c.custom_fields.keys()
    })

    headers = [
        'CameraID', 'Notes', 'Tags', 'SimExpiryDate',
        'Manufacturer', 'Model', 'HardwareRevision',
        'Status', 'BatteryPercent', 'SignalQuality', 'SDUsedPercent',
        'TemperatureC', 'LastReportTimestamp', 'LastImageTimestamp',
        'LocationLat', 'LocationLon',
        'InstalledAt', 'LastServiceDate', 'CreatedAt',
    ] + custom_keys

    rows: list = []
    for camera in cameras:
        health = camera.config.get('last_health_report', {}) if camera.config else {}
        gps = camera.config.get('gps_from_report') if camera.config else None
        last_captured = recency.last_captured.get(camera.id)
        last_reported = recency.last_reported.get(camera.id)
        last_maintenance = last_maintenance_map.get(camera.id)
        custom = camera.custom_fields if isinstance(camera.custom_fields, dict) else {}

        row = [
            camera.device_id or '',
            camera.notes or '',
            ','.join(camera.tags) if camera.tags else '',
            camera.sim_expiry_date.isoformat() if camera.sim_expiry_date else '',
            camera.manufacturer or '',
            camera.model or '',
            camera.hardware_revision or '',
            camera_status(
                recency.last_report_arrival.get(camera.id),
                recency.last_image_arrival.get(camera.id),
                retired_at=camera.retired_at,
            ),
            health.get('battery_percentage', '') if health else '',
            health.get('signal_quality', '') if health else '',
            (
                f"{round(health['sd_utilization_percentage'], 1)}"
                if health and health.get('sd_utilization_percentage') is not None
                else ''
            ),
            health.get('temperature') if health and health.get('temperature') is not None else '',
            _localize_naive(last_reported, tz) or '',
            _localize_naive(last_captured, tz) or '',
            gps['lat'] if isinstance(gps, dict) and gps.get('lat') is not None else '',
            gps['lon'] if isinstance(gps, dict) and gps.get('lon') is not None else '',
            camera.installed_at.isoformat() if camera.installed_at else '',
            last_maintenance.isoformat() if last_maintenance else '',
            camera.created_at.isoformat() if camera.created_at else '',
        ]
        for key in custom_keys:
            value = custom.get(key, '')
            row.append(value if value is not None else '')
        rows.append(row)

    return headers, rows


@router.get("/cameras")
async def export_cameras(
    project_id: int,
    format: str = Query("csv", pattern="^(csv|tsv|xlsx)$"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """Export every camera in a project as CSV, TSV, or XLSX."""
    if project_id not in accessible_project_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this project")

    site_scope = await get_allowed_site_ids(current_user, project_id, db)

    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    tz = ZoneInfo(await get_server_timezone(db))

    headers, rows = await _build_camera_rows(db, project_id, tz, site_scope)

    today = date.today().isoformat()
    slug = _slugify(project.name)

    if format == "xlsx":
        content = _serialize_xlsx(headers, rows)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="cameras-{slug}-{today}.xlsx"'},
        )
    elif format == "tsv":
        content = _serialize_tsv(headers, rows)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/tab-separated-values",
            headers={"Content-Disposition": f'attachment; filename="cameras-{slug}-{today}.tsv"'},
        )
    else:
        # BOM keeps Excel happy when double-clicked.
        content = _serialize_csv(headers, rows)
        return Response(
            content=content.encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="cameras-{slug}-{today}.csv"'},
        )


# ---------------------------------------------------------------------------
# Service visits export (one row per logged maintenance event)
# ---------------------------------------------------------------------------


async def _build_maintenance_rows(
    db: AsyncSession, project_id: int, tz: ZoneInfo
) -> tuple[list, list]:
    """One row per service event of the project, newest first per camera.

    Admin-only data, so no site scope is applied (admins are project-wide).
    """
    from routers.service import ACTION_LABELS

    performer = aliased(User)
    logger_user = aliased(User)
    result = await db.execute(
        select(
            Camera.device_id,
            CameraMaintenanceEvent.event_date,
            CameraMaintenanceEvent.action_types,
            performer.email,
            CameraMaintenanceEvent.note,
            logger_user.email,
            CameraMaintenanceEvent.created_at,
        )
        .join(Camera, Camera.id == CameraMaintenanceEvent.camera_id)
        .outerjoin(performer, performer.id == CameraMaintenanceEvent.performed_by_user_id)
        .outerjoin(logger_user, logger_user.id == CameraMaintenanceEvent.created_by_user_id)
        .where(Camera.project_id == project_id)
        .order_by(
            Camera.device_id,
            CameraMaintenanceEvent.event_date.desc(),
            CameraMaintenanceEvent.id.desc(),
        )
    )

    headers = [
        'CameraID', 'EventDate', 'Actions', 'PerformedBy', 'Note', 'LoggedBy', 'LoggedAt',
    ]
    rows: list = []
    for device_id, event_date, action_types, performed_by, note, logged_by, created_at in result.all():
        actions = '; '.join(ACTION_LABELS.get(a, a) for a in (action_types or []))
        rows.append([
            device_id or '',
            event_date.isoformat() if event_date else '',
            actions,
            performed_by or '',
            note or '',
            logged_by or '',
            created_at.astimezone(tz).isoformat() if created_at else '',
        ])
    return headers, rows


@router.get("/maintenance")
async def export_maintenance(
    project_id: int,
    format: str = Query("csv", pattern="^(csv|tsv|xlsx)$"),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """Export every logged service visit in a project (project admin only)."""
    from auth.permissions import can_admin_project
    if not await can_admin_project(current_user, project_id, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Project admin access required for project {project_id}",
        )

    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    tz = ZoneInfo(await get_server_timezone(db))

    headers, rows = await _build_maintenance_rows(db, project_id, tz)

    today = date.today().isoformat()
    slug = _slugify(project.name)

    if format == "xlsx":
        content = _serialize_xlsx(headers, rows)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="service-visits-{slug}-{today}.xlsx"'},
        )
    elif format == "tsv":
        content = _serialize_tsv(headers, rows)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/tab-separated-values",
            headers={"Content-Disposition": f'attachment; filename="service-visits-{slug}-{today}.tsv"'},
        )
    else:
        content = _serialize_csv(headers, rows)
        return Response(
            content=content.encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="service-visits-{slug}-{today}.csv"'},
        )


# ---------------------------------------------------------------------------
# Spatial export (GeoJSON, Shapefile, GeoPackage)
# ---------------------------------------------------------------------------


def _build_spatial_layers(
    deployment_rows: list,
    site_buckets: Dict[Any, dict],
    taxonomy_lookup: Dict[str, dict],
    names: Dict[str, str],
) -> Dict[str, list]:
    """
    Build three spatial layers from project data.

    Returns a dict with keys "deployments", "sites", and "species_summary".
    Each value is a list of feature dicts with "lon", "lat", and
    "properties" keys.

    The sites and species_summary layers come from the site buckets of
    fetch_site_buckets (one point per site at the site location, the same
    pooled numbers the Insights map shows). Deployments keep their own rows.
    """
    from shared.independence_filter import NON_WILDLIFE_LABELS

    # --- Deployments layer: one feature per deployment row ---
    deployments = []
    for row in deployment_rows:
        deployments.append({
            "lon": float(row.lon) if row.lon is not None else 0.0,
            "lat": float(row.lat) if row.lat is not None else 0.0,
            "properties": {
                "camera_id": row.camera_name,
                "site_id": row.site_id,
                "site_name": row.site_name or "",
                "deployment_id": row.deployment_number,
                "start_date": row.start_date.isoformat() if row.start_date else "",
                "end_date": row.end_date.isoformat() if row.end_date else "",
                "trap_nights": row.trap_nights,
                "detection_count": row.detection_count,
                "detection_rate_per_100": round(float(row.detection_rate_per_100), 2),
            },
        })

    # --- Sites layer: one feature per site, pooled over its deployments ---
    # Species richness counts real species only, same rule as the Insights
    # map (NON_WILDLIFE_LABELS drops person, vehicle and empty).
    # last_date is blank while any of the site's deployments is still active.
    sites = []
    for site_id, b in site_buckets.items():
        trap_nights = b["trap_nights"]
        rate = (b["detections"] / trap_nights * 100) if trap_nights > 0 else 0.0
        richness = sum(
            1 for species in b["species_counts"]
            if species not in NON_WILDLIFE_LABELS
        )
        sites.append({
            "lon": float(b["lon"]),
            "lat": float(b["lat"]),
            "properties": {
                "site_id": site_id,
                "site_name": b["site_name"],
                "deployment_count": b["deployments"],
                "first_date": b["first"].isoformat() if b["first"] else "",
                "last_date": (
                    "" if b["has_active"] or b["last_end"] is None
                    else b["last_end"].isoformat()
                ),
                "trap_nights": trap_nights,
                "detection_count": b["detections"],
                "detection_rate_per_100": round(rate, 2),
                "species_richness": richness,
            },
        })

    # --- Species summary layer: one feature per site and species ---
    # Species keys are lowercased by pool_map_rows, so the taxonomy lookup
    # is matched case-insensitively.
    sci_names = {
        name.lower(): info.get("scientific_name", "")
        for name, info in taxonomy_lookup.items()
    }
    species_summary = []
    for site_id, b in site_buckets.items():
        trap_nights = b["trap_nights"]
        for species, count in sorted(b["species_counts"].items()):
            rate = (count / trap_nights * 100) if trap_nights > 0 else 0.0
            species_summary.append({
                "lon": float(b["lon"]),
                "lat": float(b["lat"]),
                "properties": {
                    "site_id": site_id,
                    "site_name": b["site_name"],
                    "species": species,
                    "common_name": display_name(species, names),
                    "scientific_name": sci_names.get(species, ""),
                    "total_count": count,
                    "detection_rate_per_100": round(rate, 2),
                },
            })

    return {
        "deployments": deployments,
        "sites": sites,
        "species_summary": species_summary,
    }


def _serialize_spatial_geojson(layers: Dict[str, list]) -> str:
    """Serialize spatial layers as a single GeoJSON FeatureCollection.

    Each feature has a "layer" property to distinguish deployments,
    observations, and species_summary.
    """
    all_features = []
    for layer_name, features in layers.items():
        for feat in features:
            props = dict(feat["properties"])
            props["layer"] = layer_name
            all_features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [feat["lon"], feat["lat"]],
                },
                "properties": props,
            })
    return json.dumps({
        "type": "FeatureCollection",
        "features": all_features,
    }, indent=2)


def _serialize_spatial_shapefile(layers: Dict[str, list]) -> bytes:
    """
    Serialize spatial layers as a ZIP containing three shapefiles.

    Uses pyshp (imported as ``shapefile``) to write .shp/.shx/.dbf
    buffers and adds a .prj file for WGS84.
    """
    import shapefile

    WGS84_PRJ = (
        'GEOGCS["GCS_WGS_1984",'
        'DATUM["D_WGS_1984",'
        'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
        'PRIMEM["Greenwich",0.0],'
        'UNIT["Degree",0.0174532925199433]]'
    )

    # Field definitions per layer.
    # Each entry: (short_name, field_type, size, decimal)
    layer_fields = {
        "deployments": [
            ("cam_id",    "C", 80,  0),
            ("site_id",   "N", 10,  0),
            ("site_name", "C", 80,  0),
            ("deploy_id", "N", 10,  0),
            ("start_date","C", 10,  0),
            ("end_date",  "C", 10,  0),
            ("trap_night","N", 10,  0),
            ("det_count", "N", 10,  0),
            ("det_rate",  "N", 10,  2),
        ],
        "sites": [
            ("site_id",   "N", 10,  0),
            ("site_name", "C", 80,  0),
            ("n_deploys", "N", 10,  0),
            ("first_date","C", 10,  0),
            ("last_date", "C", 10,  0),
            ("trap_night","N", 10,  0),
            ("det_count", "N", 10,  0),
            ("det_rate",  "N", 10,  2),
            ("n_species", "N", 10,  0),
        ],
        "species_summary": [
            ("site_id",   "N", 10,  0),
            ("site_name", "C", 80,  0),
            ("species",   "C", 80,  0),
            ("com_name",  "C", 80,  0),
            ("sci_name",  "C", 100, 0),
            ("total_cnt", "N", 10,  0),
            ("det_rate",  "N", 10,  2),
        ],
    }

    # Map from full property names to short field names, per layer
    property_keys = {
        "deployments": [
            "camera_id", "site_id", "site_name", "deployment_id",
            "start_date", "end_date",
            "trap_nights", "detection_count", "detection_rate_per_100",
        ],
        "sites": [
            "site_id", "site_name", "deployment_count",
            "first_date", "last_date",
            "trap_nights", "detection_count", "detection_rate_per_100",
            "species_richness",
        ],
        "species_summary": [
            "site_id", "site_name", "species", "common_name", "scientific_name",
            "total_count", "detection_rate_per_100",
        ],
    }

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for layer_name, features in layers.items():
            shp_buf = io.BytesIO()
            shx_buf = io.BytesIO()
            dbf_buf = io.BytesIO()
            w = shapefile.Writer(shp=shp_buf, shx=shx_buf, dbf=dbf_buf)
            w.shapeType = shapefile.POINT

            for fname, ftype, fsize, fdecimal in layer_fields[layer_name]:
                w.field(fname, ftype, size=fsize, decimal=fdecimal)

            keys = property_keys[layer_name]
            for feat in features:
                w.point(feat["lon"], feat["lat"])
                record_values = [feat["properties"].get(k, "") for k in keys]
                # Ensure values are the right type for numeric fields
                coerced = []
                for val, (_, ftype, _, _) in zip(record_values, layer_fields[layer_name]):
                    if ftype == "N" and val == "":
                        coerced.append(0)
                    else:
                        coerced.append(val)
                w.record(*coerced)

            w.close()

            zf.writestr(f"{layer_name}.shp", shp_buf.getvalue())
            zf.writestr(f"{layer_name}.shx", shx_buf.getvalue())
            zf.writestr(f"{layer_name}.dbf", dbf_buf.getvalue())
            zf.writestr(f"{layer_name}.prj", WGS84_PRJ)
            # The text is written as UTF-8. Without this file a GIS program
            # guesses another encoding and shows "Ã‰quidÃ©" for "Équidé".
            zf.writestr(f"{layer_name}.cpg", "UTF-8")

    return zip_buf.getvalue()


def _make_gpkg_point(lon: float, lat: float) -> bytes:
    """
    Build a GeoPackage binary geometry for a Point (EPSG:4326).

    Layout (29 bytes total):
      - 'GP' magic (2 bytes)
      - version 0 (1 byte)
      - flags 1 = little-endian, no envelope (1 byte)
      - SRID 4326 (4 bytes, int32 LE)
      - WKB Point: byte-order 1, type 1, X=lon, Y=lat
    """
    header = b'GP' + struct.pack('<BBi', 0, 1, 4326)
    wkb = struct.pack('<BI2d', 1, 1, lon, lat)
    return header + wkb


def _serialize_spatial_geopackage(layers: Dict[str, list]) -> bytes:
    """
    Serialize spatial layers as a GeoPackage (.gpkg) file.

    Creates an in-memory SQLite database conforming to the GeoPackage
    standard, writes it to a temporary file, and returns the bytes.
    """
    import os
    import tempfile

    WGS84_WKT = (
        'GEOGCS["WGS 84",DATUM["WGS_1984",'
        'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
        'PRIMEM["Greenwich",0.0],'
        'UNIT["Degree",0.0174532925199433]]'
    )

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".gpkg")
    os.close(tmp_fd)

    try:
        conn = sqlite3.connect(tmp_path)
        conn.execute("PRAGMA application_id = 1196444487")  # 'GPKG'
        conn.execute("PRAGMA user_version = 10200")  # GeoPackage 1.2

        conn.execute("""
            CREATE TABLE gpkg_spatial_ref_sys (
                srs_name TEXT NOT NULL,
                srs_id INTEGER NOT NULL PRIMARY KEY,
                organization TEXT NOT NULL,
                organization_coordsys_id INTEGER NOT NULL,
                definition TEXT NOT NULL,
                description TEXT
            )
        """)
        conn.execute(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            ("Undefined Cartesian", -1, "NONE", -1, "undefined", None),
        )
        conn.execute(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            ("Undefined Geographic", 0, "NONE", 0, "undefined", None),
        )
        conn.execute(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            ("WGS 84", 4326, "EPSG", 4326, WGS84_WKT, "WGS 84"),
        )

        conn.execute("""
            CREATE TABLE gpkg_contents (
                table_name TEXT NOT NULL PRIMARY KEY,
                data_type TEXT NOT NULL DEFAULT 'features',
                identifier TEXT UNIQUE,
                description TEXT DEFAULT '',
                last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
                srs_id INTEGER,
                CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id)
                    REFERENCES gpkg_spatial_ref_sys(srs_id)
            )
        """)

        conn.execute("""
            CREATE TABLE gpkg_geometry_columns (
                table_name TEXT NOT NULL,
                column_name TEXT NOT NULL,
                geometry_type_name TEXT NOT NULL,
                srs_id INTEGER NOT NULL,
                z TINYINT NOT NULL,
                m TINYINT NOT NULL,
                CONSTRAINT pk_gc PRIMARY KEY (table_name, column_name),
                CONSTRAINT fk_gc_tn FOREIGN KEY (table_name)
                    REFERENCES gpkg_contents(table_name),
                CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id)
                    REFERENCES gpkg_spatial_ref_sys(srs_id)
            )
        """)

        # Column definitions per layer: (col_name, sql_type)
        layer_columns = {
            "deployments": [
                ("camera_id", "TEXT"),
                ("site_id", "INTEGER"),
                ("site_name", "TEXT"),
                ("deployment_id", "INTEGER"),
                ("start_date", "TEXT"),
                ("end_date", "TEXT"),
                ("trap_nights", "INTEGER"),
                ("detection_count", "INTEGER"),
                ("detection_rate_per_100", "REAL"),
            ],
            "sites": [
                ("site_id", "INTEGER"),
                ("site_name", "TEXT"),
                ("deployment_count", "INTEGER"),
                ("first_date", "TEXT"),
                ("last_date", "TEXT"),
                ("trap_nights", "INTEGER"),
                ("detection_count", "INTEGER"),
                ("detection_rate_per_100", "REAL"),
                ("species_richness", "INTEGER"),
            ],
            "species_summary": [
                ("site_id", "INTEGER"),
                ("site_name", "TEXT"),
                ("species", "TEXT"),
                ("common_name", "TEXT"),
                ("scientific_name", "TEXT"),
                ("total_count", "INTEGER"),
                ("detection_rate_per_100", "REAL"),
            ],
        }

        for layer_name, features in layers.items():
            columns = layer_columns[layer_name]
            col_defs = ", ".join(f"{name} {typ}" for name, typ in columns)
            conn.execute(f"""
                CREATE TABLE "{layer_name}" (
                    fid INTEGER PRIMARY KEY AUTOINCREMENT,
                    geom BLOB,
                    {col_defs}
                )
            """)

            # Compute bounding box
            if features:
                min_x = min(f["lon"] for f in features)
                max_x = max(f["lon"] for f in features)
                min_y = min(f["lat"] for f in features)
                max_y = max(f["lat"] for f in features)
            else:
                min_x = max_x = min_y = max_y = 0.0

            conn.execute(
                "INSERT INTO gpkg_contents (table_name, data_type, identifier, "
                "description, min_x, min_y, max_x, max_y, srs_id) "
                "VALUES (?, 'features', ?, '', ?, ?, ?, ?, 4326)",
                (layer_name, layer_name, min_x, min_y, max_x, max_y),
            )
            conn.execute(
                "INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', 'POINT', 4326, 0, 0)",
                (layer_name,),
            )

            # Insert features
            col_names = [name for name, _ in columns]
            placeholders = ", ".join(["?"] * (1 + len(col_names)))
            insert_sql = (
                f'INSERT INTO "{layer_name}" (geom, {", ".join(col_names)}) '
                f"VALUES ({placeholders})"
            )
            for feat in features:
                geom_blob = _make_gpkg_point(feat["lon"], feat["lat"])
                values = [feat["properties"].get(c, "") for c in col_names]
                conn.execute(insert_sql, [geom_blob] + values)

        conn.commit()
        conn.close()

        with open(tmp_path, "rb") as f:
            data = f.read()
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

    return data


@router.get("/spatial")
async def export_spatial(
    project_id: int,
    format: str = Query("geojson", pattern="^(geojson|shapefile|gpkg)$"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
) -> Response:
    """
    Export spatial data as GeoJSON, Shapefile (ZIP), or GeoPackage.

    Produces three layers -- deployments, sites, and species_summary --
    suitable for loading into QGIS, ArcGIS, or other GIS tools. Sites and
    species_summary carry one point per site with the same pooled numbers
    as the Insights map; per-observation rows with their own GPS stay in
    the observations CSV export.
    """
    if project_id not in accessible_project_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No access to this project",
        )

    site_scope = await get_allowed_site_ids(current_user, project_id, db)

    project_result = await db.execute(select(Project).where(Project.id == project_id))
    project = project_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    taxonomy_lookup = await load_taxonomy_lookup(db, project)

    # One bucket per site with the pooled numbers the Insights map shows,
    # from the shared helper, so the export and the map always agree.
    from routers.statistics import fetch_site_buckets
    site_buckets = await fetch_site_buckets(
        db,
        project_ids=[project_id],
        site_id_list=site_scope,
        project_id=project_id,
    )

    # Query deployment data with detection counts
    scope_sql = " AND cdp.site_id = ANY(:scope)" if site_scope is not None else ""
    deployment_sql = text(f"""
        WITH dep_info AS (
            SELECT cdp.id,
                   cdp.camera_id,
                   c.device_id AS camera_name,
                   cdp.site_id,
                   s.name AS site_name,
                   cdp.deployment_number AS deployment_number,
                   cdp.start_date,
                   cdp.end_date,
                   ST_X(cdp.location::geometry) AS lon,
                   ST_Y(cdp.location::geometry) AS lat,
                   ST_X(s.location::geometry) AS site_lon,
                   ST_Y(s.location::geometry) AS site_lat,
                   {effort.days_sql("cdp")} AS trap_nights
            FROM deployments cdp
            JOIN cameras c ON cdp.camera_id = c.id
            LEFT JOIN sites s ON s.id = cdp.site_id
            WHERE c.project_id = :project_id{scope_sql}
        ),
        dep_det_counts AS (
            -- Count detections per deployment, applying both the detection
            -- threshold and the per-species classification threshold.
            -- Person/vehicle detections only need the detection threshold;
            -- animal detections also need the classification to pass.
            SELECT di.id AS dep_id,
                   COUNT(d.id) FILTER (WHERE
                       d.id IS NOT NULL
                       AND (
                           d.category IN ('person', 'vehicle')
                           OR {visible_classification_sql()}
                       )
                   ) AS det_count
            FROM dep_info di
            JOIN cameras c ON di.camera_id = c.id
            JOIN projects p ON c.project_id = p.id
            LEFT JOIN images i
                ON i.deployment_id = di.id
                AND i.status = 'classified'
                AND i.is_hidden = FALSE
            LEFT JOIN detections d
                ON d.image_id = i.id
                AND d.confidence >= :detection_threshold
            LEFT JOIN classifications cl ON cl.detection_id = d.id
            GROUP BY di.id
        )
        SELECT di.*,
               COALESCE(dc.det_count, 0) AS detection_count,
               CASE
                   WHEN di.trap_nights > 0
                   THEN (COALESCE(dc.det_count, 0)::float / di.trap_nights) * 100
                   ELSE 0.0
               END AS detection_rate_per_100
        FROM dep_info di
        LEFT JOIN dep_det_counts dc ON dc.dep_id = di.id
        ORDER BY di.camera_name, di.start_date
    """)
    spatial_params: Dict[str, Any] = {
        "project_id": project_id,
        "detection_threshold": project.detection_threshold,
    }
    if site_scope is not None:
        spatial_params["scope"] = site_scope
    dep_result = await db.execute(deployment_sql, spatial_params)
    deployment_rows = dep_result.all()

    logger.info(
        "Starting spatial export",
        project_id=project_id,
        format=format,
        num_sites=len(site_buckets),
        num_deployments=len(deployment_rows),
    )

    layers = _build_spatial_layers(
        deployment_rows, site_buckets, taxonomy_lookup,
        label_names(project.classification_model, project.label_language),
    )

    today = date.today().isoformat()
    slug = _slugify(project.name)

    if format == "shapefile":
        content = _serialize_spatial_shapefile(layers)
        return Response(
            content=content,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="spatial-{slug}-{today}.zip"'
            },
        )
    elif format == "gpkg":
        content = _serialize_spatial_geopackage(layers)
        return Response(
            content=content,
            media_type="application/geopackage+sqlite3",
            headers={
                "Content-Disposition": f'attachment; filename="spatial-{slug}-{today}.gpkg"'
            },
        )
    else:
        content = _serialize_spatial_geojson(layers)
        return Response(
            content=content.encode("utf-8"),
            media_type="application/geo+json",
            headers={
                "Content-Disposition": f'attachment; filename="spatial-{slug}-{today}.geojson"'
            },
        )
