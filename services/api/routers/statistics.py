"""
Statistics endpoints for dashboard metrics and charts.
"""
import asyncio
import dataclasses
from dataclasses import dataclass, field
from typing import List, Literal, Optional, Any, Dict, Tuple
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc, text, exists
from pydantic import BaseModel

from shared.models import User, Image, Camera, Detection, Classification, Project, HumanObservation, ServerSettings, Deployment, Site
from shared.classification_threshold import (
    classification_passes_threshold,
    CLASSIFICATION_THRESHOLD_FILTER_SQL,
    effective_classification_threshold,
)
from shared import effort
from shared.database import get_async_session
from shared.label_names import display_name, label_names
from shared.label_source import DEFAULT_LABEL_SOURCE, LabelSource, label_scope
from auth.users import current_verified_user
from auth.permissions import require_project_admin_access
from auth.project_access import (
    get_accessible_project_ids,
    narrow_to_project,
    get_site_scope_or_400,
)
from utils.preferred_counts import (
    get_preferred_species_counts,
    get_preferred_unique_species,
    get_preferred_total_species_count,
    get_preferred_hourly_activity,
    get_preferred_daily_trend,
    get_preferred_species_first_dates,
    get_naive_occupancy,
    build_site_detection_matrix,
    build_site_detection_history,
    get_preferred_species_detection_times,
)
from utils.occupancy_model import fit_single_season_occupancy
from utils.activity_analysis import (
    BOOTSTRAP_REPS,
    KDE_GRID_SAMPLES,
    SunBands,
    bootstrap_overlap_ci,
    classify_diel,
    estimator_label,
    fit_circular_kde,
    sample_size_warning,
)
from utils.sun_time import (
    compute_anchor_bands,
    compute_anchors,
    compute_sun_bands,
    per_date_sun_phases,
    reference_date_for_sun,
    transform_to_sun_time,
)
from utils.performance_pairing import EMPTY, pair_image_labels
from utils.site_scope import site_image_clause, cameras_at_sites_clause, intersect_scope
from utils.spreadsheet import safe_cell
from utils.detection_filtering import (
    has_visible_animal,
    has_visible_person_or_vehicle,
)
from utils.timeline import get_deployment_timeline
from utils.rate_trend import (
    MAX_SPECIES_LINES,
    Granularity,
    effort_span,
    fetch_place_nights,
    pick_granularity,
    trend_series,
)
from shared.independence_filter import (
    get_independent_species_counts,
    get_independent_hourly_activity,
    get_independent_daily_trend,
    get_independent_detection_rate_counts,
    get_independent_place_daily_counts,
    get_group_size_distribution,
    summarize_group_sizes,
)
from utils.server_time import get_server_timezone


router = APIRouter(prefix="/api/statistics", tags=["statistics"])


def _parse_id_list(raw: Optional[str]) -> Optional[List[int]]:
    """Parse a comma-separated id string into a list of ints, or None."""
    if not raw:
        return None
    return [int(x.strip()) for x in raw.split(',') if x.strip()]


# Moved to utils/site_scope.py so scope enforcement shares one clause;
# the local names keep the existing call sites unchanged.
_site_image_condition = site_image_clause
_cameras_at_sites_condition = cameras_at_sites_clause


async def _scoped_site_ids(
    current_user: User,
    project_id: Optional[int],
    db: AsyncSession,
    site_ids: Optional[str],
) -> Optional[List[int]]:
    """The effective site filter for a statistics endpoint.

    Intersects the caller's membership site scope with the requested CSV
    filter. None means no restriction from either side. Never returns an
    empty list: a disjoint intersection becomes [-1], which matches no
    site, so the endpoints' `if site_id_list` truthiness checks keep
    filtering instead of silently dropping the restriction.
    """
    scope = await get_site_scope_or_400(current_user, project_id, db)
    effective = intersect_scope(scope, _parse_id_list(site_ids))
    if effective == []:
        return [-1]
    return effective


def _source_param():
    """The labels query parameter, one definition for every statistic that
    counts animals. See shared/label_source.py for what the values mean."""
    return Query(
        DEFAULT_LABEL_SOURCE,
        description=(
            "Which labels to count. 'merged' (default) takes a person's labels "
            "where an image is verified and the AI's labels elsewhere. "
            "'verified' counts only what people entered. 'ai' counts the AI's "
            "labels on every image, verified ones included."
        ),
    )


async def _get_independence_interval(db: AsyncSession, project_id: Optional[int]) -> int:
    """Load independence interval for a single project. Returns 0 for cross-project views."""
    if project_id is None:
        return 0
    result = await db.execute(
        select(Project.independence_interval_minutes).where(Project.id == project_id)
    )
    return result.scalar_one_or_none() or 0


async def _server_now(db: AsyncSession) -> datetime:
    """
    Return the current wall-clock time in the server's declared timezone, as a naive
    datetime. Use this whenever constructing a bound that will be compared against
    Image.captured_at or CameraHealthReport.reported_at, both of which are stored
    naive and interpreted under ServerSettings.timezone.
    """
    tz = ZoneInfo(await get_server_timezone(db))
    return datetime.now(tz).replace(tzinfo=None)




class StatisticsOverview(BaseModel):
    """Dashboard overview statistics"""
    total_images: int
    total_cameras: int
    total_species: int
    images_today: int
    first_image_date: Optional[str]  # YYYY-MM-DD or null if no images
    last_image_date: Optional[str]  # YYYY-MM-DD or null if no images
    has_bulk_images: bool  # project has at least one bulk-uploaded image; gates the Images page Source filter


class TimelineDataPoint(BaseModel):
    """Data point for timeline chart"""
    date: str  # YYYY-MM-DD
    count: int


class SpeciesCount(BaseModel):
    """Species distribution data"""
    species: str
    # Sum of each event's MaxN, so "individuals", not sightings.
    count: int
    # How many independent events those individuals came from. Null when the
    # project has no independence interval, because then there is nothing to
    # group and every image stands alone, so an event count would just be an
    # image count wearing the wrong name.
    events: Optional[int] = None


class LastUpdateResponse(BaseModel):
    """Last update timestamp"""
    last_update: str | None  # ISO timestamp or null


@router.get(
    "/overview",
    response_model=StatisticsOverview,
)
async def get_overview(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get dashboard overview statistics (filtered by accessible projects)

    Args:
        accessible_project_ids: Project IDs accessible to user
        db: Database session
        current_user: Current authenticated user

    Returns:
        Overview statistics for dashboard
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    # Total images (filtered by project via camera, excluding hidden)
    img_conditions = [Camera.project_id.in_(accessible_project_ids), Image.is_hidden == False]
    if site_id_list:
        img_conditions.append(_site_image_condition(site_id_list))
    total_images_result = await db.execute(
        select(func.count(Image.id))
        .join(Camera)
        .where(and_(*img_conditions))
    )
    total_images = total_images_result.scalar_one()

    # Total cameras (filtered by project, and by site when a site filter is set)
    cam_conditions = [Camera.project_id.in_(accessible_project_ids), Camera.is_placeholder.is_(False)]
    if site_id_list:
        cam_conditions.append(_cameras_at_sites_condition(site_id_list))
    total_cameras_result = await db.execute(
        select(func.count(Camera.id))
        .where(and_(*cam_conditions))
    )
    total_cameras = total_cameras_result.scalar_one()

    # Total unique species (preferring human observations for verified images)
    total_species = await get_preferred_total_species_count(db, accessible_project_ids, site_ids=site_id_list)

    # Images today (filtered by project). "Today" is the server's local calendar day,
    # matching the naive captured_at convention.
    today_start = (await _server_now(db)).replace(hour=0, minute=0, second=0, microsecond=0)
    today_conditions = [
        Image.captured_at >= today_start,
        Camera.project_id.in_(accessible_project_ids),
        Image.is_hidden == False,
    ]
    if site_id_list:
        today_conditions.append(_site_image_condition(site_id_list))
    images_today_result = await db.execute(
        select(func.count(Image.id))
        .join(Camera)
        .where(and_(*today_conditions))
    )
    images_today = images_today_result.scalar_one()

    # First and last image dates (for date picker bounds)
    date_conditions = [Camera.project_id.in_(accessible_project_ids), Image.is_hidden == False]
    if site_id_list:
        date_conditions.append(_site_image_condition(site_id_list))
    first_image_result = await db.execute(
        select(func.min(func.date(Image.captured_at)))
        .join(Camera)
        .where(and_(*date_conditions))
    )
    first_image_date = first_image_result.scalar_one()

    last_image_result = await db.execute(
        select(func.max(func.date(Image.captured_at)))
        .join(Camera)
        .where(and_(*date_conditions))
    )
    last_image_date = last_image_result.scalar_one()

    # Whether the project has any bulk-uploaded image. Project-scoped (ignores the
    # camera filter) so the Images page Source filter shows or hides consistently
    # as cameras are toggled. EXISTS short-circuits and origin is indexed.
    has_bulk_result = await db.execute(
        select(
            exists().where(
                and_(
                    Image.camera_id == Camera.id,
                    Camera.project_id.in_(accessible_project_ids),
                    Image.origin == "bulk",
                )
            )
        )
    )
    has_bulk_images = bool(has_bulk_result.scalar())

    return StatisticsOverview(
        total_images=total_images,
        total_cameras=total_cameras,
        total_species=total_species,
        images_today=images_today,
        first_image_date=first_image_date.isoformat() if first_image_date else None,
        last_image_date=last_image_date.isoformat() if last_image_date else None,
        has_bulk_images=has_bulk_images,
    )


@router.get(
    "/images-timeline",
    response_model=List[TimelineDataPoint],
)
async def get_images_timeline(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    days: int = Query(30, ge=1, description="Number of days to look back"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Images per day up to today, filtered by accessible projects.

    Every day is in the list, with 0 for a day without images, so "the last
    seven" are the last seven days and not the last seven that had images. A
    day after today, from a camera with a wrong clock, is left out.

    Args:
        days: Number of days to look back, today not counted
        site_ids: Restrict to images taken at these sites, via their deployment
        accessible_project_ids: Project IDs accessible to user
        db: Database session
        current_user: Current authenticated user

    Returns:
        One data point per day, oldest first
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    # Calculate date range in the server's local calendar day (matches naive captured_at).
    today = (await _server_now(db)).replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = today - timedelta(days=days)

    # Query images grouped by date (filtered by project via camera)
    conditions = [
        Camera.project_id.in_(accessible_project_ids),
        Image.is_hidden == False,
        Image.captured_at >= start_date,
    ]
    # Resolved through the deployment so an image counts for the site its camera
    # stood at when it was taken, matching every other site filter in this file.
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    if site_id_list:
        conditions.append(
            Image.deployment_id.in_(
                select(Deployment.id).where(Deployment.site_id.in_(site_id_list))
            )
        )

    query = (
        select(
            func.date(Image.captured_at).label('date'),
            func.count(Image.id).label('count')
        )
        .join(Camera)
        .where(and_(*conditions))
        .group_by(func.date(Image.captured_at))
    )

    result = await db.execute(query)
    counts = {row.date: row.count for row in result.all()}

    calendar = [(start_date + timedelta(days=n)).date() for n in range(days + 1)]
    return [TimelineDataPoint(date=day.isoformat(), count=counts.get(day, 0)) for day in calendar]


@router.get(
    "/species-distribution",
    response_model=List[SpeciesCount],
)
async def get_species_distribution(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get species distribution, count-sorted, filtered by accessible projects.

    Prefers human observations for verified images, falls back to AI for unverified.

    Returns every species rather than a fixed top slice, so callers can cap the
    display themselves and still know the true total. The dashboard card filters
    to wildlife and shows the top ones; the insight pages read only the most
    detected. A project's distinct-species count is small, so the full list is
    cheap. The cap below is just a runaway guard.

    Args:
        accessible_project_ids: Project IDs accessible to user
        db: Database session
        current_user: Current authenticated user

    Returns:
        List of species with counts, most detected first
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    interval = await _get_independence_interval(db, project_id)

    # Well above any real project's distinct-species count.
    SPECIES_LIMIT = 100

    if interval > 0:
        counts = await get_independent_species_counts(
            db=db,
            project_ids=accessible_project_ids,
            interval_minutes=interval,
            limit=SPECIES_LIMIT,
            site_ids=site_id_list,
        )
    else:
        counts = await get_preferred_species_counts(
            db=db,
            project_ids=accessible_project_ids,
            limit=SPECIES_LIMIT,
            site_ids=site_id_list,
        )

    return [
        SpeciesCount(species=c['species'], count=c['count'], events=c.get('events'))
        for c in counts
    ]


@router.get(
    "/last-update",
    response_model=LastUpdateResponse,
)
async def get_last_update(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get the camera-clock timestamp of the most recently classified image
    (filtered by accessible projects), serialized as an ISO 8601 instant in
    UTC. The frontend renders it in the user's browser locale.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    # Asked per camera, then the newest of those. The index on camera and
    # capture time answers each camera at once. One query over all photos,
    # newest first, read the photos of every project until one matched, which
    # for a project without photos was the whole table, every 15 seconds.
    newest_of_camera = (
        select(Image.captured_at)
        .where(
            Image.camera_id == Camera.id,
            Image.status == "classified",
            Image.is_hidden == False,
        )
        .order_by(desc(Image.captured_at))
        .limit(1)
    )
    if site_id_list:
        newest_of_camera = newest_of_camera.where(_site_image_condition(site_id_list))
    query = select(func.max(newest_of_camera.scalar_subquery())).where(
        Camera.project_id.in_(accessible_project_ids)
    )

    captured_at = (await db.execute(query)).scalar_one()

    if captured_at is None:
        return LastUpdateResponse(last_update=None)

    # Camera-clock naive datetime, interpret under the server's declared tz, serialize as UTC.
    server_tz = await get_server_timezone(db)
    utc_dt = captured_at.replace(tzinfo=ZoneInfo(server_tz)).astimezone(timezone.utc)
    return LastUpdateResponse(last_update=utc_dt.isoformat())


class SiteFeatureProperties(BaseModel):
    """Properties for a single site feature in GeoJSON. The detection rate is
    pooled over all of the site's deployments (effort-corrected)."""
    site_id: int
    site_name: str
    deployment_count: int  # how many deployments pooled into this point
    first_date: str  # earliest deployment start, YYYY-MM-DD
    last_date: Optional[str]  # latest deployment end, or null if any is active
    trap_nights: int  # summed across the site's deployments
    detection_count: int
    detection_rate: float  # detections per trap night
    detection_rate_per_100: float  # detections per 100 trap nights (for display)
    # Pooled count per species (lowercased) or detector category, only entries
    # actually seen at the site. Feeds the richness and diversity map metrics;
    # summing the values gives detection_count.
    species_counts: Dict[str, int]


class SiteFeatureGeometry(BaseModel):
    """GeoJSON geometry for point feature"""
    type: str = "Point"
    coordinates: List[float]  # [longitude, latitude]


class SiteFeature(BaseModel):
    """Single site feature in GeoJSON format"""
    type: str = "Feature"
    id: str  # site-<id> (e.g., "site-23")
    geometry: SiteFeatureGeometry
    properties: SiteFeatureProperties


class DetectionRateMapResponse(BaseModel):
    """GeoJSON FeatureCollection for detection rate map (one point per site)"""
    type: str = "FeatureCollection"
    features: List[SiteFeature]


def pool_map_rows(rows, indep_counts: Optional[dict] = None) -> dict:
    """
    Collapse per-(deployment, species) rows into per-site buckets.

    rows come from the detection-rate-map query, one row per deployment and
    species; species is None for deployments with no detections (LEFT JOIN).
    Collapsing happens in two passes so a deployment with several species
    still contributes its trap_nights and deployment count exactly once.

    indep_counts optionally maps (camera_id, deployment_number) to a
    {species: event_count} dict; when given it replaces each deployment's
    species counts entirely (independence-interval override).

    Species keys are lowercased here, in one place, because verified
    human-typed species and AI species can differ in case and would
    otherwise split one species into two.

    Returns {site_id: bucket}; bucket detections is the sum of its
    species_counts values.
    """
    # Pass 1: one entry per deployment, metadata captured once
    deployments: dict = {}
    for row in rows:
        d = deployments.get(row.deployment_id)
        if d is None:
            d = {
                "site_id": row.site_id,
                "site_name": row.site_name,
                "camera_id": row.camera_id,
                "deployment_number": row.deployment_number,
                "start_date": row.start_date,
                "end_date": row.end_date,
                "lon": row.lon,
                "lat": row.lat,
                "trap_nights": row.trap_nights,
                "species_counts": {},
            }
            deployments[row.deployment_id] = d
        if row.species is not None and row.detection_count > 0:
            key = row.species.lower()
            # int() because SUM() arrives as Decimal, which Pydantic coerces
            # on the map endpoint but json.dumps in the spatial export does not.
            d["species_counts"][key] = d["species_counts"].get(key, 0) + int(row.detection_count)

    # Pass 2: pool deployments into site buckets
    buckets: dict = {}
    for d in deployments.values():
        counts = d["species_counts"]
        if indep_counts is not None:
            # Summed, not assigned: "Fox" typed by a validator and "fox"
            # from the AI are separate events that land on one key.
            counts = {}
            for species, count in indep_counts.get(
                (d["camera_id"], d["deployment_number"]), {}
            ).items():
                key = species.lower()
                counts[key] = counts.get(key, 0) + count

        b = buckets.get(d["site_id"])
        if b is None:
            b = {
                "site_name": d["site_name"],
                "lon": d["lon"],
                "lat": d["lat"],
                "trap_nights": 0,
                "deployments": 0,
                "first": d["start_date"],
                "last_end": None,
                "has_active": False,
                "species_counts": {},
            }
            buckets[d["site_id"]] = b

        b["trap_nights"] += d["trap_nights"]
        b["deployments"] += 1
        for species, count in counts.items():
            b["species_counts"][species] = b["species_counts"].get(species, 0) + count
        if d["start_date"] < b["first"]:
            b["first"] = d["start_date"]
        if d["end_date"] is None:
            b["has_active"] = True
        elif b["last_end"] is None or d["end_date"] > b["last_end"]:
            b["last_end"] = d["end_date"]

    for b in buckets.values():
        b["detections"] = sum(b["species_counts"].values())
    return buckets


async def fetch_site_buckets(
    db: AsyncSession,
    project_ids: List[int],
    site_id_list: Optional[List[int]],
    project_id: Optional[int],
    source: LabelSource = DEFAULT_LABEL_SOURCE,
    species_list: Optional[List[str]] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    """
    One bucket per site at the site location: pooled trap nights, deployment
    count, and per-species detection counts under the label source, with the
    thresholds and the independence interval applied. See pool_map_rows for
    the bucket shape.

    Shared by the detection rate map and the spatial export, so the two
    always report the same numbers.
    """
    interval = await _get_independence_interval(db, project_id)
    scope = label_scope(source)

    # Build SQL query with conditional filters
    # Use UNION to combine verified (human observations) and unverified (AI) counts
    # For verified images: sum HumanObservation.count
    # For unverified images: count Detection/Classification with threshold
    # {verified_scope} and {ai_scope} are the is_verified predicates of the
    # label source, filled in below.
    photo_counts_sql = """
        WITH verified_counts AS (
            -- Counts from human observations (verified images only)
            SELECT
                cdp.id as deployment_id,
                ho.species,
                COALESCE(SUM(ho.count) FILTER (WHERE
                    ho.id IS NOT NULL
                    AND (CAST(:species_list AS text[]) IS NULL OR LOWER(ho.species) = ANY(CAST(:species_list AS text[])))
                    AND (CAST(:start_date AS date) IS NULL OR i.captured_at::date >= CAST(:start_date AS date))
                    AND (CAST(:end_date AS date) IS NULL OR i.captured_at::date <= CAST(:end_date AS date))
                ), 0) as detection_count
            FROM deployments cdp
            INNER JOIN cameras c ON cdp.camera_id = c.id
            LEFT JOIN images i ON
                i.deployment_id = cdp.id
                AND {verified_scope}
                AND i.is_hidden = FALSE
            LEFT JOIN human_observations ho ON ho.image_id = i.id
            WHERE c.project_id = ANY(:project_ids)
              AND (CAST(:site_ids AS integer[]) IS NULL OR cdp.site_id = ANY(CAST(:site_ids AS integer[])))
            GROUP BY cdp.id, ho.species
        ),
        unverified_counts AS (
            -- Counts from AI detections (unverified images only).
            -- The COALESCE(...) clause is the per-species classification
            -- threshold filter — sub-threshold classifications are excluded
            -- from the count.
            SELECT
                cdp.id as deployment_id,
                cl.species,
                COUNT(d.id) FILTER (WHERE
                    d.id IS NOT NULL
                    AND d.confidence >= p.detection_threshold
                    AND cl.confidence >= COALESCE(
                        (p.classification_thresholds->'overrides'->>cl.species)::float,
                        (p.classification_thresholds->>'default')::float,
                        0.0
                    )
                    AND (CAST(:species_list AS text[]) IS NULL OR LOWER(cl.species) = ANY(CAST(:species_list AS text[])))
                    AND (CAST(:start_date AS date) IS NULL OR i.captured_at::date >= CAST(:start_date AS date))
                    AND (CAST(:end_date AS date) IS NULL OR i.captured_at::date <= CAST(:end_date AS date))
                ) as detection_count
            FROM deployments cdp
            INNER JOIN cameras c ON cdp.camera_id = c.id
            INNER JOIN projects p ON c.project_id = p.id
            LEFT JOIN images i ON
                i.deployment_id = cdp.id
                AND {ai_scope}
                AND i.is_hidden = FALSE
            LEFT JOIN detections d ON d.image_id = i.id
            LEFT JOIN classifications cl ON cl.detection_id = d.id
            WHERE c.project_id = ANY(:project_ids)
              AND (CAST(:site_ids AS integer[]) IS NULL OR cdp.site_id = ANY(CAST(:site_ids AS integer[])))
            GROUP BY cdp.id, cl.species
        ),
        pv_counts AS (
            -- Counts from person/vehicle detections (unverified images only)
            SELECT
                cdp.id as deployment_id,
                d.category as species,
                COUNT(d.id) FILTER (WHERE
                    d.id IS NOT NULL
                    AND d.confidence >= p.detection_threshold
                    AND d.category IN ('person', 'vehicle')
                    AND (CAST(:species_list AS text[]) IS NULL OR LOWER(d.category) = ANY(CAST(:species_list AS text[])))
                    AND (CAST(:start_date AS date) IS NULL OR i.captured_at::date >= CAST(:start_date AS date))
                    AND (CAST(:end_date AS date) IS NULL OR i.captured_at::date <= CAST(:end_date AS date))
                ) as detection_count
            FROM deployments cdp
            INNER JOIN cameras c ON cdp.camera_id = c.id
            INNER JOIN projects p ON c.project_id = p.id
            LEFT JOIN images i ON
                i.deployment_id = cdp.id
                AND {ai_scope}
                AND i.is_hidden = FALSE
            LEFT JOIN detections d ON d.image_id = i.id AND d.category IN ('person', 'vehicle')
            WHERE c.project_id = ANY(:project_ids)
              AND (CAST(:site_ids AS integer[]) IS NULL OR cdp.site_id = ANY(CAST(:site_ids AS integer[])))
            GROUP BY cdp.id, d.category
        ),
        combined_counts AS (
            -- Sum verified, unverified, and person/vehicle counts per
            -- deployment and species. The species dimension feeds the
            -- per-site species breakdown (richness and diversity metrics).
            SELECT
                deployment_id,
                species,
                SUM(detection_count) as detection_count
            FROM (
                SELECT deployment_id, species, detection_count FROM verified_counts
                UNION ALL
                SELECT deployment_id, species, detection_count FROM unverified_counts
                UNION ALL
                SELECT deployment_id, species, detection_count FROM pv_counts
            ) combined
            GROUP BY deployment_id, species
        )
    """
    # With an independence interval the counts come from the event query
    # further down, and pool_map_rows drops these. Counting photo by photo
    # first took 2.3 of the map's 3.5 seconds on a project with 55,000
    # photos, so then the counts stay empty and only the deployments are read.
    no_counts_sql = """
        WITH combined_counts AS (
            SELECT NULL::integer AS deployment_id, NULL::text AS species,
                   0 AS detection_count
            WHERE FALSE
        )
    """
    deployments_sql = """
        , deployment_info AS (
            -- Get deployment metadata. The two extra WHERE clauses below are
            -- defense in depth: the ingestion path now rejects invalid GPS
            -- and clamps same-day relocations, but we still skip Null Island
            -- deployments and inverted-date zombies in case any future code
            -- path or restored backup re-introduces a bad row.
            -- Joined to its site: the point is plotted at the site location and
            -- deployments are pooled by site downstream. INNER JOIN sites drops
            -- site-less deployments (unassigned / zombie rows).
            SELECT
                cdp.id as deployment_id,
                cdp.camera_id,
                cdp.deployment_number as deployment_number,
                cdp.start_date,
                cdp.end_date,
                s.id as site_id,
                s.name as site_name,
                ST_X(s.location::geometry) as lon,
                ST_Y(s.location::geometry) as lat,
                {trap_nights} as trap_nights
            FROM deployments cdp
            INNER JOIN cameras c ON cdp.camera_id = c.id
            INNER JOIN sites s ON s.id = cdp.site_id
            WHERE c.project_id = ANY(:project_ids)
              AND (CAST(:site_ids AS integer[]) IS NULL OR cdp.site_id = ANY(CAST(:site_ids AS integer[])))
              AND NOT (ST_X(cdp.location::geometry) = 0 AND ST_Y(cdp.location::geometry) = 0)
              AND (cdp.end_date IS NULL OR cdp.end_date >= cdp.start_date)
        )
        SELECT
            di.deployment_id,
            di.site_id,
            di.site_name,
            di.camera_id,
            di.deployment_number,
            di.start_date,
            di.end_date,
            di.lon,
            di.lat,
            di.trap_nights,
            cc.species,
            COALESCE(cc.detection_count, 0) as detection_count
        FROM deployment_info di
        LEFT JOIN combined_counts cc ON cc.deployment_id = di.deployment_id
        ORDER BY di.site_id, di.camera_id, di.start_date, di.deployment_id
    """

    # Execute query
    counts_sql = no_counts_sql if interval > 0 else photo_counts_sql
    result = await db.execute(
        text((counts_sql + deployments_sql).format(
            verified_scope=scope.verified_sql, ai_scope=scope.ai_sql,
            trap_nights=effort.days_sql("cdp", "CAST(:start_date AS date)", "CAST(:end_date AS date)"),
        )),
        {
            "species_list": species_list,
            "start_date": start_date,
            "end_date": end_date,
            "project_ids": project_ids,
            "site_ids": site_id_list,
        }
    )
    rows = result.fetchall()

    # When independence interval is active, override detection counts
    indep_counts = None
    if interval > 0:
        start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
        end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None
        indep_counts = await get_independent_detection_rate_counts(
            db=db,
            project_ids=project_ids,
            interval_minutes=interval,
            species_filter=species_list,
            start_date=start_dt,
            end_date=end_dt,
            source=source,
        )

    # Pool the per-(deployment, species) rows into one point per site.
    # Detection counts and trap nights sum across the site's deployments, so
    # the rate stays effort-corrected. See pool_map_rows.
    return pool_map_rows(rows, indep_counts)


@router.get(
    "/detection-rate-map",
    response_model=DetectionRateMapResponse,
)
async def get_detection_rate_map(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    species: Optional[str] = Query(
        None,
        description=(
            "Comma-separated species (case-insensitive). Several species "
            "combine their counts into one abundance."
        ),
    ),
    start_date: Optional[date] = Query(None, description="Filter detections from this date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Filter detections to this date (YYYY-MM-DD)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get detection rate map data as GeoJSON.

    Returns one point per SITE with its pooled detection rate (detections per
    trap night). Each site's deployments are summed together, so a place with
    several deployments (relocations, or more than one camera) is a single point
    instead of overlapping points. Deployments with no site are excluded.

    Filtering:
    - Automatically filtered by user's accessible projects
    - Optional species filter (comma-separated, case-insensitive; several
      species sum their counts into a combined abundance)
    - Optional date range filter (applies to detection dates)
    - Respects project detection thresholds

    Detection rate calculation:
    - detections = count of detections in deployment period (optionally filtered by species/dates)
    - trap_nights = end_date - start_date + 1 (or today - start_date + 1 for active deployments)
    - detection_rate = detections / trap_nights
    - Shows 0.0 for deployments with no detections
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    # Lowercased list for the = ANY comparisons in the query. Several species
    # merge their counts, which is the combined-abundance behaviour of the map.
    species_list = (
        [s.strip().lower() for s in species.split(',') if s.strip()] if species else None
    ) or None

    buckets = await fetch_site_buckets(
        db,
        project_ids=accessible_project_ids,
        site_id_list=site_id_list,
        project_id=project_id,
        source=source,
        species_list=species_list,
        start_date=start_date,
        end_date=end_date,
    )

    features = []
    for site_id, b in buckets.items():
        det_rate = b["detections"] / b["trap_nights"] if b["trap_nights"] > 0 else 0.0
        features.append(
            SiteFeature(
                id=f"site-{site_id}",
                geometry=SiteFeatureGeometry(coordinates=[b["lon"], b["lat"]]),
                properties=SiteFeatureProperties(
                    site_id=site_id,
                    site_name=b["site_name"],
                    deployment_count=b["deployments"],
                    first_date=b["first"].isoformat(),
                    last_date=None if b["has_active"] else b["last_end"].isoformat(),
                    trap_nights=b["trap_nights"],
                    detection_count=b["detections"],
                    detection_rate=round(det_rate, 4),
                    detection_rate_per_100=round(det_rate * 100, 2),
                    species_counts=b["species_counts"],
                ),
            )
        )

    return DetectionRateMapResponse(features=features)


# ============================================================================
# New dashboard visualization endpoints
# ============================================================================


class HourlyActivityPoint(BaseModel):
    """Single hour activity count"""
    hour: int  # 0-23
    count: int


class SunBands(BaseModel):
    """
    Astronomical day boundaries in fractional hours (0-24) in the project
    timezone, used by the activity pattern chart to colour the bars by
    night / dawn / day / dusk.
    """
    dawn: float      # start of civil twilight (sun 6 deg below horizon)
    sunrise: float   # day begins (sun crosses horizon)
    sunset: float    # day ends (sun crosses horizon)
    dusk: float      # end of civil twilight


class ActivityPatternResponse(BaseModel):
    """Activity pattern response with hourly counts"""
    hours: List[HourlyActivityPoint]
    species: str  # Species name or "all"
    total_detections: int
    sun_bands: Optional[SunBands] = None  # null when no project camera GPS or polar day/night
    timezone: str  # IANA name used to extract hours and to compute bands


def _avg_camera_location(camera_configs) -> Optional[Tuple[float, float]]:
    """
    Average lat/lon across cameras whose config has 'gps_from_report'.
    The canonical GPS source is Camera.config['gps_from_report'] (a
    {'lat': ..., 'lon': ...} dict set by the daily camera health report
    parser). Returns None
    when no cameras in the project have GPS. The activity pattern
    endpoint uses this single point to ground its sun band calculation,
    which is good enough as long as the cameras are within a few hundred
    km of each other.
    """
    points: list[Tuple[float, float]] = []
    for config in camera_configs:
        if not config:
            continue
        gps = config.get('gps_from_report')
        if not gps:
            continue
        try:
            points.append((float(gps['lat']), float(gps['lon'])))
        except (KeyError, TypeError, ValueError):
            continue
    if not points:
        return None
    avg_lat = sum(p[0] for p in points) / len(points)
    avg_lon = sum(p[1] for p in points) / len(points)
    return (avg_lat, avg_lon)


def _compute_sun_bands(
    lat: float,
    lon: float,
    reference_date: date,
    tz_name: str,
) -> Optional[SunBands]:
    """
    Compute dawn / sunrise / sunset / dusk for the given location and
    reference date in the given timezone. Returns None when the sun
    never rises or never sets at that latitude on that date (polar day
    or polar night), in which case the frontend falls back to its
    hardcoded bands.
    """
    from astral import LocationInfo
    from astral.sun import sun

    try:
        location = LocationInfo("project", "project", tz_name, lat, lon)
        s = sun(location.observer, date=reference_date, tzinfo=ZoneInfo(tz_name))
    except ValueError:
        return None

    def to_fractional_hour(dt) -> float:
        return dt.hour + dt.minute / 60 + dt.second / 3600

    return SunBands(
        dawn=to_fractional_hour(s['dawn']),
        sunrise=to_fractional_hour(s['sunrise']),
        sunset=to_fractional_hour(s['sunset']),
        dusk=to_fractional_hour(s['dusk']),
    )


@router.get(
    "/activity-pattern",
    response_model=ActivityPatternResponse,
)
async def get_activity_pattern(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    species: Optional[str] = Query(None, description="Filter by species (case-insensitive)"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get activity pattern showing detections per hour of day (0-23).

    Prefers human observations for verified images, falls back to AI for unverified.
    Used for radial/polar charts showing diel activity patterns.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    interval = await _get_independence_interval(db, project_id)

    # Convert date to datetime for the helper
    start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
    end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None

    if interval > 0:
        hourly_data = await get_independent_hourly_activity(
            db=db,
            project_ids=accessible_project_ids,
            interval_minutes=interval,
            species_filter=species,
            start_date=start_dt,
            end_date=end_dt,
            site_ids=site_id_list,
            source=source,
        )
    else:
        hourly_data = await get_preferred_hourly_activity(
            db=db,
            project_ids=accessible_project_ids,
            species_filter=species,
            start_date=start_dt,
            end_date=end_dt,
            site_ids=site_id_list,
            source=source,
        )

    # Build full 24-hour response (fill missing hours with 0)
    hour_counts = {d['hour']: d['count'] for d in hourly_data}
    hours = []
    total = 0
    for h in range(24):
        count = hour_counts.get(h, 0)
        hours.append(HourlyActivityPoint(hour=h, count=count))
        total += count

    # Compute the timezone label and astronomical sun bands. The server
    # timezone setting is the user's declaration of which timezone the
    # camera clocks are set to (some projects deliberately run their
    # cameras on UTC for cross-site consistency, so deriving the
    # timezone from GPS would silently override the user's choice). The
    # bands need a single project to be meaningful; cross-project view
    # falls back to the frontend's hardcoded ranges.
    server_tz = await get_server_timezone(db)

    sun_bands: Optional[SunBands] = None
    if project_id is not None:
        cam_result = await db.execute(
            select(Camera.config).where(Camera.project_id == project_id)
        )
        avg = _avg_camera_location(cam_result.scalars().all())
        if avg is not None:
            if start_date and end_date:
                ref_date = start_date + (end_date - start_date) / 2
            elif start_date:
                ref_date = start_date
            elif end_date:
                ref_date = end_date
            else:
                ref_date = date.today()
            sun_bands = _compute_sun_bands(avg[0], avg[1], ref_date, server_tz)

    return ActivityPatternResponse(
        hours=hours,
        species=species if species else "all",
        total_detections=total,
        sun_bands=sun_bands,
        timezone=server_tz,
    )


class SpeciesAccumulationPoint(BaseModel):
    """Single day in species accumulation curve"""
    date: str  # YYYY-MM-DD
    cumulative_species: int
    new_species: List[str]


@router.get(
    "/species-accumulation",
    response_model=List[SpeciesAccumulationPoint],
)
async def get_species_accumulation(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get species accumulation curve showing cumulative species discovered over time.

    Prefers human observations for verified images, falls back to AI for unverified.
    Returns the first date each species was observed and cumulative count per day.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    # Convert dates
    start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
    end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None

    # Get first observation date for each species from preferred source
    species_data = await get_preferred_species_first_dates(
        db=db,
        project_ids=accessible_project_ids,
        start_date=start_dt,
        end_date=end_dt,
        site_ids=site_id_list,
    )

    # Convert to row-like format for existing logic
    rows = [(d['species'], d['first_date']) for d in species_data]

    # Group species by first observation date
    date_species: Dict[date, List[str]] = {}
    for species, first_date in rows:
        if first_date not in date_species:
            date_species[first_date] = []
        date_species[first_date].append(species)

    # Build cumulative response
    sorted_dates = sorted(date_species.keys())
    accumulation = []
    cumulative = 0
    all_species: set = set()

    for d in sorted_dates:
        new_species = date_species[d]
        all_species.update(new_species)
        cumulative = len(all_species)
        accumulation.append(SpeciesAccumulationPoint(
            date=d.isoformat(),
            cumulative_species=cumulative,
            new_species=sorted(new_species),
        ))

    return accumulation


class DetectionTrendPoint(BaseModel):
    """Daily detection count"""
    date: str  # YYYY-MM-DD
    count: int


@router.get(
    "/detection-trend",
    response_model=List[DetectionTrendPoint],
)
async def get_detection_trend(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    species: Optional[str] = Query(None, description="Filter by species (case-insensitive)"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get detection counts per day, optionally filtered by species.

    Prefers human observations for verified images, falls back to AI for unverified.
    No date filter means all-time, same as the other dashboard endpoints.
    Only photos with a site count: the chart divides by trap effort, which
    only knows deployments, so photos without a site would raise the rate.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    interval = await _get_independence_interval(db, project_id)

    # No date filter means all-time, matching the other dashboard
    # endpoints. The chart's granularity auto-switches day -> week ->
    # month as the range widens, so multi-year projects stay readable.
    start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
    end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None

    if interval > 0:
        daily_data = await get_independent_daily_trend(
            db=db,
            project_ids=accessible_project_ids,
            interval_minutes=interval,
            species_filter=species,
            start_date=start_dt,
            end_date=end_dt,
            site_ids=site_id_list,
            source=source,
            placed_only=True,
        )
    else:
        daily_data = await get_preferred_daily_trend(
            db=db,
            project_ids=accessible_project_ids,
            species_filter=species,
            start_date=start_dt,
            end_date=end_dt,
            site_ids=site_id_list,
            source=source,
            placed_only=True,
        )

    return [
        DetectionTrendPoint(date=d['date'], count=d['count'])
        for d in daily_data
    ]


class RateTrendPeriod(BaseModel):
    """One week or month of a Trend line. Rates are per 100 trap nights.
    mean is null for a gap: no place ran long enough in the period."""
    period: str  # "2024-W03" or "2024-01"
    start: date
    end: date
    n_sites: int
    mean: Optional[float]
    sd: Optional[float]
    ci_low: Optional[float]
    ci_high: Optional[float]


class RateTrendSeries(BaseModel):
    """One line. species is null for the line that sums every species in
    the filter."""
    species: Optional[str]
    periods: List[RateTrendPeriod]


class RateTrendMetadata(BaseModel):
    source: LabelSource
    independence_interval_minutes: int


class RateTrendResponse(BaseModel):
    granularity: Granularity
    # First and last day with camera effort in the selection.
    first_date: Optional[date]
    last_date: Optional[date]
    series: List[RateTrendSeries]
    metadata: RateTrendMetadata


@router.get(
    "/rate-trend",
    response_model=RateTrendResponse,
)
async def get_rate_trend(
    project_id: int = Query(..., description="The project"),
    species: Optional[str] = Query(None, description="Comma-separated species names"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    source: LabelSource = _source_param(),
    granularity: Optional[Granularity] = Query(
        None, description="week or month. Left out, the span of the effort decides."
    ),
    per_species: bool = Query(
        False, description="One line per species in the filter instead of their sum"
    ),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    The Trend page: per week or month, the mean of the detection rates of
    the sites, with its 95% confidence interval. See utils/rate_trend.py
    for the rules.

    Always counts independent events, with an interval of 0 for a project
    that sets none, so a detection means one thing on the page.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    species_list = [s.strip().lower() for s in species.split(',') if s.strip()] if species else None
    if per_species and not 1 <= len(species_list or []) <= MAX_SPECIES_LINES:
        raise HTTPException(
            status_code=400,
            detail=f"A line per species needs 1 to {MAX_SPECIES_LINES} species",
        )
    interval = await _get_independence_interval(db, project_id)

    nights = await fetch_place_nights(
        db, accessible_project_ids, site_id_list, start_date, end_date,
    )
    span = effort_span(nights)
    metadata = RateTrendMetadata(source=source, independence_interval_minutes=interval)
    if span is None:
        return RateTrendResponse(
            granularity=granularity or "week", first_date=None, last_date=None,
            series=[], metadata=metadata,
        )

    rows = await get_independent_place_daily_counts(
        db=db,
        project_ids=accessible_project_ids,
        interval_minutes=interval,
        species_filter=species_list,
        start_date=datetime.combine(start_date, datetime.min.time()) if start_date else None,
        end_date=datetime.combine(end_date, datetime.max.time()) if end_date else None,
        site_ids=site_id_list,
        source=source,
    )
    counts = {(r["place"], r["day"], r["species"]): r["count"] for r in rows}

    granularity = granularity or pick_granularity(*span)
    series = trend_series(
        nights, counts, span, granularity, start_date, end_date,
        species_list if per_species else None,
    )
    return RateTrendResponse(
        granularity=granularity,
        first_date=span[0],
        last_date=span[1],
        series=[
            RateTrendSeries(
                species=name,
                periods=[
                    RateTrendPeriod(
                        period=p.period, start=p.start, end=p.end,
                        **dataclasses.asdict(p.stats),
                    )
                    for p in periods
                ],
            )
            for name, periods in series
        ],
        metadata=metadata,
    )


class TrapEffortPoint(BaseModel):
    """One day of trap-effort, used to normalise detection trends to a
    per-100-trap-nights rate. active_cameras counts every deployment
    period overlapping that calendar day."""
    date: str  # YYYY-MM-DD
    active_cameras: int


@router.get(
    "/trap-effort",
    response_model=List[TrapEffortPoint],
)
async def get_trap_effort(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Daily count of cameras that were deployed on each calendar day.

    Used by the Detection trend chart to normalise raw counts into a
    relative-abundance index (detections per 100 trap nights). With no
    date range the range spans the project's earliest deployment to
    today, so the response aligns with the trend chart's default
    all-time x-axis.

    A camera is "active" on day D when D falls between its deployment
    start_date and end_date (NULL end_date means currently active).
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    if not accessible_project_ids:
        return []

    params: dict = {
        "project_ids": accessible_project_ids,
        "start_date": start_date,
        "end_date": end_date,
        "site_ids": site_id_list,
    }

    sql = text("""
        WITH bounds AS (
            SELECT
                COALESCE(
                    CAST(:start_date AS date),
                    (
                        SELECT MIN(cdp.start_date)
                        FROM deployments cdp
                        JOIN cameras c ON cdp.camera_id = c.id
                        WHERE c.project_id = ANY(CAST(:project_ids AS integer[]))
                    )
                ) AS start_d,
                COALESCE(CAST(:end_date AS date), CURRENT_DATE) AS end_d
        ),
        days AS (
            SELECT generate_series(bounds.start_d, bounds.end_d, '1 day')::date AS d
            FROM bounds
            WHERE bounds.start_d IS NOT NULL AND bounds.end_d IS NOT NULL
        ),
        active_periods AS (
            SELECT
                cdp.id,
                {first_day} AS start_date,
                {last_day} AS end_date
            FROM deployments cdp
            JOIN cameras c ON cdp.camera_id = c.id
            WHERE c.project_id = ANY(CAST(:project_ids AS integer[]))
              AND (
                  CAST(:site_ids AS integer[]) IS NULL
                  OR cdp.site_id = ANY(CAST(:site_ids AS integer[]))
              )
        )
        SELECT
            days.d AS date,
            COUNT(ap.id)::int AS active_cameras
        FROM days
        LEFT JOIN active_periods ap
            ON ap.start_date <= days.d
           AND ap.end_date >= days.d
        GROUP BY days.d
        ORDER BY days.d;
    """.format(first_day=effort.first_day_sql("cdp"), last_day=effort.last_day_sql("cdp")))

    result = await db.execute(sql, params)
    rows = result.mappings().all()
    return [
        TrapEffortPoint(date=row['date'].isoformat(), active_cameras=row['active_cameras'])
        for row in rows
    ]


class ConfidenceBin(BaseModel):
    """Detection confidence histogram bin"""
    bin_label: str  # e.g., "0.5-0.6"
    bin_min: float
    bin_max: float
    count: int


@router.get(
    "/confidence-distribution",
    response_model=List[ConfidenceBin],
)
async def get_confidence_distribution(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    start_date: Optional[date] = Query(None, description="Filter from this date"),
    end_date: Optional[date] = Query(None, description="Filter to this date"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get distribution of detection confidences as histogram bins.

    Returns counts for each 0.1-width bin from 0.0 to 1.0.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    # Define bins (0.0-0.1, 0.1-0.2, ..., 0.9-1.0)
    bins = [(i / 10, (i + 1) / 10) for i in range(10)]

    query = (
        select(Detection.confidence)
        .join(Image)
        .join(Camera)
        .where(Camera.project_id.in_(accessible_project_ids), Image.is_hidden == False)
    )
    if site_id_list:
        query = query.where(_site_image_condition(site_id_list))

    if start_date:
        query = query.where(func.date(Image.captured_at) >= start_date)

    if end_date:
        query = query.where(func.date(Image.captured_at) <= end_date)

    result = await db.execute(query)
    confidences = [row[0] for row in result.all()]

    # Count per bin
    bin_counts = []
    for bin_min, bin_max in bins:
        count = sum(1 for c in confidences if bin_min <= c < bin_max)
        # Handle edge case: 1.0 goes in last bin
        if bin_max == 1.0:
            count += sum(1 for c in confidences if c == 1.0)
        bin_counts.append(ConfidenceBin(
            bin_label=f"{bin_min:.1f}-{bin_max:.1f}",
            bin_min=bin_min,
            bin_max=bin_max,
            count=count,
        ))

    return bin_counts


class GroupSizeBin(BaseModel):
    """One bar of a group-size histogram."""
    group_size: int
    events: int


class GroupSizeSpecies(BaseModel):
    """Group size summary and distribution for a single species."""
    species: str
    events: int          # independent events the summary is based on
    mean: float
    min: int
    max: int
    histogram: List[GroupSizeBin]


class GroupSizeMetadata(BaseModel):
    """
    Parameters that produced a group-size response, so a number on the chart
    can be traced back to the data it came from.
    """
    source: LabelSource
    # 0 means the project groups nothing, so every image is its own event and
    # group size is really "individuals per image". Different meaning, same number.
    independence_interval_minutes: int
    window_start: Optional[str] = None  # ISO date; null when no date filter is set
    window_end: Optional[str] = None
    note: str = (
        "Group size is MaxN, the most individuals seen in a single image within "
        "an independent event. Animals never visible in the same image are not "
        "counted, so these are lower bounds."
    )


class GroupSizeResponse(BaseModel):
    species: List[GroupSizeSpecies]
    metadata: GroupSizeMetadata


@router.get(
    "/group-size",
    response_model=GroupSizeResponse,
)
async def get_group_size(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    species: Optional[str] = Query(None, description="Comma-separated species names"),
    start_date: Optional[date] = Query(None, description="Window start (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Window end (YYYY-MM-DD)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Group size statistics per species: mean, min, max and a histogram.

    Group size is the MaxN of an independent event, which the independence
    filter already computes. Person, vehicle and empty are excluded because
    group size is meaningless for them.

    The label source matters more here than elsewhere: a verified image uses
    the number a person entered, an AI image contributes one per detection
    box, and the AI reads low because it misses animals standing behind each
    other. Counting only verified images usually raises the mean.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    species_list = [s.strip() for s in species.split(',') if s.strip()] if species else None
    interval = await _get_independence_interval(db, project_id)

    start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
    end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None

    rows = await get_group_size_distribution(
        db=db,
        project_ids=accessible_project_ids,
        interval_minutes=interval,
        species_list=species_list,
        start_date=start_dt,
        end_date=end_dt,
        site_ids=site_id_list,
        source=source,
    )

    return GroupSizeResponse(
        species=[GroupSizeSpecies(**s) for s in summarize_group_sizes(rows)],
        metadata=GroupSizeMetadata(
            source=source,
            independence_interval_minutes=interval,
            window_start=start_date.isoformat() if start_date else None,
            window_end=end_date.isoformat() if end_date else None,
        ),
    )


class NaiveOccupancyPoint(BaseModel):
    """Naive occupancy for a single species in a window."""
    species: str
    sites_detected: int
    sites_total: int
    proportion: float  # sites_detected / sites_total, 0.0 when sites_total == 0
    # Single-season MacKenzie 2002 fit (M_0). Null when the model was
    # skipped (too few sites) or did not converge.
    psi: Optional[float] = None
    psi_ci_low: Optional[float] = None
    psi_ci_high: Optional[float] = None


class NaiveOccupancyMetadata(BaseModel):
    """
    Parameters that produced a naive-occupancy response. Surfacing every
    threshold and the date window makes the chart number reproducible from the
    raw data and the detection-history CSV export.
    """
    window_start: Optional[str] = None  # ISO date; null when no date filter is set
    window_end: Optional[str] = None
    sites_total: int
    project_ids: List[int]
    detection_threshold: Optional[float]  # null when multiple projects with different settings
    classification_threshold_default: Optional[float]  # null when multiple projects, or unset
    independence_interval_minutes_recorded: int  # declared but NOT applied to naive occupancy
    note: str = (
        "Naive occupancy is uncorrected for imperfect detection probability. "
        "Use the detection-history CSV with unmarked / camtrapR to estimate psi."
    )


class NaiveOccupancyResponse(BaseModel):
    points: List[NaiveOccupancyPoint]
    metadata: NaiveOccupancyMetadata


@router.get(
    "/naive-occupancy",
    response_model=NaiveOccupancyResponse,
)
async def get_naive_occupancy_endpoint(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    start_date: Optional[date] = Query(None, description="Window start (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Window end (YYYY-MM-DD)"),
    top_n: int = Query(15, ge=1, le=50, description="Maximum number of species to return"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Naive occupancy per species: proportion of active sites where the species
    was detected at least once during the window.

    "Naive" because no correction is made for imperfect detection probability
    (MacKenzie et al. 2002). For estimated occupancy psi, export the
    detection-history CSV and run unmarked::occu() / camtrapR.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    # No date filter = all available data. Wide sentinel dates so the
    # downstream SQL bound checks still run unmodified. Avoids an
    # implicit 30-day default that surprised users into thinking they
    # were looking at the whole project.
    start_dt = (
        datetime.combine(start_date, datetime.min.time())
        if start_date is not None
        else datetime(1900, 1, 1)
    )
    end_dt = (
        datetime.combine(end_date, datetime.max.time())
        if end_date is not None
        else datetime(9999, 12, 31)
    )

    points_raw, sites_total = await get_naive_occupancy(
        db=db,
        project_ids=accessible_project_ids,
        start_date=start_dt,
        end_date=end_dt,
        site_ids=site_id_list,
        top_n=top_n,
        source=source,
    )
    # Build the detection matrix once for the top-N species and fit the
    # MacKenzie 2002 single-season model per species. 7-day occasions
    # keep fits stable when daily detections are sparse; users running
    # publication-grade analyses go through the CSV export instead.
    species_subset = [p["species"] for p in points_raw]
    matrices: Dict[str, list] = {}
    if species_subset and sites_total > 0:
        # Clamp the wide sentinels to the project's actual span so the
        # matrix doesn't carry hundreds of empty pre-1900 occasions.
        first_image_dt: Optional[datetime] = None
        last_image_dt: Optional[datetime] = None
        if accessible_project_ids:
            ext_row = (await db.execute(
                select(
                    func.min(Image.captured_at),
                    func.max(Image.captured_at),
                )
                .join(Camera, Image.camera_id == Camera.id)
                .where(Camera.project_id.in_(accessible_project_ids), Image.is_hidden == False)
            )).one_or_none()
            if ext_row is not None:
                first_image_dt, last_image_dt = ext_row
        eff_start_date = (start_dt.date() if start_date is not None
                          else (first_image_dt.date() if first_image_dt else None))
        eff_end_date = (end_dt.date() if end_date is not None
                        else (last_image_dt.date() if last_image_dt else None))
        if eff_start_date is not None and eff_end_date is not None and eff_start_date <= eff_end_date:
            matrices = await build_site_detection_matrix(
                db=db,
                project_ids=accessible_project_ids,
                start_date=eff_start_date,
                end_date=eff_end_date,
                species_subset=species_subset,
                site_ids=site_id_list,
                occasion_length_days=7,
                source=source,
            )

    points: List[NaiveOccupancyPoint] = []
    # The fits run off the event loop. Each one is a scipy maximum-likelihood
    # optimisation plus a numerical Hessian, measured at about 85 ms per
    # species, so the default fifteen species held the loop for over a second
    # and every other request on this worker waited behind it. numpy and scipy
    # drop the GIL for the heavy part, so a thread genuinely gives it up.
    def _fit_all() -> Dict[str, Any]:
        return {
            p["species"]: fit_single_season_occupancy(matrices[p["species"]])
            for p in points_raw
            if p["species"] in matrices and matrices[p["species"]]
        }

    fits = await asyncio.to_thread(_fit_all)

    for p in points_raw:
        sp = p["species"]
        fit = fits.get(sp)
        # Show the corrected estimate only when the CI is finite. Boundary
        # MLEs (psi exactly 0 or 1) and degenerate near-boundary fits both
        # come back with a null CI; in either case the point estimate is
        # not informative enough to surface next to the naive bar.
        has_valid_ci = (
            fit is not None
            and fit.psi is not None
            and fit.psi_ci_low is not None
            and fit.psi_ci_high is not None
        )
        points.append(
            NaiveOccupancyPoint(
                species=sp,
                sites_detected=p["sites_detected"],
                sites_total=sites_total,
                proportion=(p["sites_detected"] / sites_total) if sites_total > 0 else 0.0,
                psi=fit.psi if has_valid_ci else None,
                psi_ci_low=fit.psi_ci_low if has_valid_ci else None,
                psi_ci_high=fit.psi_ci_high if has_valid_ci else None,
            )
        )

    # Surface per-project thresholds in the metadata only when a single project
    # is in scope; cross-project views can't summarise into one number.
    detection_threshold: Optional[float] = None
    classification_threshold_default: Optional[float] = None
    if len(accessible_project_ids) == 1:
        proj_row = (await db.execute(
            select(Project.detection_threshold, Project.classification_thresholds)
            .where(Project.id == accessible_project_ids[0])
        )).one_or_none()
        if proj_row is not None:
            detection_threshold = float(proj_row.detection_threshold)
            cthresholds = proj_row.classification_thresholds or {}
            default = cthresholds.get("default") if isinstance(cthresholds, dict) else None
            classification_threshold_default = float(default) if default is not None else None

    interval = await _get_independence_interval(db, project_id)

    return NaiveOccupancyResponse(
        points=points,
        metadata=NaiveOccupancyMetadata(
            window_start=start_date.isoformat() if start_date is not None else None,
            window_end=end_date.isoformat() if end_date is not None else None,
            sites_total=sites_total,
            project_ids=accessible_project_ids,
            detection_threshold=detection_threshold,
            classification_threshold_default=classification_threshold_default,
            independence_interval_minutes_recorded=interval,
        ),
    )


class SpeciesActivity(BaseModel):
    """Per-species inputs to the activity-overlap chart."""

    label: str
    n: int
    raw_detection_times: List[float]
    kde_density: List[float]
    diel_class: str  # diurnal | nocturnal | crepuscular | cathemeral
    diel_density_by_phase: Dict[str, float]
    sample_size_warning: Optional[str] = None  # low_n_30 | low_n_50 | low_n_75
    dropped_polar: int = 0


class OverlapStat(BaseModel):
    """Pairwise activity-overlap coefficient with bootstrap CI."""

    delta_estimator: str  # delta1 | delta4
    delta: float
    ci_low: float
    ci_high: float
    bootstrap_reps: int
    min_n: int


class ActivityOverlapResponse(BaseModel):
    """Full payload for the Insights -> Activity overlap page."""

    species_a: SpeciesActivity
    species_b: Optional[SpeciesActivity] = None
    overlap: Optional[OverlapStat] = None
    sun_bands: Optional[SunBands] = None
    sun_bands_reference_date: Optional[str] = None
    anchor_sun_bands: Optional[SunBands] = None
    time_axis: str = "clock"  # clock | sun
    project_timezone: str
    independence_interval_minutes_recorded: int


_RAW_DETECTION_TIME_CAP = 5000  # bound rug payload on huge datasets


async def _avg_camera_location_for_projects(
    db: AsyncSession,
    project_ids: List[int],
    site_ids: Optional[List[int]],
) -> Optional[Tuple[float, float]]:
    """Mean lat/lon across cameras with a GPS reading, restricted to the
    project + (optional) camera-id filter. Reads
    `Camera.config['gps_from_report']` like the synchronous
    `_avg_camera_location` above so both endpoints see the same source
    of truth."""
    if not project_ids:
        return None
    stmt = select(Camera.config).where(Camera.project_id.in_(project_ids))
    if site_ids:
        stmt = stmt.where(_cameras_at_sites_condition(site_ids))
    configs = (await db.execute(stmt)).scalars().all()
    return _avg_camera_location(configs)


def _build_species_activity(
    label: str,
    times: List[float],
    diel_bands: Optional[SunBands],
    *,
    dropped_polar: int = 0,
) -> SpeciesActivity:
    """Fit KDE, classify diel, cap the rug payload."""
    import numpy as np

    n = len(times)
    times_arr = np.asarray(times, dtype=np.float64)
    grid_hours, density = fit_circular_kde(times_arr)
    diel_class, density_by_phase = classify_diel(grid_hours, density, diel_bands)

    if n > _RAW_DETECTION_TIME_CAP:
        rng = np.random.default_rng(seed=hash(label) & 0xFFFFFFFF)
        sampled = rng.choice(times_arr, size=_RAW_DETECTION_TIME_CAP, replace=False)
        raw_for_payload = sorted(float(x) for x in sampled)
    else:
        raw_for_payload = [float(x) for x in times]

    return SpeciesActivity(
        label=label,
        n=n,
        raw_detection_times=raw_for_payload,
        kde_density=[float(x) for x in density],
        diel_class=diel_class,
        diel_density_by_phase=density_by_phase,
        sample_size_warning=sample_size_warning(n),
        dropped_polar=dropped_polar,
    )


@router.get(
    "/activity-overlap",
    response_model=ActivityOverlapResponse,
)
async def get_activity_overlap(
    project_id: int = Query(..., description="Project to analyse (single)"),
    species_a: str = Query(..., description="First species name"),
    species_b: Optional[str] = Query(None, description="Second species name (optional)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    start_date: Optional[date] = Query(None, description="Window start (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Window end (YYYY-MM-DD)"),
    time_axis: str = Query("clock", description="clock | sun"),
    source: LabelSource = _source_param(),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Activity-overlap chart for 1 or 2 species, with optional Vazquez 2019
    sun-time transformation. Falls back to clock mode silently when no
    camera location or every observation's date falls in a polar window.

    Math: von Mises circular KDE on a 240-point grid, percentile-bootstrap
    CI on Δ, Bennie 2014 diel classification. See utils/activity_analysis.py.
    """
    import numpy as np

    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    if not accessible_project_ids:
        raise HTTPException(status_code=403, detail="No access to this project.")
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    # If the user picked the same species for A and B, drop B and run the
    # single-species path. Two identical curves overlap with Δ = 1 by
    # definition and the bootstrap would be wasted work (it can be very
    # slow on populous species).
    if species_b is not None and species_b.lower() == species_a.lower():
        species_b = None

    # No date filter = all available data. KDE quality scales with
    # sample size and diel patterns are stable over time, so older
    # detections are still useful here. captured_at is naive so the
    # window is naive too.
    start_dt = datetime.combine(start_date, datetime.min.time()) if start_date else None
    end_dt = datetime.combine(end_date, datetime.max.time()) if end_date else None

    # Single-reference clock sun bands. Best-effort: any failure produces None
    # and the chart simply renders without twilight bands.
    tz_name = await get_server_timezone(db)
    location = await _avg_camera_location_for_projects(
        db, accessible_project_ids, site_id_list
    )
    sun_bands: Optional[SunBands] = None
    sun_bands_reference_date: Optional[str] = None
    if location is not None:
        lat, lon = location
        ref_date = reference_date_for_sun(
            start_dt.date() if start_dt else None,
            end_dt.date() if end_dt else None,
        )
        bands = compute_sun_bands(
            lat=lat, lon=lon, reference_date=ref_date, tz_name=tz_name,
        )
        if bands is not None:
            sun_bands = SunBands(
                dawn=bands[0], sunrise=bands[1], sunset=bands[2], dusk=bands[3]
            )
            sun_bands_reference_date = ref_date.isoformat()

    interval = await _get_independence_interval(db, project_id)

    obs_a = await get_preferred_species_detection_times(
        db=db,
        project_ids=accessible_project_ids,
        species_filter=species_a,
        source=source,
        start_date=start_dt,
        end_date=end_dt,
        site_ids=site_id_list,
    )
    obs_b: List[Tuple[float, date]] = []
    if species_b:
        obs_b = await get_preferred_species_detection_times(
            db=db,
            project_ids=accessible_project_ids,
            species_filter=species_b,
        source=source,
            start_date=start_dt,
            end_date=end_dt,
            site_ids=site_id_list,
        )

    # Decide whether sun mode can actually be delivered. Falls back to clock
    # when no location or every date is polar.
    effective_axis = "clock"
    anchor_sun_bands: Optional[SunBands] = None
    hours_a: List[float]
    hours_b: List[float]
    dropped_a = 0
    dropped_b = 0

    if time_axis == "sun" and location is not None and (obs_a or obs_b):
        lat, lon = location
        all_dates = [d for _, d in obs_a] + [d for _, d in obs_b]
        phases = per_date_sun_phases(all_dates, lat=lat, lon=lon, tz_name=tz_name)
        anchors = compute_anchors(phases)
        anchor_bands_tuple = compute_anchor_bands(phases)
        if anchors is not None and anchor_bands_tuple is not None:
            anchor_sunrise, anchor_sunset = anchors
            hours_a, dropped_a = transform_to_sun_time(
                obs_a, phases,
                anchor_sunrise=anchor_sunrise, anchor_sunset=anchor_sunset,
            )
            hours_b, dropped_b = transform_to_sun_time(
                obs_b, phases,
                anchor_sunrise=anchor_sunrise, anchor_sunset=anchor_sunset,
            )
            dawn, sunrise, sunset, dusk = anchor_bands_tuple
            anchor_sun_bands = SunBands(
                dawn=dawn, sunrise=sunrise, sunset=sunset, dusk=dusk
            )
            effective_axis = "sun"
        else:
            hours_a = [h for h, _ in obs_a]
            hours_b = [h for h, _ in obs_b]
    else:
        hours_a = [h for h, _ in obs_a]
        hours_b = [h for h, _ in obs_b]

    # Diel classification uses whichever bands match the rendered axis.
    diel_bands = anchor_sun_bands if effective_axis == "sun" else sun_bands

    activity_a = _build_species_activity(species_a, hours_a, diel_bands, dropped_polar=dropped_a)
    activity_b = None
    overlap = None
    if species_b:
        activity_b = _build_species_activity(species_b, hours_b, diel_bands, dropped_polar=dropped_b)
        if len(hours_a) > 0 and len(hours_b) > 0:
            delta, ci_low, ci_high = bootstrap_overlap_ci(
                np.asarray(hours_a, dtype=np.float64),
                np.asarray(hours_b, dtype=np.float64),
            )
            min_n = min(len(hours_a), len(hours_b))
            overlap = OverlapStat(
                delta_estimator=estimator_label(min_n),
                delta=delta,
                ci_low=ci_low,
                ci_high=ci_high,
                bootstrap_reps=BOOTSTRAP_REPS,
                min_n=min_n,
            )

    return ActivityOverlapResponse(
        species_a=activity_a,
        species_b=activity_b,
        overlap=overlap,
        sun_bands=sun_bands,
        sun_bands_reference_date=sun_bands_reference_date,
        anchor_sun_bands=anchor_sun_bands,
        time_axis=effective_axis,
        project_timezone=tz_name,
        independence_interval_minutes_recorded=interval,
    )


class TrapNightInterval(BaseModel):
    start: date
    end: date
    trap_nights: int


class TimelineDeployment(BaseModel):
    deployment_id: str
    deployment_label: str
    camera_model: Optional[str] = None
    configured_start: date
    configured_end: Optional[date] = None
    # `effective_end` drives the outer bar's right edge. For closed CDPs it
    # equals `configured_end`; for open CDPs it stops at the last image day,
    # falling back to `configured_start` when no images exist. Replaces the
    # old "extend open CDPs to today" rule.
    effective_end: date
    intervals: List[TrapNightInterval]
    file_count: int


class TimelineSite(BaseModel):
    site_id: Optional[int] = None
    site_name: str
    deployments: List[TimelineDeployment]
    # Per-site image-observed segments (pooled across the site's cameras). One
    # source of truth for the solid bars the chart draws and for the trap nights
    # metric. Computed across deployments so CDP boundaries do not look silent.
    intervals: List[TrapNightInterval] = []
    last_image_day: Optional[date] = None
    # Mirrors the Cameras-page rule (last contact, 7-day cutoff).
    camera_status: str = 'never_reported'


class ConcurrentPoint(BaseModel):
    date: date
    count: int


class HeatmapPoint(BaseModel):
    date: date
    site_id: int
    count: int


class CdpTransition(BaseModel):
    site_id: int
    transition_date: date


class TimelineMetrics(BaseModel):
    site_count: int
    deployment_count: int
    total_trap_nights: int
    median_deployment_length_days: Optional[float] = None
    max_concurrent_cameras: int


class TimelineResponse(BaseModel):
    sites: List[TimelineSite]
    concurrent_cameras: List[ConcurrentPoint]
    heatmap: List[HeatmapPoint]
    cdp_transitions: List[CdpTransition]
    metrics: TimelineMetrics
    date_range_from: Optional[date] = None
    date_range_to: Optional[date] = None


@router.get(
    "/timeline",
    response_model=TimelineResponse,
)
async def get_timeline(
    project_id: int = Query(..., description="Project to analyse (single)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    start_date: Optional[date] = Query(None, description="Window start (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Window end (YYYY-MM-DD)"),
    include_heatmap: bool = Query(
        False,
        description=(
            "Include the per-site per-day cell list. Only the heatmap view "
            "mode reads it, and it is by far the largest part of the "
            "response, so the bars view leaves it out."
        ),
    ),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Deployment timeline for the project. One row per site; outer bars are
    the configured deployment periods, solid inner segments are days when
    a camera at the site delivered at least one image (gap-split when the
    site is silent for three or more days). Also returns a per-day heatmap
    of image counts, the boundaries between deployments, and the per-site
    status pill seed.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    if not accessible_project_ids:
        raise HTTPException(status_code=403, detail="No access to this project.")
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    # `today` is the server-local calendar date used for date-range
    # bookkeeping; matches the captured_at convention. Open CDPs no
    # longer extend to today; they stop at the last seen image.
    server_now = await _server_now(db)
    payload = await get_deployment_timeline(
        db=db,
        project_ids=accessible_project_ids,
        site_ids=site_id_list,
        date_from=start_date,
        date_to=end_date,
        today=server_now.date(),
        include_heatmap=include_heatmap,
    )
    return TimelineResponse(**payload)


def _csv_escape(value: str) -> str:
    """Quote a CSV field when it contains a delimiter, quote, or newline."""
    value = safe_cell(value)
    if any(ch in value for ch in (',', '"', '\n', '\r')):
        return '"' + value.replace('"', '""') + '"'
    return value


@router.get("/detection-history.csv")
async def get_detection_history_csv(
    project_id: int = Query(..., description="Project to export from (single project required)"),
    start_date: date = Query(..., description="Window start (YYYY-MM-DD)"),
    end_date: date = Query(..., description="Window end (YYYY-MM-DD)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    occasion_length_days: int = Query(1, ge=1, le=30, description="Length of one occasion in days"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Stream a site x occasion detection-history CSV, the shape occupancy models
    in R expect (camtrapR / unmarked). One row per (species, site); the o1..oK
    columns hold the detection history for that site:
    - `1` — the species was detected at the site in that occasion
    - `0` — the site was active that occasion with no detection
    - empty — the site was inactive that occasion (NA in unmarked / camtrapR)

    A "site" is the survey station, not a physical camera: cameras at one place
    pool into a single row, and a camera swap stays the same row. Drop straight
    into unmarked:

        df  <- read.csv("detection-history.csv")
        y   <- as.matrix(df[df$species == "fox", grep("^o", names(df))])
        umf <- unmarkedFrameOccu(y = y)
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    if not accessible_project_ids:
        raise HTTPException(status_code=403, detail="No access to this project.")
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    history = await build_site_detection_history(
        db=db,
        project_ids=accessible_project_ids,
        start_date=start_date,
        end_date=end_date,
        site_ids=site_id_list,
        species_subset=None,
        occasion_length_days=occasion_length_days,
    )

    site_ids_order = history["site_ids"]
    site_names = history["site_names"]
    occ_cols = [f"o{idx + 1}" for idx, _s, _e in history["occasions"]]

    # species is the stored label, common_name the name the project shows.
    project_row = (await db.execute(
        select(Project.classification_model, Project.label_language).where(Project.id == project_id)
    )).one()
    names = label_names(*project_row)

    def stream():
        yield "species,common_name,site_id,site_name," + ",".join(occ_cols) + "\n"
        for species in sorted(history["matrices"].keys()):
            matrix = history["matrices"][species]
            common_name = _csv_escape(display_name(species, names))
            for row_idx, site_id in enumerate(site_ids_order):
                name = _csv_escape(site_names.get(site_id, ""))
                cells = ",".join("" if c is None else str(c) for c in matrix[row_idx])
                yield f"{_csv_escape(species)},{common_name},{site_id},{name},{cells}\n"

    filename = f"detection-history-project-{project_id}-{start_date}-to-{end_date}.csv"
    return StreamingResponse(
        stream(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class PipelineStatusResponse(BaseModel):
    """Image processing pipeline status"""
    pending: int
    classified: int
    total_images: int
    person_count: int
    vehicle_count: int
    animal_count: int
    empty_count: int


@router.get(
    "/pipeline-status",
    response_model=PipelineStatusResponse,
)
async def get_pipeline_status(
    project_id: Optional[int] = Query(None, description="Filter to a single project"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Image processing pipeline status and per-image category breakdown.

    Each visible image is bucketed into exactly one of person, vehicle, animal,
    or empty (in that priority order). Verified images draw on HumanObservation;
    unverified images draw on Detection, with classification threshold applied
    for the animal bucket. The four counts sum to the project's total visible
    images that are either verified or fully classified.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    if not accessible_project_ids:
        return PipelineStatusResponse(
            pending=0, classified=0, total_images=0,
            person_count=0, vehicle_count=0, animal_count=0, empty_count=0,
        )

    # Pipeline progress counts
    pending_conditions = [
        Camera.project_id.in_(accessible_project_ids),
        Image.status != "classified",
    ]
    if site_id_list:
        pending_conditions.append(_site_image_condition(site_id_list))
    pending_result = await db.execute(
        select(func.count(Image.id))
        .join(Camera)
        .where(and_(*pending_conditions))
    )
    pending = pending_result.scalar_one()

    classified_conditions = [
        Camera.project_id.in_(accessible_project_ids),
        Image.status == "classified",
        Image.is_hidden == False,
    ]
    if site_id_list:
        classified_conditions.append(_site_image_condition(site_id_list))
    classified_result = await db.execute(
        select(func.count(Image.id))
        .join(Camera)
        .where(and_(*classified_conditions))
    )
    classified = classified_result.scalar_one()

    # Per-image category breakdown. An image is in scope when it is visible
    # AND either verified or fully classified, so in-progress images are not
    # pre-bucketed as empty. Verified images use HumanObservation; unverified
    # images use Detection (and Classification with the per-species threshold
    # for animals). Priority on overlap is person > vehicle > animal > empty,
    # so the four counts add up to the visible-and-decided image total.
    site_clause = (
        "AND i.deployment_id IN (SELECT d.id FROM deployments d WHERE d.site_id = ANY(:site_ids))"
        if site_id_list else ""
    )
    category_sql = text(f"""
        WITH scope AS (
            SELECT
                i.id,
                i.is_verified,
                p.detection_threshold,
                p.classification_thresholds
            FROM images i
            JOIN cameras c ON i.camera_id = c.id
            JOIN projects p ON c.project_id = p.id
            WHERE c.project_id = ANY(:project_ids)
              AND i.is_hidden = FALSE
              AND (i.is_verified = TRUE OR i.status = 'classified')
              {site_clause}
        ),
        -- MATERIALIZED is load-bearing. Without it postgres inlines this CTE
        -- and each of the three booleans below is then recomputed once per
        -- reference in the final SELECT: has_person four times, has_vehicle
        -- three, has_animal twice. Measured on demo, that was 1,853,205
        -- shared buffer hits against 639,489, and 2.08 s against 0.72 s, for
        -- byte-identical results.
        categorized AS MATERIALIZED (
            SELECT
                (
                    (s.is_verified AND EXISTS (
                        SELECT 1 FROM human_observations ho
                        WHERE ho.image_id = s.id AND ho.species = 'person'
                    ))
                    OR
                    (NOT s.is_verified AND EXISTS (
                        SELECT 1 FROM detections d
                        WHERE d.image_id = s.id
                          AND d.category = 'person'
                          AND d.confidence >= s.detection_threshold
                    ))
                ) AS has_person,
                (
                    (s.is_verified AND EXISTS (
                        SELECT 1 FROM human_observations ho
                        WHERE ho.image_id = s.id AND ho.species = 'vehicle'
                    ))
                    OR
                    (NOT s.is_verified AND EXISTS (
                        SELECT 1 FROM detections d
                        WHERE d.image_id = s.id
                          AND d.category = 'vehicle'
                          AND d.confidence >= s.detection_threshold
                    ))
                ) AS has_vehicle,
                (
                    (s.is_verified AND EXISTS (
                        SELECT 1 FROM human_observations ho
                        WHERE ho.image_id = s.id
                          AND ho.species NOT IN ('person', 'vehicle')
                    ))
                    OR
                    (NOT s.is_verified AND EXISTS (
                        SELECT 1 FROM detections d
                        JOIN classifications cl ON cl.detection_id = d.id
                        WHERE d.image_id = s.id
                          AND d.category = 'animal'
                          AND d.confidence >= s.detection_threshold
                          AND cl.confidence >= COALESCE(
                              (s.classification_thresholds->'overrides'->>cl.species)::float,
                              (s.classification_thresholds->>'default')::float,
                              0.0
                          )
                    ))
                ) AS has_animal
            FROM scope s
        )
        SELECT
            COALESCE(SUM(CASE WHEN has_person THEN 1 ELSE 0 END), 0) AS person_count,
            COALESCE(SUM(CASE WHEN NOT has_person AND has_vehicle THEN 1 ELSE 0 END), 0) AS vehicle_count,
            COALESCE(SUM(CASE WHEN NOT has_person AND NOT has_vehicle AND has_animal THEN 1 ELSE 0 END), 0) AS animal_count,
            COALESCE(SUM(CASE WHEN NOT has_person AND NOT has_vehicle AND NOT has_animal THEN 1 ELSE 0 END), 0) AS empty_count
        FROM categorized
    """)
    category_params: Dict[str, Any] = {"project_ids": accessible_project_ids}
    if site_id_list:
        category_params["site_ids"] = site_id_list
    category_row = (await db.execute(category_sql, category_params)).one()

    return PipelineStatusResponse(
        pending=pending,
        classified=classified,
        total_images=pending + classified,
        person_count=int(category_row.person_count or 0),
        vehicle_count=int(category_row.vehicle_count or 0),
        animal_count=int(category_row.animal_count or 0),
        empty_count=int(category_row.empty_count or 0),
    )


class DetectionCountSpecies(BaseModel):
    species: str
    count: int


class DetectionCountResponse(BaseModel):
    total: int
    species: List[DetectionCountSpecies]


@router.get(
    "/detection-count",
    response_model=DetectionCountResponse,
)
async def get_detection_count(
    project_id: int = Query(..., description="Project ID (required)"),
    threshold: float = Query(..., description="Confidence threshold (0-1)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Count detections per species at a given confidence threshold.

    Verified images use human observation counts (unaffected by threshold).
    Unverified images count AI classifications above the threshold.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    counts = await get_preferred_species_counts(
        db=db,
        project_ids=accessible_project_ids,
        site_ids=site_id_list,
        detection_threshold=threshold,
    )
    species_list = [
        DetectionCountSpecies(species=c['species'], count=c['count']) for c in counts
    ]
    total = sum(s.count for s in species_list)

    return DetectionCountResponse(total=total, species=species_list)


class IndependenceSummarySpecies(BaseModel):
    species: str
    raw_count: int
    independent_count: int
    independent_event_count: int


class IndependenceSummaryResponse(BaseModel):
    raw_total: int
    independent_total: int
    independent_event_total: int
    species: List[IndependenceSummarySpecies]


@router.get(
    "/independence-summary",
    response_model=IndependenceSummaryResponse,
)
async def get_independence_summary(
    project_id: int = Query(..., description="Project ID (required)"),
    interval_minutes: Optional[int] = Query(None, description="Override interval (uses project setting if omitted)"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Compare raw detection counts vs independence-filtered event counts.

    Returns per-species breakdown showing the effect of the independence interval.
    If interval_minutes is provided, uses that instead of the project's saved setting.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    interval = interval_minutes if interval_minutes is not None else await _get_independence_interval(db, project_id)

    if interval == 0:
        return IndependenceSummaryResponse(
            raw_total=0,
            independent_total=0,
            independent_event_total=0,
            species=[],
        )

    # Get raw counts (no independence filtering)
    raw_counts = await get_preferred_species_counts(
        db=db,
        project_ids=accessible_project_ids,
        site_ids=site_id_list,
    )

    # Independence-filtered counts: per species the sum of MaxN per event
    # (count) and the number of events, from one run of the event query.
    indep_counts = await get_independent_species_counts(
        db=db,
        project_ids=accessible_project_ids,
        interval_minutes=interval,
        site_ids=site_id_list,
    )

    # Build lookups
    indep_lookup = {c['species']: c['count'] for c in indep_counts}
    event_lookup = {c['species']: c['events'] for c in indep_counts}

    # Merge: use raw species list as base (it has all species)
    species_list = []
    raw_total = 0
    indep_total = 0
    event_total = 0
    for rc in raw_counts:
        sp = rc['species']
        raw_c = rc['count']
        indep_c = indep_lookup.get(sp, 0)
        event_c = event_lookup.get(sp, 0)
        raw_total += raw_c
        indep_total += indep_c
        event_total += event_c
        species_list.append(IndependenceSummarySpecies(
            species=sp,
            raw_count=raw_c,
            independent_count=indep_c,
            independent_event_count=event_c,
        ))

    return IndependenceSummaryResponse(
        raw_total=raw_total,
        independent_total=indep_total,
        independent_event_total=event_total,
        species=species_list,
    )


# ==================== Demographics ====================


class DemographicValue(BaseModel):
    value: str
    count: int


class DemographicResponse(BaseModel):
    field: str
    species: Optional[str] = None
    values: List[DemographicValue]
    total: int


@router.get(
    "/demographics",
    response_model=DemographicResponse,
)
async def get_demographics(
    project_id: Optional[int] = Query(None),
    field: str = Query("sex", description="'sex' or 'life_stage'"),
    species: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    site_ids: Optional[str] = Query(None),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get sex or life_stage distribution from verified human observations.

    Only counts verified observations because sex and life_stage are
    human-entered data (the AI does not predict them).
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)

    if field not in ("sex", "life_stage", "behavior"):
        from fastapi import HTTPException, status as http_status
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="field must be 'sex', 'life_stage', or 'behavior'",
        )

    # Pick the column to group by
    group_col = (
        HumanObservation.sex if field == "sex"
        else HumanObservation.life_stage if field == "life_stage"
        else HumanObservation.behavior
    )

    filters = [
        Camera.project_id.in_(accessible_project_ids),
        Image.is_verified == True,
        Image.is_hidden == False,
    ]
    if species:
        filters.append(func.lower(HumanObservation.species) == species.lower())
    if start_date:
        filters.append(Image.captured_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        filters.append(Image.captured_at <= datetime.combine(end_date, datetime.max.time()))
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    if site_id_list:
        filters.append(_site_image_condition(site_id_list))

    query = (
        select(group_col, func.sum(HumanObservation.count).label("total"))
        .join(Image, HumanObservation.image_id == Image.id)
        .join(Camera, Image.camera_id == Camera.id)
        .where(and_(*filters))
        .group_by(group_col)
        .order_by(func.sum(HumanObservation.count).desc())
    )

    result = await db.execute(query)
    rows = result.all()

    values = [DemographicValue(value=row[0] or "unknown", count=row[1]) for row in rows]
    total = sum(v.count for v in values)

    return DemographicResponse(
        field=field,
        species=species,
        values=values,
        total=total,
    )


# ==================== Verification Progress ====================


class VerificationProgressResponse(BaseModel):
    total: int
    verified: int
    percentage: float
    label: str


@router.get(
    "/verification-progress",
    response_model=VerificationProgressResponse,
)
async def get_verification_progress(
    project_id: Optional[int] = Query(None),
    label: Optional[str] = Query(None, description="Filter: 'all', 'empty', 'person', 'vehicle', or a species name"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    site_ids: Optional[str] = Query(None),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get verification progress (verified / total images) with optional label filter.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    base_filters: list = [
        Camera.project_id.in_(accessible_project_ids),
        Image.is_hidden == False,
        Image.status == "classified",
    ]
    if start_date:
        base_filters.append(Image.captured_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        base_filters.append(Image.captured_at <= datetime.combine(end_date, datetime.max.time()))
    if site_id_list:
        base_filters.append(_site_image_condition(site_id_list))

    effective_label = label or "all"

    # Label-specific subquery filter (narrows the image set)
    label_filter = None
    if effective_label == "empty":
        # Images with no visible detections AND no human observations
        has_human_obs = (
            select(1)
            .select_from(HumanObservation)
            .where(HumanObservation.image_id == Image.id)
            .correlate(Image)
            .exists()
        )
        label_filter = and_(
            ~has_visible_person_or_vehicle(),
            ~has_visible_animal(),
            ~has_human_obs,
        )
    elif effective_label in ("person", "vehicle"):
        label_filter = Image.id.in_(
            select(Detection.image_id)
            .join(Image, Detection.image_id == Image.id)
            .join(Camera, Image.camera_id == Camera.id)
            .join(Project, Camera.project_id == Project.id)
            .where(
                Detection.category == effective_label,
                Detection.confidence >= Project.detection_threshold,
            )
            .distinct()
        )
    elif effective_label != "all":
        # Species name filter
        from sqlalchemy import or_ as sa_or
        label_filter = sa_or(
            # Unverified: AI classification
            and_(
                Image.is_verified == False,
                Image.id.in_(
                    select(Image.id)
                    .join(Detection)
                    .join(Classification)
                    .join(Camera, Image.camera_id == Camera.id)
                    .join(Project, Camera.project_id == Project.id)
                    .where(
                        func.lower(Classification.species) == effective_label.lower(),
                        Detection.confidence >= Project.detection_threshold,
                        classification_passes_threshold(),
                    )
                ),
            ),
            # Verified: human observation
            and_(
                Image.is_verified == True,
                Image.id.in_(
                    select(Image.id)
                    .join(HumanObservation)
                    .where(func.lower(HumanObservation.species) == effective_label.lower())
                ),
            ),
        )

    # One query, not two: the verified count differs only by is_verified.
    # Project is joined for the thresholds the shared visible-detection
    # predicates read; the counts themselves do not need it.
    count_q = (
        select(func.count(Image.id), func.count(Image.id).filter(Image.is_verified == True))
        .join(Camera, Image.camera_id == Camera.id)
        .join(Project, Camera.project_id == Project.id)
        .where(and_(*base_filters))
    )
    if label_filter is not None:
        count_q = count_q.where(label_filter)
    total, verified = (await db.execute(count_q)).one()

    percentage = round((verified / total) * 100) if total > 0 else 0.0

    return VerificationProgressResponse(
        total=total,
        verified=verified,
        percentage=percentage,
        label=effective_label,
    )


class VerificationProgressAllResponse(BaseModel):
    rows: List[VerificationProgressResponse]


@router.get(
    "/verification-progress-all",
    response_model=VerificationProgressAllResponse,
)
async def get_verification_progress_all(
    project_id: Optional[int] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    site_ids: Optional[str] = Query(None),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Get verification progress for ALL labels in a single call.

    Returns one row per observed species (plus "all") sorted by percentage
    ascending so the least-verified labels appear first.
    """
    accessible_project_ids = narrow_to_project(accessible_project_ids, project_id)
    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)

    base_filters: list = [
        Camera.project_id.in_(accessible_project_ids),
        Image.is_hidden == False,
        Image.status == "classified",
    ]
    if start_date:
        base_filters.append(Image.captured_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        base_filters.append(Image.captured_at <= datetime.combine(end_date, datetime.max.time()))
    if site_id_list:
        base_filters.append(_site_image_condition(site_id_list))

    # Every total below comes with a verified count that differs only by
    # `is_verified`, so one query with a FILTER aggregate answers both. This
    # endpoint used to run nine queries where five do, and the two most
    # expensive of them were the same query twice.
    verified_count = func.count(Image.id).filter(Image.is_verified == True)

    # "All images" totals
    total_all, verified_all = (await db.execute(
        select(func.count(Image.id), verified_count)
        .join(Camera).where(and_(*base_filters))
    )).one()

    rows = [VerificationProgressResponse(
        total=total_all,
        verified=verified_all,
        percentage=round((verified_all / total_all) * 100) if total_all > 0 else 0.0,
        label="all",
    )]

    # Per-species: an image counts towards a species' total if it has
    # EITHER a HumanObservation of that species (verified path) OR an
    # above-threshold AI Classification of that species (unverified
    # path). Querying only HumanObservation, like this used to, made
    # the total identical to the verified count for every species,
    # which showed up as a permanent 100% bar.
    from sqlalchemy import union_all
    verified_species_src = (
        select(
            HumanObservation.species.label("species"),
            Image.id.label("image_id"),
            Image.is_verified.label("is_verified"),
        )
        .join(Image, HumanObservation.image_id == Image.id)
        .join(Camera, Image.camera_id == Camera.id)
        .where(and_(*base_filters, Image.is_verified == True))
    )
    unverified_species_src = (
        select(
            Classification.species.label("species"),
            Image.id.label("image_id"),
            Image.is_verified.label("is_verified"),
        )
        .join(Detection, Classification.detection_id == Detection.id)
        .join(Image, Detection.image_id == Image.id)
        .join(Camera, Image.camera_id == Camera.id)
        .join(Project, Camera.project_id == Project.id)
        .where(and_(
            *base_filters,
            Image.is_verified == False,
            Detection.confidence >= Project.detection_threshold,
            classification_passes_threshold(),
        ))
    )
    species_source = union_all(verified_species_src, unverified_species_src).subquery()
    species_q = (
        select(
            species_source.c.species,
            func.count(func.distinct(species_source.c.image_id)).label("total"),
            func.count(func.distinct(species_source.c.image_id))
                .filter(species_source.c.is_verified == True)
                .label("verified"),
        )
        .group_by(species_source.c.species)
    )
    species_result = await db.execute(species_q)
    for row in species_result.all():
        # person, vehicle, and empty get dedicated detection-based rows
        # below. The species union can also produce them (as human
        # observation or classifier labels), which duplicated the label
        # in the response and showed two different bars for one thing.
        if row.species in ("person", "vehicle", "empty"):
            continue
        sp_total = row.total
        sp_verified = row.verified
        rows.append(VerificationProgressResponse(
            total=sp_total,
            verified=sp_verified,
            percentage=round((sp_verified / sp_total) * 100) if sp_total > 0 else 0.0,
            label=row.species,
        ))

    # Person and Vehicle rows: images with at least one detection of that category
    for category in ["person", "vehicle"]:
        cat_subq = (
            select(func.distinct(Detection.image_id))
            .join(Image, Detection.image_id == Image.id)
            .join(Camera, Image.camera_id == Camera.id)
            .join(Project, Camera.project_id == Project.id)
            .where(
                Detection.category == category,
                Detection.confidence >= Project.detection_threshold,
                Camera.project_id.in_(accessible_project_ids),
                Image.is_hidden == False,
            )
        )
        cat_filter = Image.id.in_(cat_subq)
        cat_total, cat_verified = (await db.execute(
            select(func.count(Image.id), verified_count)
            .join(Camera).where(and_(*base_filters, cat_filter))
        )).one()
        if cat_total > 0:
            rows.append(VerificationProgressResponse(
                total=cat_total,
                verified=cat_verified,
                percentage=round((cat_verified / cat_total) * 100) if cat_total > 0 else 0.0,
                label=category,
            ))

    # "Empty" row: images with no visible detections and no human observations
    # The same "does this image show anything" as the images list uses, from
    # the one definition. NOT EXISTS rather than NOT IN is also safer here:
    # NOT IN against a subquery that ever yields NULL matches nothing, which
    # would have silently reported zero empty images.
    has_vis_pv = has_visible_person_or_vehicle()
    has_vis_animal = has_visible_animal()
    has_human_obs = (
        select(1)
        .select_from(HumanObservation)
        .where(HumanObservation.image_id == Image.id)
        .correlate(Image)
        .exists()
    )
    empty_filter = and_(~has_vis_pv, ~has_vis_animal, ~has_human_obs)
    # This was the most expensive query in the endpoint and it ran twice, once
    # for the total and once for the verified count, at 773 ms each. Project is
    # joined for the thresholds the EXISTS clauses read.
    empty_total, empty_verified = (await db.execute(
        select(func.count(Image.id), verified_count)
        .join(Camera, Image.camera_id == Camera.id)
        .join(Project, Camera.project_id == Project.id)
        .where(and_(*base_filters, empty_filter))
    )).one()
    if empty_total > 0:
        rows.append(VerificationProgressResponse(
            total=empty_total,
            verified=empty_verified,
            percentage=round((empty_verified / empty_total) * 100) if empty_total > 0 else 0.0,
            label="empty",
        ))

    # Sort by total images descending (most images first), keep "all" pinned at top
    all_row = rows[0]
    rest = sorted(rows[1:], key=lambda r: r.total, reverse=True)
    rows = [all_row] + rest

    return VerificationProgressAllResponse(rows=rows)


class PerformanceAggregateRow(BaseModel):
    """Per-species instance-level comparison between human and AI counts"""
    species: str
    human_count: int
    ai_count: int
    diff: int  # ai_count - human_count, negative means AI under-counts


class PerformanceSiteRow(BaseModel):
    """Per-site accuracy and empty-trigger rate over the verified images.

    The site comes from each image's own deployment, so historical images
    count at the place the camera stood when they were taken. Accuracy is
    the diagonal share of the site's paired subjects, the same rule as
    matrix_accuracy. An empty trigger is a verified image where the
    validator recorded nothing."""
    site_id: Optional[int]  # None when the image's deployment has no site
    site_name: str
    verified_images: int
    subjects: int
    accuracy: float
    empty_images: int
    empty_rate: float


class PerformanceResponse(BaseModel):
    """Performance data for a project: aggregate + confusion matrix"""
    total_verified_images: int
    aggregate: List[PerformanceAggregateRow]
    matrix_classes: List[str]
    matrix: List[List[int]]
    matrix_row_totals: List[int]
    matrix_col_totals: List[int]
    matrix_correct: int
    matrix_accuracy: float
    matrix_subjects: int  # cells in the matrix, one per paired subject
    by_site: List[PerformanceSiteRow]


def pair_verified_images(
    images: list,
    detection_threshold: float,
    classification_thresholds: Optional[dict],
    site_by_deployment: Dict[Optional[int], tuple],
):
    """
    One pass over the verified images: aggregate per-species instance
    counts, the (truth, prediction) subject pairs for the confusion
    matrix, and the per-site accumulators for the by-site table.

    Pure, so the pairing and the site accounting are testable without a
    database. site_by_deployment maps a deployment id to (site_id,
    site_name); images without a resolved site land on the (None, None)
    key, fail closed like everywhere else.

    Images are counted per case first, and each distinct case is paired
    once. Most images are the same case, one fox seen and one fox predicted
    at one site, and the threshold check runs this function 21 times, so
    pairing image by image took 15 seconds on 27,000 images.
    """
    from collections import Counter, defaultdict

    # (site, human labels, AI labels) -> number of images
    cases: Counter = Counter()
    for image in images:
        # ----- Human side: species -> number of individuals -----
        # Sum HumanObservation.count for every observation row on this image.
        image_human: Dict[str, int] = {}
        for obs in image.human_observations:
            image_human[obs.species] = image_human.get(obs.species, 0) + obs.count

        # ----- AI side: one label per visible detection -----
        # "Visible" = passes detection_threshold AND (for animals) passes the
        # per-species classification_threshold. Mirrors images.py:785-808.
        image_ai: List[str] = []
        for d in image.detections:
            if d.confidence < detection_threshold:
                continue
            if d.category in ("person", "vehicle"):
                image_ai.append(d.category)
            elif d.category == "animal" and d.classifications:
                cls = d.classifications[0]
                cls_thresh = effective_classification_threshold(
                    classification_thresholds, cls.species,
                )
                if cls.confidence >= cls_thresh:
                    image_ai.append(cls.species)

        cases[(
            site_by_deployment.get(image.deployment_id, (None, None)),
            tuple(sorted(image_human.items())),
            tuple(sorted(image_ai)),
        )] += 1

    human_counts: Counter = Counter()  # aggregate: human instances by species
    ai_counts: Counter = Counter()     # aggregate: AI instances by species
    matrix_counts: Counter = Counter() # matrix: (gt, pred) -> subjects
    site_acc: Dict[tuple, dict] = defaultdict(
        lambda: {"images": 0, "subjects": 0, "correct": 0, "empty": 0}
    )

    for (site, human_key, ai_key), n_images in cases.items():
        case_human = dict(human_key)
        case_ai = Counter(ai_key)
        for species, count in case_human.items():
            human_counts[species] += count * n_images
        for label, count in case_ai.items():
            ai_counts[label] += count * n_images
        # One cell per subject, so an image holding a person and a car adds
        # two agreements instead of one agreement and one false error.
        pairs = pair_image_labels(case_human, case_ai)
        for pair in pairs:
            matrix_counts[pair] += n_images

        acc = site_acc[site]
        acc["images"] += n_images
        acc["subjects"] += len(pairs) * n_images
        acc["correct"] += sum(1 for gt, pred in pairs if gt == pred) * n_images
        if not case_human:
            acc["empty"] += n_images

    return human_counts, ai_counts, matrix_counts, site_acc


@dataclass(slots=True)
class VerifiedDetection:
    """A detection as pair_verified_images reads it."""
    confidence: float
    category: Optional[str]
    classifications: list = field(default_factory=list)  # rows with species, confidence


@dataclass(slots=True)
class VerifiedImage:
    """A verified image as pair_verified_images reads it."""
    deployment_id: Optional[int]
    human_observations: list = field(default_factory=list)  # rows with species, count
    detections: List[VerifiedDetection] = field(default_factory=list)


async def _load_verified_images(
    db: AsyncSession,
    project_id: int,
    site_id_list: Optional[List[int]] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> List[VerifiedImage]:
    """
    Verified, classified, non-hidden images of a project with their
    detections and human observations. The input of every comparison
    between the AI and the validators. Site and date filters apply when set.

    Plain columns and not ORM objects, on purpose. A project holds tens of
    thousands of verified images, and building a full Image, Detection and
    Classification object for each took 8 of the 10 seconds of the
    performance page on a project with 27,000 of them. load_only did not
    help, the cost is per object and not per column.
    """
    conditions = [
        Camera.project_id == project_id,
        Image.is_verified == True,
        Image.status == "classified",
        Image.is_hidden == False,
    ]
    if site_id_list:
        conditions.append(_site_image_condition(site_id_list))
    if start_date is not None:
        conditions.append(
            Image.captured_at >= datetime.combine(start_date, datetime.min.time())
        )
    if end_date is not None:
        conditions.append(
            Image.captured_at <= datetime.combine(end_date, datetime.max.time())
        )
    image_rows = (
        select(Image.id, Image.deployment_id)
        .join(Camera, Image.camera_id == Camera.id)
        .where(*conditions)
    )
    image_ids = image_rows.with_only_columns(Image.id)

    images: Dict[int, VerifiedImage] = {
        row.id: VerifiedImage(deployment_id=row.deployment_id)
        for row in (await db.execute(image_rows)).all()
    }

    observation_rows = await db.execute(
        select(HumanObservation.image_id, HumanObservation.species, HumanObservation.count)
        .where(HumanObservation.image_id.in_(image_ids))
    )
    for row in observation_rows.all():
        images[row.image_id].human_observations.append(row)

    detections: Dict[int, VerifiedDetection] = {}
    detection_rows = await db.execute(
        select(Detection.id, Detection.image_id, Detection.confidence, Detection.category)
        .where(Detection.image_id.in_(image_ids))
    )
    for row in detection_rows.all():
        detection = VerifiedDetection(confidence=row.confidence, category=row.category)
        detections[row.id] = detection
        images[row.image_id].detections.append(detection)

    classification_rows = await db.execute(
        select(Classification.detection_id, Classification.species, Classification.confidence)
        .join(Detection, Detection.id == Classification.detection_id)
        .where(Detection.image_id.in_(image_ids))
        .order_by(Classification.id)
    )
    for row in classification_rows.all():
        detections[row.detection_id].classifications.append(row)

    return list(images.values())


# Thresholds tried by the threshold check, 0% to 95% in 5% steps. At 100%
# nothing passes, so precision is undefined there.
THRESHOLD_CHECK_STEPS = [round(i * 0.05, 2) for i in range(20)]
# Fewer verified examples than this and the curve is noise, so no suggestion.
THRESHOLD_CHECK_MIN_SUPPORT = 20
# F1 within this of the best counts as the best. Smaller gains are noise and
# not worth moving a threshold for.
THRESHOLD_CHECK_F1_TOLERANCE = 0.01
ThresholdCheckMode = Literal["detection", "default", "species"]
# Labels the classifier never outputs, so no classification threshold
# touches them.
NON_CLASSIFIER_LABELS = {EMPTY, "person", "vehicle"}


def _precision_recall_f1(tp: int, predicted: int, actual: int):
    precision = tp / predicted if predicted else None
    recall = tp / actual if actual else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall > 0
        else None
    )
    return precision, recall, f1


def threshold_check(
    images: list,
    detection_threshold: float,
    classification_thresholds: Optional[dict],
    mode: ThresholdCheckMode,
    current: float,
    species: Optional[str] = None,
):
    """
    Precision, recall and F1 at every step of THRESHOLD_CHECK_STEPS, by
    rerunning pair_verified_images with one threshold changed, so the
    numbers follow the same pairing rules as the performance pages. Each
    mode scores exactly what its slider controls:

    - detection: the detection threshold moves, scored as "something is
      there", any animal, person or vehicle against empty, whatever the
      species.
    - default: the classification default moves, scored over every species
      without an override, pooled, so common species weigh most.
    - species: that species' override moves, scored on its own row and
      column of the matrix.

    Returns (support, steps, suggested). Support is the number of true
    subjects being scored, the same at every step. Suggested is None below
    THRESHOLD_CHECK_MIN_SUPPORT. Otherwise it is `current` itself when that
    scores within THRESHOLD_CHECK_F1_TOLERANCE of the best F1, else the
    near-best step closest to `current`. F1 is often flat over a wide range,
    and moving a threshold far for a gain that is noise helps nobody.
    """
    if (mode == "species") != (species is not None):
        raise ValueError("species is required in species mode and only there")
    thresholds = classification_thresholds or {}
    overrides = thresholds.get("overrides") or {}

    def hit(label: str) -> bool:
        if mode == "detection":
            return label != EMPTY
        if mode == "default":
            return label not in NON_CLASSIFIER_LABELS and label not in overrides
        return label == species

    def score(t: float) -> dict:
        det_t, cls_t = detection_threshold, thresholds
        if mode == "detection":
            det_t = t
        elif mode == "default":
            cls_t = {**thresholds, "default": t}
        else:
            cls_t = {**thresholds, "overrides": {**overrides, species: t}}
        _, _, matrix_counts, _ = pair_verified_images(images, det_t, cls_t, {})

        tp = predicted = actual = 0
        for (gt, pred), count in matrix_counts.items():
            if hit(pred):
                predicted += count
            if hit(gt):
                actual += count
                # Detection only asks whether something is there; the
                # classification modes need the right species.
                if hit(pred) and (mode == "detection" or gt == pred):
                    tp += count
        precision, recall, f1 = _precision_recall_f1(tp, predicted, actual)
        return {"threshold": t, "precision": precision, "recall": recall,
                "f1": f1, "support": actual}

    steps = [score(t) for t in THRESHOLD_CHECK_STEPS]
    now = score(current)
    support = now["support"]

    scored = [s for s in steps + [now] if s["f1"] is not None]
    suggested = None
    if support >= THRESHOLD_CHECK_MIN_SUPPORT and scored:
        good_enough = max(s["f1"] for s in scored) - THRESHOLD_CHECK_F1_TOLERANCE
        if now["f1"] is not None and now["f1"] >= good_enough:
            suggested = current
        else:
            suggested = min(
                (s for s in steps if s["f1"] is not None and s["f1"] >= good_enough),
                key=lambda s: abs(s["threshold"] - current),
            )["threshold"]
    for s in steps:
        del s["support"]
    return support, steps, suggested


class ThresholdCheckStep(BaseModel):
    threshold: float
    precision: Optional[float]
    recall: Optional[float]
    f1: Optional[float]


class ThresholdCheckResponse(BaseModel):
    mode: ThresholdCheckMode
    species: Optional[str]
    verified_images: int
    support: int
    min_support: int
    steps: List[ThresholdCheckStep]
    suggested: Optional[float]


@router.get("/threshold-check", response_model=ThresholdCheckResponse)
async def get_threshold_check(
    project_id: int = Query(..., description="Project to check"),
    mode: ThresholdCheckMode = Query(..., description="Which slider to check"),
    species: Optional[str] = Query(
        None, description="Species whose override to check, species mode only",
    ),
    current: float = Query(
        ..., ge=0.0, le=1.0, description="The slider's value now, saved or not",
    ),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(require_project_admin_access),
):
    """
    How precision, recall and F1 change with one threshold, measured on all
    verified images of the project, for the threshold check on the settings
    page. Admin only, because only admins set thresholds; admins are never
    site restricted, so no scope applies. No site or date filters on
    purpose: a threshold is project wide, so it is judged on all the data.
    The other thresholds stay at their saved values.
    """
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    if (mode == "species") != (species is not None):
        raise HTTPException(
            status_code=422, detail="Pass species in species mode, and only there",
        )

    images = await _load_verified_images(db, project_id)
    # Seconds of pure calculation on a large project, so off the event loop,
    # or this worker answers nobody else meanwhile.
    support, steps, suggested = await asyncio.to_thread(
        threshold_check,
        images, project.detection_threshold, project.classification_thresholds,
        mode, current, species,
    )
    return ThresholdCheckResponse(
        mode=mode,
        species=species,
        verified_images=len(images),
        support=support,
        min_support=THRESHOLD_CHECK_MIN_SUPPORT,
        steps=steps,
        suggested=suggested,
    )


@router.get("/performance", response_model=PerformanceResponse)
async def get_performance(
    project_id: int = Query(..., description="Project to compute performance for"),
    site_ids: Optional[str] = Query(None, description="Comma-separated site IDs"),
    start_date: Optional[date] = Query(None, description="Window start (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Window end (YYYY-MM-DD)"),
    accessible_project_ids: List[int] = Depends(get_accessible_project_ids),
    db: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(current_verified_user),
):
    """
    Compare AI predictions against human verifications for a project,
    optionally narrowed by camera ids and a captured_at date window.

    Returns two views computed in a single pass over the verified images:

    - Aggregate per-species instance counts (sum of human observation counts
      vs count of visible AI detections). Good for spotting per-species bias.
    - Subject-level confusion matrix, including empty/person/vehicle as
      classes. Good for spotting which species the AI confuses for which.

    The matrix pairs subject by subject rather than collapsing each image to
    one label per side, because an image with a person next to a car holds
    two correct predictions, not one right and one wrong. See
    utils/performance_pairing.py for the pairing rules. Both views therefore
    count subjects and agree with each other.

    Both views honor the project's detection and classification thresholds
    so the comparison matches what the user sees in the rest of the UI.
    """
    if project_id not in accessible_project_ids:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this project",
        )

    # Load project for per-species classification thresholds.
    project_result = await db.execute(
        select(Project).where(Project.id == project_id)
    )
    project = project_result.scalar_one_or_none()
    if not project:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found",
        )

    site_id_list = await _scoped_site_ids(current_user, project_id, db, site_ids)
    images = await _load_verified_images(
        db, project_id, site_id_list, start_date, end_date,
    )

    # Site per deployment, for the by-site rows. Resolved through each
    # image's own deployment, which is time-correct for historical data.
    dep_result = await db.execute(
        select(Deployment.id, Deployment.site_id, Site.name)
        .join(Camera, Deployment.camera_id == Camera.id)
        .outerjoin(Site, Site.id == Deployment.site_id)
        .where(Camera.project_id == project_id)
    )
    site_by_deployment = {
        row.id: (row.site_id, row.name) for row in dep_result.all()
    }

    human_counts, ai_counts, matrix_counts, site_acc = pair_verified_images(
        images,
        project.detection_threshold,
        project.classification_thresholds,
        site_by_deployment,
    )

    # One row per site, biggest support first so a 2-image site never tops
    # the list by accident.
    by_site = [
        PerformanceSiteRow(
            site_id=site_id,
            site_name=site_name or "No site",
            verified_images=acc["images"],
            subjects=acc["subjects"],
            accuracy=(acc["correct"] / acc["subjects"]) if acc["subjects"] else 0.0,
            empty_images=acc["empty"],
            empty_rate=(acc["empty"] / acc["images"]) if acc["images"] else 0.0,
        )
        for (site_id, site_name), acc in site_acc.items()
    ]
    by_site.sort(key=lambda r: r.verified_images, reverse=True)

    # Build aggregate rows, sorted by max(human, ai) descending so the most
    # prominent species sit at the top of the table. By name first, so equal
    # counts keep one order: a set comes out differently in every worker.
    all_species = sorted(set(human_counts) | set(ai_counts))
    aggregate_rows = [
        PerformanceAggregateRow(
            species=species,
            human_count=human_counts.get(species, 0),
            ai_count=ai_counts.get(species, 0),
            diff=ai_counts.get(species, 0) - human_counts.get(species, 0),
        )
        for species in all_species
    ]
    aggregate_rows.sort(
        key=lambda r: max(r.human_count, r.ai_count),
        reverse=True,
    )

    # Build matrix class list: empty, person, vehicle first (guaranteed
    # present even if zero), then species alphabetical.
    seen_classes = {gt for gt, _ in matrix_counts} | {pred for _, pred in matrix_counts}
    fixed_head = ["empty", "person", "vehicle"]
    species_classes = sorted(seen_classes - set(fixed_head))
    matrix_classes = fixed_head + species_classes

    class_index = {c: i for i, c in enumerate(matrix_classes)}
    n = len(matrix_classes)
    matrix = [[0] * n for _ in range(n)]
    for (gt, pred), count in matrix_counts.items():
        matrix[class_index[gt]][class_index[pred]] = count

    row_totals = [sum(row) for row in matrix]
    col_totals = [sum(matrix[r][c] for r in range(n)) for c in range(n)]
    matrix_correct = sum(matrix[i][i] for i in range(n))
    total_pairs = sum(row_totals)
    matrix_accuracy = (matrix_correct / total_pairs) if total_pairs > 0 else 0.0

    return PerformanceResponse(
        total_verified_images=len(images),
        aggregate=aggregate_rows,
        matrix_classes=matrix_classes,
        matrix=matrix,
        matrix_row_totals=row_totals,
        matrix_col_totals=col_totals,
        matrix_correct=matrix_correct,
        matrix_accuracy=matrix_accuracy,
        matrix_subjects=total_pairs,
        by_site=by_site,
    )
