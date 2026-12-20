"""
SQLAlchemy database models

Defines the database schema for all tables.
All services import models from this file to ensure consistency.
"""
from sqlalchemy import BigInteger, Column, Integer, String, Float, DateTime, Date, ForeignKey, Boolean, JSON, Text, UniqueConstraint, Index, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from geoalchemy2 import Geography
from datetime import datetime

from .database import Base


class Image(Base):
    """Camera trap image"""
    __tablename__ = "images"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(String(36), unique=True, nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    camera_id = Column(Integer, ForeignKey("cameras.id"), nullable=False, index=True)
    # Camera wall-clock reading at capture, stored naive. Interpret under ServerSettings.timezone.
    captured_at = Column(DateTime(timezone=False), nullable=False, index=True)
    storage_path = Column(String(512), nullable=False)
    thumbnail_path = Column(String(512), nullable=True)  # Path to thumbnail in MinIO
    status = Column(String(50), nullable=False, default="pending", index=True)
    image_metadata = Column(JSON)  # Renamed from 'metadata' to avoid SQLAlchemy reserved name

    # The camera's own GPS reading for this photo, written once and never
    # changed. Empty when the photo carried no GPS or an invalid one (see
    # is_valid_gps). For a bulk upload to a chosen site it is still the
    # photo's own GPS, never the site's pin. See "GPS readings" in DEVELOPERS.md.
    gps_lat = Column(Float, nullable=True)
    gps_lon = Column(Float, nullable=True)

    # When the photo was replaced by the privacy placeholder (aware UTC), see
    # shared/privacy.py. Null means the real photo is in storage. The row,
    # its detections and its timestamps stay, so counts, alerts and camera
    # liveness keep working; only the pixels are gone.
    privacy_removed_at = Column(DateTime(timezone=True), nullable=True)

    # Server wall-clock at ingestion (aware UTC). captured_at is the camera clock,
    # which can be wrong at setup, so it is not a reliable arrival order. This is
    # the chronological key for the Live feed and is directly comparable to
    # Rejection.rejected_at. Filled automatically by server_default.
    ingested_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    # Origin: 'live' for FTPS-ingested images, 'bulk' for SD-card uploads
    # via the bulk-upload feature. Drives notification suppression so a
    # bulk batch never fires species_detection alerts retroactively.
    origin = Column(String(20), nullable=False, default='live', server_default='live', index=True)

    # SHA-256 hex digest of raw image bytes. Used by bulk upload to skip
    # re-imports of the same SD card. Nullable for FTPS-ingested rows
    # which have no need for hashing.
    content_hash = Column(String(64), nullable=True, index=True)

    # Bulk upload provenance. Links each bulk-origin image back to the
    # job that created it so the API can derive accurate end-to-end
    # progress: a job is done when every image it created has finished
    # detection + classification, not when the ZIP unpack completes.
    bulk_upload_job_id = Column(
        Integer,
        ForeignKey("bulk_upload_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Deployment provenance. Links each image to the deployment (a camera at a
    # site for a time range) that was active when it was captured. Nullable:
    # live ingestion sets it at write-time once Phase 2 lands, legacy rows and
    # missing-GPS edge cases stay null. ON DELETE SET NULL.
    deployment_id = Column(
        Integer,
        ForeignKey("deployments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Visibility
    is_hidden = Column(Boolean, nullable=False, default=False, server_default='false', index=True)

    # Human verification fields
    is_verified = Column(Boolean, nullable=False, default=False, index=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verified_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verification_notes = Column(Text, nullable=True)

    # Like / favorite (shared across the project)
    is_liked = Column(Boolean, nullable=False, default=False, server_default='false', index=True)
    liked_at = Column(DateTime(timezone=True), nullable=True)
    liked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Needs review (asks a colleague for a second pair of eyes)
    needs_review = Column(Boolean, nullable=False, default=False, server_default='false', index=True)
    needs_review_at = Column(DateTime(timezone=True), nullable=True)
    needs_review_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # User-assigned flags for events of interest, e.g. ["infraction",
    # "predation event"]. Normalized lowercase, same pattern as Site.tags
    # and Camera.tags.
    tags = Column(JSON, nullable=True)

    # Relationships
    camera = relationship("Camera", back_populates="images")
    detections = relationship("Detection", back_populates="image", cascade="all, delete-orphan")
    human_observations = relationship("HumanObservation", back_populates="image", cascade="all, delete-orphan")
    verified_by = relationship("User", foreign_keys=[verified_by_user_id])
    liked_by = relationship("User", foreign_keys=[liked_by_user_id])
    needs_review_by = relationship("User", foreign_keys=[needs_review_by_user_id])


class Camera(Base):
    """Camera trap device"""
    __tablename__ = "cameras"

    id = Column(Integer, primary_key=True, index=True)
    # A camera has no friendly name; it is identified by device_id. Display
    # labels derive from device_id (see camera_to_response).
    installed_at = Column(DateTime(timezone=True), nullable=True)
    config = Column(JSON)

    # Identifiers. device_id is what the camera itself sends (EXIF serial,
    # IMEI in the filename, path segment), so ingestion can match a file to
    # a camera. Unique among cameras that are not retired only, see
    # ix_cameras_device_id below: a retired camera keeps its id for its
    # history while the same device can be registered again elsewhere.
    device_id = Column(String(50), nullable=True)
    manufacturer = Column(String(100), nullable=True, index=True)
    model = Column(String(100), nullable=True, index=True)
    hardware_revision = Column(String(50), nullable=True)

    # Flexible key-value fields (replaces fixed serial_number, box, order, etc.)
    custom_fields = Column(JSON, nullable=True)

    # Project assignment
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    status = Column(String(50), nullable=False, server_default='inventory', index=True)

    # Retired: taken out of its project with its data kept. The row stays so
    # the photos, placements, health and service history keep their camera;
    # everything that treats a camera as live (ingestion lookups, alert
    # scans, the liveness status) skips it. Null means in service. Set by
    # the delete endpoints with keep_data, never by ingestion.
    retired_at = Column(DateTime(timezone=True), nullable=True)

    # Placeholder: made by a bulk upload to a chosen site that named no camera
    # (device_id bulk-cam-<site id>). It carries the photos and deployments of
    # such uploads and is no camera to the user: lists and counts leave it
    # out, and it has no name on screen (shared/camera_names.py).
    is_placeholder = Column(Boolean, nullable=False, server_default='false')

    # Health metrics (from daily reports)
    battery_percent = Column(Integer, nullable=True)
    sd_used_mb = Column(Integer, nullable=True)
    sd_total_mb = Column(Integer, nullable=True)
    temperature_c = Column(Integer, nullable=True)
    signal_quality = Column(Integer, nullable=True)

    # SIM card expiry. Plain Date so the monthly cron can filter naturally and
    # the camera form / CSV upload speak YYYY-MM-DD without timezone math.
    sim_expiry_date = Column(Date, nullable=True)

    # Metadata
    tags = Column(JSON, nullable=True)
    notes = Column(Text, nullable=True)
    reference_image_path = Column(String(512), nullable=True)
    reference_thumbnail_path = Column(String(512), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    # Relationships
    images = relationship("Image", back_populates="camera")

    __table_args__ = (
        # Partial unique index: one live camera per device id. Retired rows
        # fall outside it, so re-registering a retired device is an insert.
        Index(
            'ix_cameras_device_id', 'device_id', unique=True,
            postgresql_where=text('retired_at IS NULL'),
        ),
    )


class CameraMaintenanceEvent(Base):
    """
    One maintenance visit to a camera.

    Logged by project admins on the camera's Maintenance tab or via the
    bulk action. event_date is a plain Date, field visits are day-granular
    and need no timezone math (same reasoning as Camera.sim_expiry_date).
    action_types holds a non-empty list from a fixed vocabulary, validated
    by the API (see routers/service.py). The derived
    max(event_date) per camera is shown as "last maintenance" in the
    camera list, detail sheet, and export.
    """
    __tablename__ = "camera_maintenance_events"

    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    event_date = Column(Date, nullable=False, index=True)
    # e.g. ["battery_change", "sd_card_swap"]
    action_types = Column(JSON, nullable=False)
    # Who did the field work. SET NULL so history survives a user delete.
    performed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Who logged the event, distinct from who performed it.
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CameraServiceTask(Base):
    """
    One planned service visit to a camera, open work only.

    A row exists while the work is still to do. Completing it logs a
    CameraMaintenanceEvent and deletes the row in one transaction, so the
    service log stays the one history; cancelling deletes the row. There
    is no status column: open is "the row exists", overdue is derived from
    due_date against today in the server timezone. Same action vocabulary
    as the service log (see routers/service.py).
    """
    __tablename__ = "camera_service_tasks"

    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    # e.g. ["vegetation_clearing"]
    action_types = Column(JSON, nullable=False)
    note = Column(Text, nullable=True)
    # Optional deadline, a plain Date like event_date.
    due_date = Column(Date, nullable=True, index=True)
    # Optional, a member of the camera's project. SET NULL keeps the task
    # when the user is deleted.
    assigned_to_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SiteGroup(Base):
    """Group of sites treated as one place for the independence interval.

    Cameras at one site already pool automatically (the independence pool key
    is the site). A site group is only for merging distinct sites, e.g. both
    ends of a wildlife crossing. Shown in the UI as "Merged sites".
    """
    __tablename__ = "site_groups"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    sites = relationship("Site", back_populates="site_group")

    __table_args__ = (
        UniqueConstraint('project_id', 'name', name='uq_site_group_project_name'),
    )


class Site(Base):
    """
    Physical place where one or more cameras are deployed.

    Groups deployments that share the same location, so spatial queries and
    the map aggregate by place instead of string-matching camera names.
    Matches the Camtrap-DP / AddaxAI WebUI Site concept.
    """
    __tablename__ = "sites"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(String(36), unique=True, nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)  # user-editable, defaults to coords or "Site #N"
    location = Column(Geography(geometry_type='POINT', srid=4326), nullable=False)
    habitat_type = Column(String(100), nullable=True)  # Camtrap-DP "habitat" field
    notes = Column(Text, nullable=True)
    tags = Column(JSON, nullable=True)
    # Optional "Merged sites" group. Sites in one group share an independence
    # pool, for merging distinct places like both ends of a wildlife crossing.
    site_group_id = Column(Integer, ForeignKey("site_groups.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    # Relationships
    deployments = relationship("Deployment", back_populates="site")
    site_group = relationship("SiteGroup", back_populates="sites")

    __table_args__ = (
        UniqueConstraint('project_id', 'name', name='uq_site_project_name'),
    )


class Deployment(Base):
    """
    Deployment: one camera at one place for a time range.

    The result of the GPS readings of the camera's photos plus the statements
    people made (DeploymentStatement). Only rebuild_camera in
    shared/deployment_rebuild.py makes and removes these rows and sets their
    period, pin and photos; everything else writes a photo or a statement
    and rebuilds. Two columns are written elsewhere: site_id by a site merge
    (every row of the merged site goes to the target), and checked_at by
    the answer to a suspicious deployment.

    Used for:
    - Effort-corrected detection rate calculations (trap nights)
    - CamtrapDP export
    - Camera relocation history

    `site_id` links the deployment to a shared physical Site (nullable, legacy
    rows and missing-GPS edge cases stay null). `deployment_number` is the
    per-camera sequence (1, 2, 3...); it is not a foreign key. Deployments
    carry no free-text metadata; the site name is the human-readable "where".
    """
    __tablename__ = "deployments"

    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    deployment_number = Column(Integer, nullable=False)  # Sequence number per camera (1, 2, 3...)
    site_id = Column(Integer, ForeignKey("sites.id", ondelete="SET NULL"), nullable=True, index=True)
    # 'manual' = a statement made this deployment (a person's correction, an
    # upload to a site, the carried-over history), 'auto' = the GPS did. Set
    # by the rebuild. Rules that read it: a site's pin only follows 'auto'
    # deployments (shared/geo.py), the rebuild keeps the site of an 'auto'
    # row, only an 'auto' deployment can be a short trip
    # (shared/deployment_queries.py), and an edit replaces statements only
    # on a 'manual' one (utils/deployment_edits.py).
    site_source = Column(String(16), nullable=False, server_default='auto')
    # The period is [start_at, end_at), camera clock, naive, like
    # images.captured_at. end_at NULL = the camera still stands there. The two
    # dates follow from the times (BuiltDeployment.start_date and end_date in
    # shared/deployment_build.py) and are what effort and exports read.
    start_at = Column(DateTime(timezone=False), nullable=False)
    end_at = Column(DateTime(timezone=False), nullable=True)
    # Capture time of the newest photo on the deployment, NULL without photos.
    # Ends the effort of an open deployment, see shared/effort.py.
    last_photo_at = Column(DateTime(timezone=False), nullable=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)  # NULL = currently active deployment
    # A person typed this deployment's last day (Edit or Add deployment), so
    # effort counts to end_date and not to the last photo, see
    # shared/effort.py. Set by the rebuild from the statement that ends the
    # deployment (keeps_end). False when the GPS, an upload or the
    # carried-over history made the end.
    last_day_set = Column(Boolean, nullable=False, server_default='false')
    location = Column(Geography(geometry_type='POINT', srid=4326), nullable=False)
    # How many GPS readings `location` averages. The pin is the running mean of
    # the deployment's within-threshold photo readings (see shared.geo.
    # next_mean_pin), so it converges on the true spot instead of staying
    # anchored on the first fix. 0 for a stated deployment without readings.
    gps_reading_count = Column(Integer, nullable=False, server_default='1')
    # When and by whom a person said a suspicious deployment is right. NULL =
    # nobody answered. Saying it is right fixes nothing: the GPS can still
    # change the deployment later. Only a statement does that.
    checked_at = Column(DateTime(timezone=True), nullable=True)
    checked_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    # Relationships
    site = relationship("Site", back_populates="deployments")


class DeploymentStatement(Base):
    """
    A decision about where a camera stood: this camera, this site, this period.

    Deployments are rebuilt per camera from the GPS readings of its photos
    plus these rows (shared/deployment_rebuild.py). A statement overrules the
    GPS for its period. What a statement says is never edited: a newer statement
    wins over an older one where they overlap, and taking a decision back
    sets removed_at (Undo of an edit clears it again on what the edit
    replaced), so the table is also the history of every correction. A site
    merge moves the site_id of the merged site's statements to the target.

    A statement fixes the past, not the future. With until_at it is exactly
    that period. Without, the camera is still there: everything up to
    fixed_until_at (the camera's newest photo when the statement was made) is
    fixed, and after that the GPS rule carries on from there.
    """
    __tablename__ = "deployment_statements"

    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    # RESTRICT: a site that statements point at cannot be deleted. Merge it
    # into another site, or move its deployments, first.
    site_id = Column(Integer, ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False, index=True)
    # Camera clock, naive, like images.captured_at.
    from_at = Column(DateTime(timezone=False), nullable=False)
    until_at = Column(DateTime(timezone=False), nullable=True)
    fixed_until_at = Column(DateTime(timezone=False), nullable=True)
    # Set on a statement an edit of its deployment replaced (removed_at is set
    # then too): the statement that replaced it. Undo of that one brings this
    # one back, so an edit is undone to what was there before.
    replaced_by_statement_id = Column(Integer, ForeignKey("deployment_statements.id", ondelete="SET NULL"), nullable=True)
    # A day a person typed: the first day (keeps_start) or the last day
    # (keeps_end) changed in Edit deployment, or the last day given in Add
    # deployment. The deployment never joins a neighbour at the same site
    # across such an end. Shortening a deployment then splits it in two, also
    # when the GPS finds the same site for the rest, and each part can be
    # edited. An end left as it was still joins, so changing only the site of
    # a false trip folds it back into one. keeps_end is also what makes
    # effort count to the last day (deployments.last_day_set). False for
    # "It stayed", uploads and the carried-over history.
    keeps_start = Column(Boolean, nullable=False, server_default="false")
    keeps_end = Column(Boolean, nullable=False, server_default="false")
    # What a person changed with it in Edit or Add deployment, for the line
    # on the deployment card: "site", "first_day" and "last_day", comma
    # separated ("site,last_day"). NULL for every other statement (uploads,
    # "It stayed", the carried-over history, corrections before this).
    changes = Column(String(32), nullable=True)
    # 'person' = a correction in the app, 'upload' = an upload to a chosen
    # site, 'carried_over' = written once by scripts/carry_over_deployments.py
    # to keep the history from before statements existed as it was.
    source = Column(String(16), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    removed_at = Column(DateTime(timezone=True), nullable=True)
    removed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CameraHealthReport(Base):
    """
    Historical camera health reports from daily status messages.

    Each daily report is stored as a separate row, enabling time-series
    analysis of battery, signal, temperature, SD utilization, and image counts.

    Used for:
    - Debugging camera issues over time
    - Visualizing health trends in charts
    - Identifying patterns (e.g., battery drain, signal loss)
    """
    __tablename__ = "camera_health_reports"

    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    # Camera wall-clock at which the daily report was generated, stored naive. Interpret under ServerSettings.timezone.
    reported_at = Column(DateTime(timezone=False), nullable=False, index=True)

    # Health metrics
    battery_percent = Column(Integer, nullable=True)  # 0-100
    signal_quality = Column(Integer, nullable=True)   # CSQ value (0-31)
    temperature_c = Column(Integer, nullable=True)    # Celsius
    sd_utilization_percent = Column(Float, nullable=True)  # 0-100

    # Image counts from SD card
    total_images = Column(Integer, nullable=True)     # Images on SD card
    sent_images = Column(Integer, nullable=True)      # Images already transmitted

    # The GPS reading in this report, empty when it had none or an invalid one.
    # See "GPS readings" in DEVELOPERS.md.
    gps_lat = Column(Float, nullable=True)
    gps_lon = Column(Float, nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # One-report-per-camera-per-day uniqueness is enforced at the DB level via a functional
    # unique index on (camera_id, reported_at::date) declared in the migration.


class Detection(Base):
    """Object detection result"""
    __tablename__ = "detections"

    id = Column(Integer, primary_key=True, index=True)
    image_id = Column(Integer, ForeignKey("images.id"), nullable=False, index=True)
    category = Column(String(50), nullable=True, index=True)  # animal, person, vehicle
    bbox = Column(JSON, nullable=False)  # {x, y, width, height}
    confidence = Column(Float, nullable=False)

    # Relationships
    image = relationship("Image", back_populates="detections")
    classifications = relationship("Classification", back_populates="detection", cascade="all, delete-orphan")


class Classification(Base):
    """Species classification result"""
    __tablename__ = "classifications"

    id = Column(Integer, primary_key=True, index=True)
    detection_id = Column(Integer, ForeignKey("detections.id"), nullable=False, index=True)
    species = Column(String(255), nullable=False, index=True)  # Top-1 species
    confidence = Column(Float, nullable=False)  # Top-1 confidence
    raw_prediction = Column(String(512), nullable=True)  # Full SpeciesNet label (semicolon-delimited)
    raw_confidence = Column(Float, nullable=True)  # Raw model confidence before any mapping

    # Relationships
    detection = relationship("Detection", back_populates="classifications")


class HumanObservation(Base):
    """Human-entered species observation for an image (image-level, not detection-level)"""
    __tablename__ = "human_observations"

    id = Column(Integer, primary_key=True, index=True)
    image_id = Column(Integer, ForeignKey("images.id", ondelete="CASCADE"), nullable=False, index=True)
    species = Column(String(255), nullable=False, index=True)
    count = Column(Integer, nullable=False, default=1)
    sex = Column(String(50), nullable=False, server_default='unknown')
    life_stage = Column(String(50), nullable=False, server_default='unknown')
    behavior = Column(String(50), nullable=False, server_default='unknown')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Relationships
    image = relationship("Image", back_populates="human_observations")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])


class Project(Base):
    """Project/study area with species configuration"""
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    location = Column(Geography(geometry_type='POLYGON', srid=4326), nullable=True)
    included_species = Column(JSON, nullable=True)  # List of species names that ARE present in project area (null = all species)
    # The classification model, a key of shared.classification_models.
    # Picked at creation and never changed, so it also says which model
    # made every label in the project.
    classification_model = Column(String(50), nullable=False)
    image_path = Column(String(512), nullable=True)  # MinIO path to original project image
    thumbnail_path = Column(String(512), nullable=True)  # MinIO path to thumbnail (256x256)
    detection_threshold = Column(Float, nullable=False, server_default='0.5')  # Minimum confidence for detections to be visible (0.0-1.0)
    classification_thresholds = Column(JSON, nullable=True)  # Optional {"default": float, "overrides": {species: float}}; null = no filtering
    blur_people = Column(Boolean, nullable=False, server_default='true')  # Blur detected people in all images for privacy
    blur_vehicles = Column(Boolean, nullable=False, server_default='true')  # Blur detected vehicles in all images for privacy
    # Replace the photo of a detected person / vehicle with a placeholder on
    # arrival (shared/privacy.py). Delete implies blur: the API sets the
    # matching blur flag when a delete flag is turned on, so photos stored
    # before the switch are at least blurred.
    delete_people = Column(Boolean, nullable=False, server_default='false')
    delete_vehicles = Column(Boolean, nullable=False, server_default='false')
    independence_interval_minutes = Column(Integer, nullable=False, server_default='30')  # Group same-species detections within N minutes as one event (0 = disabled)
    # Everyone who can open this project must have two-factor login, server
    # admins included. Checked at login (services/api/auth/two_factor.py).
    require_two_factor = Column(Boolean, nullable=False, server_default='false')
    # The language the species names show in: 'original' for the model's own
    # class names, or a language its taxonomy file has (shared/label_names.py).
    # Only changes what is shown, the stored labels stay the class names.
    label_language = Column(String(35), nullable=False, server_default='original')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    def blur_categories(self) -> list:
        """Detector categories to blur for this project's images.

        The single source of truth for the privacy blur. Every consumer
        (serve path, export, notification workers) filters detections
        against this list instead of hardcoding the category pair.
        """
        categories = []
        if self.blur_people:
            categories.append("person")
        if self.blur_vehicles:
            categories.append("vehicle")
        return categories

    def delete_categories(self) -> list:
        """Detector categories whose photos this project removes on arrival.

        Same shape and same role as blur_categories(): the one place that
        turns the two flags into the category list the classifier and the
        curation delete check against.
        """
        categories = []
        if self.delete_people:
            categories.append("person")
        if self.delete_vehicles:
            categories.append("vehicle")
        return categories


class ProjectMembership(Base):
    """
    User membership in projects with role assignment.

    Maps users to projects with specific roles (project-admin or project-viewer).
    Server admins (is_server_admin=True) have implicit access to all projects
    and do not need entries in this table.

    A user can have different roles in different projects:
    - Alice: project-admin in Project A, project-viewer in Project B
    - Bob: project-admin in Project A, no access to Project B
    """
    __tablename__ = "project_memberships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(50), nullable=False, index=True)  # 'project-admin' or 'project-viewer'
    # Site scope for project-viewer memberships. null means all sites, else
    # a non-empty list of site ids the viewer is restricted to. An empty
    # list is rejected by the API so one meaning has one form, the same
    # convention as DetectionAlertRule.site_ids. Always null for admins.
    # One internal writer can leave [] behind: deleting a site removes its id
    # from stored lists, and an emptied list means the viewer sees nothing
    # (fail closed) until an admin re-scopes them.
    site_ids = Column(JSON, nullable=True)
    added_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Unique constraint: user can only have one role per project
    __table_args__ = (
        UniqueConstraint('user_id', 'project_id', name='uq_user_project'),
    )


class User(Base):
    """User account (FastAPI-Users compatible)"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_superuser = Column(Boolean, default=False, nullable=False)  # Server admin flag (FastAPI-Users compatible)
    is_verified = Column(Boolean, default=False, nullable=False)

    # Stamp of the most recent password change. The JWT strategy rejects any
    # token whose iat (issued-at) is strictly before this. NULL means the user
    # has never changed their password, so every token is accepted.
    password_changed_at = Column(DateTime(timezone=True), nullable=True)

    # Two-factor login (services/api/auth/two_factor.py). It is on when
    # two_factor_enabled_at is set. A secret with no stamp is a setup that
    # the user has not confirmed with a code yet.
    totp_secret = Column(Text, nullable=True)  # Encrypted, never plain
    two_factor_enabled_at = Column(DateTime(timezone=True), nullable=True)
    # Time step of the last accepted code, so a code works only once
    totp_last_step = Column(BigInteger, nullable=True)
    # sha256 of each recovery code that is not used yet. none_as_null, so
    # "no codes" is a real NULL and not the JSON value null: one form for one
    # meaning, the same as scripts/restore.sh writes.
    recovery_code_hashes = Column(JSON(none_as_null=True), nullable=True)

    # The language of the web app, the emails and the Telegram messages for
    # this user, a BCP 47 tag from shared.i18n.LANGUAGES.
    language = Column(String(35), nullable=False, server_default='en')
    # Whether the user picked it. Who did not follows ServerSettings.language,
    # which is copied to `language` when an admin changes it.
    language_chosen = Column(Boolean, nullable=False, server_default='false')

    # Note: role and project_id removed - now handled via ProjectMembership table

    @property
    def two_factor_enabled(self) -> bool:
        return self.two_factor_enabled_at is not None

    def clear_two_factor(self) -> None:
        """Switch two-factor login off and forget everything that belongs to it.

        The one place that knows which columns that is. Used when the user
        switches it off, when an admin resets it, and by
        scripts/reset_two_factor.py.
        """
        self.totp_secret = None
        self.two_factor_enabled_at = None
        self.totp_last_step = None
        self.recovery_code_hashes = None


class CameraAlertRule(Base):
    """
    A user-defined camera condition alert.

    Private per user, the creator is the only recipient and other members
    never see the rule. Evaluated by the daily cron at 07:00 UTC. Fires
    once per incident, notified_camera_ids holds the cameras already
    alerted for the current incident and is cleared per camera when the
    condition recovers, so the rule re-arms.
    """
    __tablename__ = "camera_alert_rules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # ON DELETE CASCADE, a private rule dies with its owner
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rule_type = Column(String(20), nullable=False)  # battery_low | sd_full | camera_silent
    threshold = Column(Integer, nullable=False)  # percent (battery/sd) or days (silent)
    # null means all cameras of the project, else a non-empty list of camera
    # ids. An empty list is rejected by the API so one meaning has one form.
    camera_ids = Column(JSON, nullable=True)
    channels = Column(JSON, nullable=False)  # non-empty subset of ["email", "telegram"]
    is_active = Column(Boolean, nullable=False, server_default='true')
    # Once-per-incident state. Always reassigned as a new list, never
    # mutated in place, so SQLAlchemy change tracking fires.
    notified_camera_ids = Column(JSON, nullable=False, server_default='[]')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class DetectionAlertRule(Base):
    """
    A user-defined real-time detection alert.

    Private per user, the creator is the only recipient. Evaluated on the
    live event path for every species_detection event. A rule names its
    labels (species plus person/vehicle) and optionally narrows by site,
    time of day, group size, a cooldown, and a rarity lookback.

    cooldown_state maps "species|site_id" (site_id is the literal string
    "none" for images without a resolved site) to the ISO UTC timestamp of
    the last delivered alert. Always reassigned as a new dict, never
    mutated in place, so SQLAlchemy change tracking fires. Entries older
    than the cooldown are pruned on every write, so the map stays small.
    """
    __tablename__ = "detection_alert_rules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # ON DELETE CASCADE, a private rule dies with its owner
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # null means all labels (every species plus person and vehicle), else a
    # non-empty list of label strings. An empty list is rejected by the API so
    # "all" has one form, null, exactly like site_ids below.
    species = Column(JSON, nullable=True)
    # null means all sites of the project, else a non-empty list of site
    # ids. An empty list is rejected by the API so one meaning has one form.
    # Deleting a site removes its id from stored lists; a list that empties
    # stays [] and the rule is paused, so it shows as inactive instead of
    # silently never firing.
    site_ids = Column(JSON, nullable=True)
    channels = Column(JSON, nullable=False)  # non-empty subset of ["email", "telegram"]
    # Optional conditions, null means the condition is off. The hour window
    # is half-open [from, to) on the camera capture hour and wraps past
    # midnight when from is later than to, same as the images page filter.
    hour_from = Column(Integer, nullable=True)  # 0-23, set together with hour_to
    hour_to = Column(Integer, nullable=True)
    min_group_size = Column(Integer, nullable=True)  # per-species count in the image
    cooldown_minutes = Column(Integer, nullable=True)  # per species and site
    rarity_days = Column(Integer, nullable=True)  # project-wide lookback
    is_active = Column(Boolean, nullable=False, server_default='true')
    cooldown_state = Column(JSON, nullable=False, server_default='{}')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class ScheduledReportRule(Base):
    """
    A user-defined scheduled species report.

    Private per user, the creator is the only email recipient and other
    members never see the rule. One rule produces one email per period:
    weekly rules send Monday covering the previous Mon-Sun week, monthly
    rules send on the 1st covering the previous calendar month, quarterly
    rules send on 1 Jan/Apr/Jul/Oct covering the previous quarter. Dates
    follow the server timezone. Evaluated by the daily cron at 07:30 UTC.

    No delivery state is kept: the in-memory scheduler cannot re-fire a
    crashed run, so a missed period is possible but a duplicate email is
    not; NotificationLog records what was sent. If manual re-runs ever
    become a tool, a last_sent_period_end column is the upgrade path.
    """
    __tablename__ = "scheduled_report_rules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # ON DELETE CASCADE, a private rule dies with its owner
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Non-empty list of label strings. A rule always names its labels,
    # there is no "all species" form.
    species = Column(JSON, nullable=False)
    frequency = Column(String(10), nullable=False)  # weekly | monthly | quarterly
    is_active = Column(Boolean, nullable=False, server_default='true')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class TheftWatchRule(Base):
    """
    A user-defined theft watch (beta).

    Private per user, the creator is the only recipient. One rule carries
    two triggers. The person trigger fires on the live event path when a
    person bounding box is an outlier against the camera's own person-box
    history, or on any person where people are rare. The silence trigger
    is evaluated hourly and fires when a camera has been quiet longer
    than its own historical contact rhythm. Both triggers skip cameras
    whose current deployment is younger than the warm-up period.

    sensitivity picks a preset (low, medium, high) that sets the margins
    of both triggers, see services/notifications/theft_watch.py.

    person_cooldown_state maps camera_id (as string, JSON keys) to the
    ISO UTC timestamp of the last delivered person alert, so one group of
    walkers does not fire a burst of alerts. Always reassigned as a new
    dict, never mutated, same convention as DetectionAlertRule.

    notified_camera_ids is the once-per-incident state of the silence
    trigger, same convention as CameraAlertRule: a camera in the list has
    an active alert; it leaves the list on recovery, which re-arms it.
    """
    __tablename__ = "theft_watch_rules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # ON DELETE CASCADE, a private rule dies with its owner
    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sensitivity = Column(String(10), nullable=False)  # low | medium | high
    # null means all sites of the project, else a non-empty list of site
    # ids. An empty list is rejected by the API so one meaning has one form.
    # Deleting a site removes its id from stored lists; a list that empties
    # stays [] and the rule is paused, same as DetectionAlertRule.
    site_ids = Column(JSON, nullable=True)
    channels = Column(JSON, nullable=False)  # non-empty subset of ["email", "telegram"]
    is_active = Column(Boolean, nullable=False, server_default='true')
    person_cooldown_state = Column(JSON, nullable=False, server_default='{}')
    notified_camera_ids = Column(JSON, nullable=False, server_default='[]')
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class ProjectNotificationPreference(Base):
    """Per-user per-project notification preferences"""
    __tablename__ = "project_notification_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    enabled = Column(Boolean, nullable=False, server_default="false")
    telegram_chat_id = Column(String(50), nullable=True)  # Telegram chat ID
    notify_species = Column(JSON, nullable=True)  # DEPRECATED: Use notification_channels instead
    notify_low_battery = Column(Boolean, nullable=False, server_default="true")  # DEPRECATED: Use notification_channels instead
    battery_threshold = Column(Integer, nullable=False, server_default="30")  # DEPRECATED: Use notification_channels instead
    notify_system_health = Column(Boolean, nullable=False, server_default="false")  # DEPRECATED: Use notification_channels instead
    notification_channels = Column(JSON, nullable=True)  # Per-notification-type channel configuration
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    # Unique constraint: one preference per user per project
    __table_args__ = (
        UniqueConstraint('user_id', 'project_id', name='uq_user_project_notification'),
    )


class NotificationLog(Base):
    """Audit trail for all sent notifications"""
    __tablename__ = "notification_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    notification_type = Column(String(50), nullable=False, index=True)  # species_detection, low_battery, system_health
    channel = Column(String(50), nullable=False, index=True)  # signal, email, sms, earthranger
    status = Column(String(50), nullable=False, index=True)  # pending, sent, failed
    trigger_data = Column(JSON, nullable=False)  # Event that triggered notification
    message_content = Column(Text, nullable=False)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class ProjectReminder(Base):
    """
    One-shot scheduled reminder tied to a project.

    Project admins create rows; the daily cron at 06:45 UTC fires every row
    where send_on <= today AND sent_at IS NULL AND cancelled_at IS NULL,
    emails the creator, and stamps sent_at. Cancelled rows stay in the
    table so admins can audit what was set up and never deleted in the
    normal flow.
    """
    __tablename__ = "project_reminders"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    send_on = Column(Date, nullable=False, index=True)
    message = Column(Text, nullable=False)
    created_by_user_id = Column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    sent_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by_user_id = Column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class BulkUploadJob(Base):
    """
    A single bulk-image-upload request.

    Project admin uploads a ZIP scoped to one camera. The bulk-upload
    worker drains these jobs one at a time, extracting each ZIP entry
    into the same MinIO + DB + queue pipeline that live FTPS uses, but
    publishes to the bulk variants of the queues so live cameras keep
    priority on the detection / classification workers.
    """
    __tablename__ = "bulk_upload_jobs"
    __table_args__ = (
        UniqueConstraint('project_id', 'number', name='uq_bulk_upload_jobs_project_number'),
    )

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(String(36), unique=True, nullable=False, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The number people call it by ("Upload 12"): 1, 2, 3 within the
    # project, given at creation (next_upload_number) and never changed.
    number = Column(Integer, nullable=False)
    created_by_user_id = Column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    # Nullable: the bulk-upload flow stages the ZIP first, lets the
    # user (or the EXIF auto-detect) pick the camera during review,
    # then sets camera_id at confirm time before processing begins.
    camera_id = Column(
        Integer, ForeignKey("cameras.id"), nullable=True, index=True
    )
    original_filename = Column(String(255), nullable=False)
    staged_object_key = Column(String(512), nullable=False)
    # uploading | processing | done | failed | cancelled. Every job is
    # created with status 'uploading'; the 'queued' server default is a
    # leftover from the removed ZIP flow and never used.
    status = Column(
        String(30), nullable=False, server_default='queued', index=True
    )
    total_files = Column(Integer, nullable=False, server_default='0')
    processed_files = Column(Integer, nullable=False, server_default='0')
    skipped_files = Column(Integer, nullable=False, server_default='0')
    error_message = Column(Text, nullable=True)
    # Inspection summary written before the user confirms. Holds entry
    # counts by status, date range, and the auto-suggested camera if
    # EXIF SerialNumber matches a registered camera. JSON, see
    # services/bulk-upload/worker.py for the shape.
    manifest = Column(JSON, nullable=True)
    # Camera clock correction set by the uploader in the review step. The
    # worker adds it to every EXIF capture time of the job; the raw EXIF
    # stays in Image.image_metadata. The manifest's date_range is already
    # corrected by the client, so the Mode B deployment dates match.
    time_offset_seconds = Column(Integer, nullable=False, server_default="0")
    started_at = Column(DateTime(timezone=True), nullable=True)
    # Set when the worker starts the process phase (after user confirm).
    # Used by the frontend to derive a per-image processing rate that
    # self-calibrates to the host instead of hardcoded assumptions.
    # `started_at` covers the inspect phase + the user-paced wait in
    # awaiting_confirmation, which would skew rate measurement wildly.
    process_started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class Rejection(Base):
    """
    A file that ingestion refused to turn into an Image.

    Rejected files never reach the images table; they are moved to
    <upload_root>/rejected/<reason>/ on disk. This row is the record of the
    rejection: the Live feed, the per-camera count and File management all
    read it, nothing scans the filesystem at read time.

    project_id is resolved from device_id at rejection time where possible. It
    is null when the file carries no usable device id (corrupt file, stripped
    EXIF, or a camera that is not registered yet); those rows never appear in a
    project feed and stay visible only on the server-admin file page.
    """
    __tablename__ = "rejections"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)  # original camera filename
    # Absolute path of the moved file under <upload_root>/rejected/<reason>/.
    # Matches what ingestion_monitoring reports; both api and ingestion
    # containers mount the same /uploads volume.
    disk_path = Column(String(512), nullable=False)
    # Where the file sat under the upload root before the move, relative and
    # POSIX (e.g. "INSTAR/lat52.02_lon12.98/20260409/images/A.jpeg"). Reprocess
    # puts the file back here so a path-based profile can identify it again.
    # Null on rows from before the column existed; those fall back to the
    # upload root.
    source_path = Column(String(512), nullable=True)
    reason = Column(String(50), nullable=False, index=True)
    details = Column(Text, nullable=True)
    device_id = Column(String(50), nullable=True, index=True)
    camera_id = Column(
        Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True, index=True
    )
    project_id = Column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Camera wall-clock at capture, stored naive (only set where known).
    captured_at = Column(DateTime(timezone=False), nullable=True)
    exif_metadata = Column(JSON, nullable=True)
    file_size_bytes = Column(Integer, nullable=True)
    # Server wall-clock at rejection (aware UTC), the feed sort key.
    rejected_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class TodoDismissal(Base):
    """A Needs attention line one person dismissed (services/api/utils/todo.py).

    The line stays in their list as a quiet row and is not counted on the
    icon, until an item appears that is not in `keys` (a camera, move, task
    or file id). The API keeps only the keys that are still in the line, so
    an item that left and comes back is new again. project_id is NULL for a
    server line. One row per person and line.
    """
    __tablename__ = "todo_dismissals"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    kind = Column(String(50), nullable=False)
    keys = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TelegramConfig(Base):
    """System-wide Telegram bot configuration (admin only, single row)"""
    __tablename__ = "telegram_config"

    id = Column(Integer, primary_key=True)
    bot_token = Column(String(100), nullable=True)  # From @BotFather
    bot_username = Column(String(100), nullable=True)  # e.g., "AddaxAI_bot"
    is_configured = Column(Boolean, nullable=False, server_default="false")
    last_health_check = Column(DateTime(timezone=True), nullable=True)
    health_status = Column(String(50), nullable=True)  # healthy, error, not_configured
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class ServerSettings(Base):
    """Server-wide settings (single row)"""
    __tablename__ = "server_settings"

    id = Column(Integer, primary_key=True)
    timezone = Column(String(50), nullable=True)  # NULL = not configured yet
    # The language of invitations and of every user who never chose one, a
    # BCP 47 tag from shared.i18n.LANGUAGES.
    language = Column(String(35), nullable=False, server_default='en')
    # Email server admins when the automated backup or cold-tier migration fails.
    # Both default TRUE. Gated at runtime by BACKUP_ENABLED / COLD_TIER_ENDPOINT
    # so a server that has the feature off never sends alerts about it.
    notify_backup_failures = Column(Boolean, nullable=False, server_default="true")
    notify_cold_tier_failures = Column(Boolean, nullable=False, server_default="true")
    # Email server admins when the daily security check fails. Server-wide on
    # purpose: the security state belongs to the machine, not to a project, and
    # only a server admin can act on it. Default TRUE.
    notify_security_failures = Column(Boolean, nullable=False, server_default="true")
    # When scripts/carry_over_deployments.py turned the deployments from
    # before statements existed into statements. It runs once per server;
    # NULL = not yet.
    deployments_carried_over_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class TaxonomyMapping(Base):
    """One row of a project's SpeciesNet taxonomy mapping (walk-up algorithm).

    The rows of a project are its label list: 'common' is the label users
    see, 'latin' the SpeciesNet taxon it covers. Several rows may share one
    label.
    """
    __tablename__ = "taxonomy_mapping"
    __table_args__ = (
        UniqueConstraint('project_id', 'latin', name='uq_taxonomy_mapping_project_latin'),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    latin = Column(String(255), nullable=False)
    common = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TelegramLinkingToken(Base):
    """Temporary tokens for automated Telegram account linking via deep links"""
    __tablename__ = "telegram_linking_tokens"

    id = Column(Integer, primary_key=True, index=True)
    token = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used = Column(Boolean, nullable=False, server_default="false")


class ProjectDocument(Base):
    """Project document/file uploaded by admin"""
    __tablename__ = "project_documents"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    storage_path = Column(String(512), nullable=False)
    file_size = Column(Integer, nullable=False)
    content_type = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    uploaded_by = relationship("User", foreign_keys=[uploaded_by_user_id])


class UserInvitation(Base):
    """
    Pending user invitations.

    Tracks emails that have been invited but haven't registered yet.
    When user registers, their pre-assigned project memberships are automatically applied.

    For project-level invitations (project-admin, project-viewer):
    - project_id and role are set

    For server-admin invitations:
    - project_id is NULL (server admins have access to all projects)
    - role is 'server-admin'

    Security: Uses secure tokens for invitation links. Token proves email ownership.
    """
    __tablename__ = "user_invitations"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    invited_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)  # NULL for server-admin
    role = Column(String(50), nullable=False, index=True)  # 'server-admin', 'project-admin', or 'project-viewer'
    # Site scope carried onto the membership at registration. Same
    # semantics as ProjectMembership.site_ids, only for project-viewer.
    site_ids = Column(JSON, nullable=True)
    token = Column(String(64), unique=True, nullable=True, index=True)  # Secure URL-safe token for invite link
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)  # Expiry date (default 7 days)
    used = Column(Boolean, nullable=False, server_default="false", index=True)  # Whether invitation has been accepted
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProjectIntegration(Base):
    """
    One outbound integration of a project (EarthRanger via Gundi, Sensing
    Clues via Central). One row per project and kind; the row existing
    means the integration is configured. A credential in config is plain
    (the same trade-off as TelegramConfig.bot_token) and is never returned
    by the API. The status columns feed the integration page: the delivery
    worker stamps them after every attempt.
    """
    __tablename__ = "project_integrations"
    __table_args__ = (
        UniqueConstraint("project_id", "kind", name="uq_project_integrations_project_kind"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(50), nullable=False)  # earthranger | sensingclues
    config = Column(JSON, nullable=False)  # earthranger: {"api_key": str}, sensingclues: {"group_id": int}
    is_enabled = Column(Boolean, nullable=False, server_default="true")
    health_status = Column(String(50), nullable=True)  # healthy | error
    last_health_check = Column(DateTime(timezone=True), nullable=True)
    last_sent_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    events_sent = Column(Integer, nullable=False, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class ApiKey(Base):
    """
    A key another platform reads the public API with (/api/v1, see
    services/api/auth/api_keys.py). It belongs to a project, or to the whole
    server when project_id is NULL, and never to a person: it keeps working
    when the admin who made it leaves. Only a SHA-256 of the key is kept, so
    a copy of the database lets nobody in. key_hint is its last four
    characters, to tell keys apart on the page. Revoking a key deletes its
    row.
    """
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(100), nullable=False)
    key_hash = Column(String(64), nullable=False, unique=True)
    key_hint = Column(String(4), nullable=False)
    scopes = Column(JSON, nullable=False)  # list of auth.api_keys.SCOPES
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)  # NULL: no expiry
    last_used_at = Column(DateTime(timezone=True), nullable=True)


class ActivityEvent(Base):
    """
    One line of the activity log: who did what, and when. Written by the API
    in the same transaction as the change (services/api/utils/activity.py).
    Lines are only added, never changed.

    No foreign keys, on purpose. The log is history: deleting a user or a
    project must not remove or change its lines, so each line keeps the names
    as they were at that moment.
    """
    __tablename__ = "activity_events"
    __table_args__ = (
        Index("ix_activity_events_project_id_id", "project_id", "id"),
    )

    id = Column(BigInteger, primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_user_id = Column(Integer, nullable=True)  # NULL: an API key did it
    actor_label = Column(String(320), nullable=False)  # the email then, or the name of the key
    project_id = Column(Integer, nullable=True)  # NULL: a server event
    project_name = Column(String(255), nullable=True)
    action = Column(String(60), nullable=False)  # one of utils.activity.ACTIONS
    target_label = Column(Text, nullable=True)  # the name of the thing then
    details = Column(JSON, nullable=True)  # changes, counts, the filter of a bulk action
