/**
 * TypeScript type definitions for API responses
 * Matches backend Pydantic schemas
 */

export interface Camera {
  id: number;
  name: string;  // display label (device id, else "Camera <id>"); cameras have no friendly name
  device_id?: string;
  custom_fields?: Record<string, string> | null;
  tags?: string[];
  notes?: string | null;
  // The camera's current site (from its most recent deployment), or null.
  current_site: { id: number; name: string; latitude: number; longitude: number } | null;
  // Health/operational data (visible to all)
  location: { lat: number; lon: number } | null;
  battery_percentage: number | null;
  temperature: number | null;
  signal_quality: number | null;
  sd_utilization_percentage: number | null;
  last_report_timestamp: string | null;
  last_image_timestamp: string | null;
  // retired: taken out of the project with its data kept, see the delete dialog.
  status: 'active' | 'inactive' | 'never_reported' | 'retired';
  total_images?: number;
  sent_images?: number;
  reference_image_url: string | null;
  reference_thumbnail_url: string | null;
  sim_expiry_date: string | null;  // YYYY-MM-DD or null
  last_maintenance_date: string | null;  // YYYY-MM-DD or null, derived from the maintenance log
  // Recent rejected files attributed to this camera (the backend picks the
  // window). Null for site-restricted viewers, who see no rejections
  // anywhere; the column, filter and tab hide then.
  rejected_count_recent: number | null;
  // True while the latest rejected file is newer than the latest live image,
  // so a camera that recovered after a battery change stops warning. Drives
  // the To do line and the filter. Null exactly when the count is null.
  rejecting: boolean | null;
  // Photos no deployment covers yet, with their first and last day (camera
  // clock, YYYY-MM-DD) for the Set deployment form. Null for site-restricted
  // viewers, who cannot see these photos.
  unplaced_photo_count: number | null;
  unplaced_first_day: string | null;
  unplaced_last_day: string | null;
  // The health warnings, by the server's one set of rules
  // (shared/camera_status.py), so this page and To do flag the same cameras.
  // False for a retired camera or one that never reported.
  low_battery: boolean;
  sd_nearly_full: boolean;
  sim_expiring: boolean;
}

// Service actions. The vocabulary mirrors VALID_ACTION_TYPES in
// services/api/routers/service.py; a backend test pins it.
export type MaintenanceActionType =
  | 'battery_change'
  | 'sd_card_swap'
  | 'cleaning'
  | 'vegetation_clearing'
  | 'inspection'
  | 'angle_adjustment'
  | 'repair'
  | 'other';

// Camera health history types
export interface HealthReportPoint {
  date: string;  // YYYY-MM-DD
  battery_percent: number | null;
  signal_quality: number | null;
  temperature_c: number | null;
  sd_utilization_percent: number | null;
  total_images: number | null;
  sent_images: number | null;
}

export interface HealthHistoryResponse {
  camera_id: number;
  camera_name: string;
  reports: HealthReportPoint[];
}

export interface HealthHistoryFilters {
  days?: number;
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;    // YYYY-MM-DD
}

export interface ImageListItem {
  uuid: string;
  filename: string;
  camera_id: number;
  camera_name: string | null;
  site_name: string | null;
  captured_at: string;
  status: string;
  detection_count: number;
  top_species: string | null;
  max_confidence: number | null;
  thumbnail_url: string | null;
  // Same cache-busting rule as thumbnail_url for a replaced photo. Use it
  // instead of building the URL from the uuid.
  full_image_url: string | null;
  detections: Detection[];
  image_width: number | null;
  image_height: number | null;
  is_verified: boolean;
  is_hidden: boolean;
  is_liked: boolean;
  needs_review: boolean;
  observed_species: string[];  // Human observations for verified images
}

export interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Classification {
  id: number;
  species: string;
  confidence: number;
}

export interface Detection {
  id: number;
  category: string;
  bbox: BoundingBox;
  confidence: number;
  crop_path: string;
  classifications: Classification[];
}

// Human verification types
export interface HumanObservation {
  id: number;
  species: string;
  count: number;
  sex: string;
  life_stage: string;
  behavior: string;
  created_at: string;
  created_by_email: string;
  updated_at: string | null;
  updated_by_email: string | null;
}

export interface VerificationInfo {
  is_verified: boolean;
  verified_at: string | null;
  verified_by_email: string | null;
  notes: string | null;
}

export interface HumanObservationInput {
  species: string;
  count: number;
  sex: string;
  life_stage: string;
  behavior: string;
}

export interface SaveVerificationRequest {
  is_verified: boolean;
  observations: HumanObservationInput[];
}

export interface SaveVerificationResponse {
  message: string;
  verification: VerificationInfo;
  human_observations: HumanObservation[];
}

export interface SetLikeRequest {
  is_liked: boolean;
}

export interface SetLikeResponse {
  is_liked: boolean;
  liked_at: string | null;
  liked_by_email: string | null;
}

export interface SetNeedsReviewRequest {
  needs_review: boolean;
}

export interface SetNeedsReviewResponse {
  needs_review: boolean;
  needs_review_at: string | null;
  needs_review_by_email: string | null;
}

// Strongest hidden detection on an image with no visible detections.
// Lets the detail view show how close an "empty" image came to the thresholds.
export interface HiddenDetection {
  category: string;
  confidence: number;
  species: string | null;
  species_confidence: number | null;
  hidden_by: 'detection_threshold' | 'nothing_here' | 'classification_threshold';
}

export interface ImageDetail {
  id: number;
  uuid: string;
  filename: string;
  camera_id: number;
  camera_name: string | null;
  camera_location: { lat: number; lon: number } | null;
  site: { name: string; lat: number; lon: number } | null;
  captured_at: string;
  /** Server clock at arrival. The honest timestamp when a camera clock is off. */
  ingested_at: string;
  /** 'live' for FTPS uploads, 'bulk' for SD-card imports. */
  origin: string;
  /** Manufacturer and model, from the camera record or this photo's EXIF. */
  camera_model: string | null;
  deployment: { number: number; start_date: string; end_date: string | null } | null;
  /** 'day', 'night', or null when the site or the sun position is unknown. */
  day_night: string | null;
  storage_path: string;
  status: string;
  image_metadata: Record<string, any>;
  full_image_url: string;
  detections: Detection[];
  hidden_detection: HiddenDetection | null;
  verification: VerificationInfo;
  human_observations: HumanObservation[];
  is_liked: boolean;
  liked_by_email: string | null;
  needs_review: boolean;
  needs_review_by_email: string | null;
  /** User-assigned flags for events of interest, normalized lowercase. */
  tags: string[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface StatisticsOverview {
  total_images: number;
  total_cameras: number;
  total_species: number;
  images_today: number;
  first_image_date: string | null;  // YYYY-MM-DD or null if no images
  last_image_date: string | null;  // YYYY-MM-DD or null if no images
  has_bulk_images: boolean;  // project has at least one bulk-uploaded image; gates the Source filter
}

export interface TimelineDataPoint {
  date: string;
  count: number;
}

export interface SpeciesCount {
  species: string;
  /** Sum of each event's MaxN, so individuals rather than sightings. */
  count: number;
  /** Independent events behind that count. Null when the project groups nothing. */
  events?: number | null;
}

export interface LastUpdateResponse {
  last_update: string | null;
}

// Detection rate map types (GeoJSON). One feature per site; the rate is pooled
// over the site's deployments.
export interface SiteFeatureProperties {
  site_id: number;
  site_name: string;
  deployment_count: number;  // deployments pooled into this point
  first_date: string;  // earliest deployment start, YYYY-MM-DD
  last_date: string | null;  // latest deployment end, or null if any active
  trap_nights: number;  // summed across the site's deployments
  detection_count: number;
  detection_rate: number;  // detections per trap night
  detection_rate_per_100: number;  // detections per 100 trap nights
  /** Pooled count per species (lowercased) or detector category, only entries
   *  actually seen at the site. Summing the values gives detection_count.
   *  Feeds the richness and diversity map metrics. */
  species_counts: Record<string, number>;
}

export interface SiteFeatureGeometry {
  type: 'Point';
  coordinates: [number, number];  // [longitude, latitude]
}

export interface SiteFeature {
  type: 'Feature';
  id: string;  // site-<id>
  geometry: SiteFeatureGeometry;
  properties: SiteFeatureProperties;
}

export interface DetectionRateMapResponse {
  type: 'FeatureCollection';
  features: SiteFeature[];
}

// Which labels a statistic counts. Defined once in shared/label_source.py on
// the backend; the field that sets it lives in lib/labels-filter.ts.
export type LabelSource = 'merged' | 'verified' | 'ai';

export interface DetectionRateMapFilters {
  species?: string;
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;  // YYYY-MM-DD
  site_ids?: string;  // Comma-separated site IDs
  source?: LabelSource;
}

export interface Project {
  id: number;
  name: string;
  description: string | null;
  included_species: string[] | null;
  detection_threshold: number;
  classification_thresholds: ClassificationThresholds | null;
  blur_people: boolean;
  blur_vehicles: boolean;
  // Replace the photo of a detected person / vehicle with a placeholder on
  // arrival. Delete implies blur, the API keeps the pair consistent.
  delete_people: boolean;
  delete_vehicles: boolean;
  independence_interval_minutes: number;
  // Everyone who can open the project must have two-factor login, server
  // admins included. Checked at each user's next login.
  require_two_factor: boolean;
  // The classification model, picked at creation and never changed. A key
  // of the classification models catalog (classificationModelsApi).
  classification_model: string;
  // The language the species names show in, 'original' for the model's own
  // class names. label_languages are the languages the model has, and
  // label_names the ready map of stored label to shown name, which
  // normalizeLabel reads (utils/labels.ts).
  label_language: string;
  label_languages: string[];
  label_names: Record<string, string>;
  created_at: string;
  updated_at: string | null;
  image_url: string | null;
  thumbnail_url: string | null;
}

export interface ProjectCreate {
  name: string;
  description?: string;
  // null means all species are allowed, same as omitting it.
  included_species?: string[] | null;
  classification_model: string;
  // The taxonomy mapping CSV text, required for a SpeciesNet project only
  taxonomy_csv?: string;
}

export interface ProjectUpdate {
  name?: string;
  description?: string;
  included_species?: string[] | null;
  blur_people?: boolean;
  blur_vehicles?: boolean;
  delete_people?: boolean;
  delete_vehicles?: boolean;
  independence_interval_minutes?: number;
  require_two_factor?: boolean;
  label_language?: string;
  detection_threshold?: number;
  classification_thresholds?: ClassificationThresholds;
  // Needed when a narrower species list removes a label that rules or
  // thresholds use. Without it the server answers 409 with the impact.
  confirm_label_changes?: boolean;
}

export interface ProjectDeleteResponse {
  deleted_cameras: number;
  deleted_images: number;
  deleted_detections: number;
  deleted_classifications: number;
}

// User types
export interface User {
  id: number;
  email: string;
  is_active: boolean;
  is_verified: boolean;
  is_superuser: boolean;
  two_factor_enabled: boolean;
}

export interface ProjectMembershipInfo {
  project_id: number;
  project_name: string;
  role: string;
}

export interface UserWithMemberships extends User {
  project_memberships: ProjectMembershipInfo[];
  is_pending_invitation?: boolean;  // True if this is a pending invitation, not a registered user
  invitation_expires_at?: string;  // ISO timestamp when invitation expires
}

// Per-species classification confidence thresholds.
// `default` applies to every species the model knows about. `overrides`
// takes precedence per species. `null` on the project = no filtering.
export interface ClassificationThresholds {
  default: number;
  overrides: Record<string, number>;
}

// Project with user's role. A true superset of Project (the /users/me/projects
// endpoint returns every Project field plus the caller's role).
export interface ProjectWithRole extends Project {
  role: string;
  site_ids?: number[] | null;  // viewer site scope, null = all sites
}

// Server-wide settings
export interface ServerSettings {
  timezone: string | null;
  language: string;
  notify_backup_failures: boolean;
  notify_cold_tier_failures: boolean;
  notify_security_failures: boolean;
}

// Project user management
export interface ProjectUserInfo {
  user_id: number | null;  // null for pending invitations
  invitation_id: number | null;  // set for pending invitations, null for registered users
  email: string;
  role: string;
  site_ids?: number[] | null;  // viewer site scope, null = all sites
  is_registered: boolean;  // true for registered users, false for pending invitations
  is_active: boolean;
  is_verified: boolean;
  two_factor_enabled: boolean;  // always false for a pending invitation
  added_at: string;
}

export interface AddServerAdminRequest {
  email: string;
}

export interface AddServerAdminResponse {
  email: string;
  was_promoted: boolean;  // True if existing user promoted, False if new invitation created
  email_sent: boolean;  // false when the email to this address did not leave
  message: string;
}

export interface RemoveServerAdminResponse {
  message: string;
  user_id: number;
  email: string;
}

export interface AddProjectUserByEmailRequest {
  email: string;
  role: string;  // 'project-admin' or 'project-viewer'
  site_ids?: number[] | null;  // viewer site scope, null = all sites
}

export interface AddProjectUserByEmailResponse {
  email: string;
  role: string;
  was_invited: boolean;  // true if invitation created, false if existing user added
  email_sent: boolean;  // false when the email to this address did not leave
  message: string;
}

// Telegram Notifications
export interface TelegramConfig {
  bot_token: string | null;
  bot_username: string | null;
  is_configured: boolean;
  last_health_check: string | null;
  health_status: string | null;
}

export interface TelegramConfigureRequest {
  bot_token: string;
  bot_username: string;
}

export interface NotificationPreference {
  enabled: boolean;
  signal_phone: string | null;
  notify_species: string[] | null;
  notify_low_battery: boolean;
  battery_threshold: number;
  notify_system_health: boolean;
}

export interface NotificationPreferenceUpdate {
  enabled?: boolean;
  signal_phone?: string;
  notify_species?: string[] | null;
  notify_low_battery?: boolean;
  battery_threshold?: number;
  notify_system_health?: boolean;
}

// ============================================================================
// Dashboard visualization types
// ============================================================================

// Activity pattern (hourly diel activity)
export interface HourlyActivityPoint {
  hour: number;  // 0-23
  count: number;
}

export interface SunBands {
  dawn: number;     // fractional hour 0-24, civil dawn
  sunrise: number;  // fractional hour 0-24
  sunset: number;   // fractional hour 0-24
  dusk: number;     // fractional hour 0-24, civil dusk
}

export interface ActivityPatternResponse {
  hours: HourlyActivityPoint[];
  species: string;  // Species name or "all"
  total_detections: number;
  sun_bands: SunBands | null;  // null when no project camera GPS or polar day/night
  timezone: string;  // IANA name used to extract hours and to compute bands
}

export interface ActivityPatternFilters {
  species?: string;
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;  // YYYY-MM-DD
  site_ids?: string;  // Comma-separated site IDs
  source?: LabelSource;
}

export interface DateRangeFilters {
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;  // YYYY-MM-DD
  site_ids?: string;  // Comma-separated site IDs
}

// Detection trend (daily counts)
export interface DetectionTrendPoint {
  date: string;  // YYYY-MM-DD
  count: number;
}

export interface DetectionTrendFilters {
  species?: string;
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;  // YYYY-MM-DD
  site_ids?: string;  // Comma-separated site IDs
  source?: LabelSource;
}

// Trap effort (daily count of cameras deployed)
export interface TrapEffortPoint {
  date: string;  // YYYY-MM-DD
  active_cameras: number;
}

// Pipeline status
export interface PipelineStatusResponse {
  pending: number;
  classified: number;
  total_images: number;
  person_count: number;
  vehicle_count: number;
  animal_count: number;
  empty_count: number;
}

// Detection count at a given threshold
export interface DetectionCountSpecies {
  species: string;
  count: number;
}

export interface DetectionCountResponse {
  total: number;
  species: DetectionCountSpecies[];
}

// Project documents
export interface ProjectDocument {
  id: number;
  original_filename: string;
  file_size: number;
  content_type: string | null;
  description: string | null;
  uploaded_by_email: string | null;
  uploaded_at: string;
}

// Camera groups
export interface SiteGroup {
  id: number;
  name: string;
  site_ids: number[];
  created_at: string;
}

// Independence interval summary
export interface IndependenceSummarySpecies {
  species: string;
  raw_count: number;
  independent_count: number;
  independent_event_count: number;
}

export interface IndependenceSummaryResponse {
  raw_total: number;
  independent_total: number;
  independent_event_total: number;
  species: IndependenceSummarySpecies[];
}

// Naive occupancy (per-species presence/absence proportion at active sites)
// Group size = MaxN of an independent event: the most individuals seen in a
// single image within that event. Mirrors GroupSize* in routers/statistics.py.
export interface GroupSizeBin {
  group_size: number;
  events: number;
}

export interface GroupSizeSpecies {
  species: string;
  events: number;
  mean: number;
  min: number;
  max: number;
  histogram: GroupSizeBin[];
}

export interface GroupSizeMetadata {
  source: LabelSource;
  // 0 means the project groups nothing, so group size is individuals per image.
  independence_interval_minutes: number;
  window_start: string | null;
  window_end: string | null;
  note: string;
}

export interface GroupSizeResponse {
  species: GroupSizeSpecies[];
  metadata: GroupSizeMetadata;
}

export interface GroupSizeFilters {
  species?: string;   // comma-separated
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;    // YYYY-MM-DD
  site_ids?: string;    // comma-separated site IDs
  source?: LabelSource;
}

// The Trend page: the mean of the site rates per week or month. Mirrors
// RateTrend* in routers/statistics.py.
export type TrendPeriodSize = 'week' | 'month';

export interface RateTrendPeriod {
  period: string;  // "2024-W03" or "2024-01"
  start: string;   // YYYY-MM-DD
  end: string;
  n_sites: number;
  // Per 100 trap nights. mean is null for a gap: no site ran long enough.
  mean: number | null;
  sd: number | null;
  ci_low: number | null;
  ci_high: number | null;
}

export interface RateTrendSeries {
  // null for the line that sums every species in the filter.
  species: string | null;
  periods: RateTrendPeriod[];
}

export interface RateTrendResponse {
  granularity: TrendPeriodSize;
  first_date: string | null;
  last_date: string | null;
  series: RateTrendSeries[];
  metadata: {
    source: LabelSource;
    independence_interval_minutes: number;
  };
}

export interface RateTrendFilters {
  species?: string;   // comma-separated
  start_date?: string;  // YYYY-MM-DD
  end_date?: string;    // YYYY-MM-DD
  site_ids?: string;    // comma-separated site IDs
  source?: LabelSource;
  granularity?: TrendPeriodSize;  // left out, the server picks from the span
  per_species?: boolean;  // one line per species instead of their sum
}

export interface NaiveOccupancyPoint {
  species: string;
  sites_detected: number;
  sites_total: number;
  proportion: number;
  // MacKenzie 2002 single-season fit. Null when the model was skipped
  // (too few sites) or did not converge. CI bounds are null when psi
  // sits on a boundary (no Wald SE).
  psi?: number | null;
  psi_ci_low?: number | null;
  psi_ci_high?: number | null;
}

export interface NaiveOccupancyMetadata {
  window_start: string | null;  // YYYY-MM-DD, null when no date filter is set
  window_end: string | null;
  sites_total: number;
  project_ids: number[];
  detection_threshold: number | null;
  classification_threshold_default: number | null;
  independence_interval_minutes_recorded: number;
  note: string;
}

export interface NaiveOccupancyResponse {
  points: NaiveOccupancyPoint[];
  metadata: NaiveOccupancyMetadata;
}

export interface NaiveOccupancyFilters {
  start_date?: string;
  end_date?: string;
  site_ids?: string;  // Comma-separated site IDs
  top_n?: number;
  source?: LabelSource;
}

// Deployment timeline (Insights -> Deployment timeline)
export interface TrapNightInterval {
  start: string;  // YYYY-MM-DD
  end: string;
  trap_nights: number;
}

export interface TimelineDeployment {
  deployment_id: string;
  deployment_label: string;
  camera_model: string | null;
  configured_start: string;
  configured_end: string | null;
  // Right edge of the outer bar. Equals `configured_end` for closed CDPs;
  // for open CDPs stops at the last image day (or `configured_start` when
  // the camera has never delivered an image inside the CDP).
  effective_end: string;
  intervals: TrapNightInterval[];
  file_count: number;
}

export type CameraLivenessStatus = 'active' | 'inactive' | 'never_reported' | 'retired';

export interface TimelineSite {
  site_id: string | null;
  site_name: string;
  deployments: TimelineDeployment[];
  // Per-camera image-observed segments, gap-split with the same rule the
  // backend applies. The chart renders these as the solid bar per row.
  intervals: TrapNightInterval[];
  last_image_day: string | null;
  camera_status: CameraLivenessStatus;
}

export interface ConcurrentPoint {
  date: string;
  count: number;
}

export interface HeatmapPoint {
  date: string;
  site_id: number;
  count: number;
}

export interface CdpTransition {
  site_id: number;
  transition_date: string;
}

export interface TimelineMetrics {
  site_count: number;
  deployment_count: number;
  total_trap_nights: number;
  median_deployment_length_days: number | null;
  max_concurrent_cameras: number;
}

export interface TimelineResponse {
  sites: TimelineSite[];
  concurrent_cameras: ConcurrentPoint[];
  heatmap: HeatmapPoint[];
  cdp_transitions: CdpTransition[];
  metrics: TimelineMetrics;
  date_range_from: string | null;
  date_range_to: string | null;
}

export interface TimelineFilters {
  site_ids?: string;
  start_date?: string;
  end_date?: string;
  /** Only the heatmap view reads `heatmap`, and it dwarfs the rest of the
   *  response, so the bars view asks the server to leave it out. */
  include_heatmap?: boolean;
}

// Activity overlap (Insights -> Activity overlap)
export type DielClass = 'diurnal' | 'nocturnal' | 'crepuscular' | 'cathemeral';
export type DeltaEstimator = 'delta1' | 'delta4';
export type SampleSizeWarning = 'low_n_30' | 'low_n_50' | 'low_n_75';
export type TimeAxis = 'clock' | 'sun';

export interface SunBands {
  dawn: number;
  sunrise: number;
  sunset: number;
  dusk: number;
}

export interface SpeciesActivity {
  label: string;
  n: number;
  raw_detection_times: number[];
  kde_density: number[];
  diel_class: DielClass;
  diel_density_by_phase: Record<string, number>;
  sample_size_warning: SampleSizeWarning | null;
  dropped_polar: number;
}

export interface OverlapStat {
  delta_estimator: DeltaEstimator;
  delta: number;
  ci_low: number;
  ci_high: number;
  bootstrap_reps: number;
  min_n: number;
}

export interface ActivityOverlapResponse {
  species_a: SpeciesActivity;
  species_b: SpeciesActivity | null;
  overlap: OverlapStat | null;
  sun_bands: SunBands | null;
  sun_bands_reference_date: string | null;
  anchor_sun_bands: SunBands | null;
  time_axis: TimeAxis;
  project_timezone: string;
  independence_interval_minutes_recorded: number;
}

export interface ActivityOverlapFilters {
  species_a: string;
  species_b?: string;
  site_ids?: string;  // Comma-separated site IDs
  start_date?: string;
  end_date?: string;
  time_axis?: TimeAxis;
  source?: LabelSource;
}

// Taxonomy mapping
export interface TaxonomyMappingEntry {
  id: number;
  latin: string;
  common: string;
}

export interface TaxonomyMappingResponse {
  count: number;
  entries: TaxonomyMappingEntry[];
}

// What a label change does to detection rules and species reports. Counts
// only: rules are private to the user who made them.
export interface LabelChangeImpact {
  // The labels that disappear and that rules use
  labels: string[];
  // Rules that lose a label and keep others
  rules_updated: number;
  // Rules that have no label left
  rules_deleted: number;
  users_emailed: number;
}

export interface TaxonomyUploadResponse extends TaxonomyMappingResponse {
  // Unverified classifications that got a new label
  reprocessed_count: number;
  // What the upload removed, because its label is no longer in the list
  impact: LabelChangeImpact;
}

// API keys: what another platform reads the public API (/api/v1) with.
// The server says when a key counts as expiring (auth/api_keys.py).
export type ApiKeyStatus = 'active' | 'expiring' | 'expired';

export interface ApiKey {
  id: number;
  name: string;
  key_hint: string; // the last four characters of the key
  scopes: string[];
  created_by: string | null; // email, null when that user is gone
  created_at: string;
  expires_at: string | null; // null: no expiry
  last_used_at: string | null;
  status: ApiKeyStatus;
  server_wide: boolean; // a key of the whole server, not of one project
}

// The key itself, in the answer to creating it and never again.
export interface ApiKeyCreated extends ApiKey {
  key: string;
}

// The list of a project also holds the server keys: they work there too.
export interface ApiKeyList {
  keys: ApiKey[];
}

// The activity log: who did what, and when (services/api/utils/activity.py).
export interface ActivityEvent {
  id: number;
  created_at: string;
  actor_label: string; // the email then, or the name of an API key
  by_api_key: boolean;
  project_id: number | null; // null: a server event
  project_name: string | null; // the name then, also of a project that is gone
  action: string; // group.what, see lib/activity-texts.ts
  target_label: string | null; // the name of the thing then
  details: ActivityDetails | null;
}

// A changed field is [old, new], or null when the value is a secret.
export interface ActivityDetails {
  changes?: Record<string, [unknown, unknown] | null>;
  [key: string]: unknown;
}

export interface ActivityPage {
  events: ActivityEvent[];
  has_more: boolean;
}
