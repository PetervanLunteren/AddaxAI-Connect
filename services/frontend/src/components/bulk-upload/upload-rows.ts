/**
 * The rows of the bulk upload table, without React.
 *
 * One row per upload. `uploadStatus` is the one place that decides what a
 * row's status says and how it looks, so the status column, the default
 * sort and the Status filter cannot disagree.
 *
 * Progress comes from two places: the upload store for the folder this tab
 * is sending and the folders waiting in its line, the server for everything
 * else. A resume that waits is its job's row, so an upload never shows twice.
 */
import { t } from 'i18next';

import type { BulkUploadJob } from '../../api/bulkUpload';
import { siteLabel } from '../deployments/format';
import { queuedSummary, type ActiveUpload, type Queued } from '../../lib/bulkUploadStore';
import { NO_SITE } from '../../lib/panel-links';
import type { PillTone } from '../ui/StatusPill';
import { formatDate } from '../../utils/datetime';
import { formatNumber } from '../../utils/numbers';

export const TERMINAL_STATUSES = new Set<BulkUploadJob['status']>(['done', 'failed', 'cancelled']);

/** The Status filter's groups. Active is everything that is not finished. */
export type StatusGroup = 'active' | 'done' | 'failed' | 'stopped';

export interface UploadStatus {
  label: string;
  /** A second, muted line: time left, uploads ahead. */
  detail: string | null;
  /** A pill for what runs or needs attention, plain text for the rest. */
  tone: PillTone | null;
  spinner: boolean;
  group: StatusGroup;
  /** The default sort: the order the uploads run in, finished last. */
  order: number;
}

/** The Site filter's value for a chosen site that has been deleted since. */
export const DELETED_SITE = 'deleted';

export interface UploadRow {
  key: string;
  /** The number people call it by ("Upload 12"), per project. Null while it waits in the line: no job yet. */
  number: number | null;
  /** Null for a new folder that waits in this tab's line: no job yet. */
  job: BulkUploadJob | null;
  /** Its id in this tab's upload line while it waits there. */
  queuedId: string | null;
  /** This tab is sending the job's files right now. */
  live: boolean;
  folder: string;
  camera: string | null;
  photos: number;
  startedAt: string | null;
  startedBy: string | null;
  /** The site the user chose for the whole upload, or null when the photos find their own by GPS. */
  siteId: number | null;
  /** The chosen site's name, "Deleted site", or '' when none was chosen. */
  chosenSite: string;
  /**
   * What the Site filter finds this row by: where the photos are today, "No
   * site" last for photos without one, else the chosen site. The value is the
   * site's name, NO_SITE or DELETED_SITE, so it does not follow the language.
   */
  siteOptions: { value: string; label: string }[];
  /** The Site column: the labels of siteOptions, or ''. */
  site: string;
  /** The day of the first and of the last photo, "2026-09-02", after the clock correction. */
  firstPhoto: string | null;
  lastPhoto: string | null;
  /** The camera clock correction, in seconds. */
  timeOffsetSeconds: number;
  status: UploadStatus;
}

export function uploadRows(
  projectId: number,
  jobs: BulkUploadJob[],
  active: ActiveUpload | null,
  uploadEta: string | null,
  waiting: Queued[],
  blocked: boolean,
  /** The project's site names, or null while they load. */
  siteNames: Map<number, string> | null,
): UploadRow[] {
  const siteOf = (siteId: number | null) => {
    if (siteId === null || siteNames === null) return '';
    return siteNames.get(siteId) ?? t('bulkUpload.site.deleted', 'Deleted site');
  };
  // One rule for every upload: where its photos are. Until it has photos in
  // the project, the site that was chosen for it, if any.
  const sitesOf = (siteId: number | null, sites: string[], withoutSite: boolean) => {
    const chosenSite = siteOf(siteId);
    const siteOptions = sites.map((name) => ({ value: name, label: name }));
    if (withoutSite) siteOptions.push({ value: NO_SITE, label: siteLabel(null) });
    if (siteOptions.length === 0 && siteId !== null && chosenSite) {
      siteOptions.push({ value: siteNames?.has(siteId) ? chosenSite : DELETED_SITE, label: chosenSite });
    }
    return { siteId, chosenSite, siteOptions, site: siteOptions.map((o) => o.label).join(', ') };
  };

  // The line is the tab's, over all projects: what is ahead counts in full.
  const ahead = (index: number) => index + (active ? 1 : 0);
  const waitingStatusOf = (id: string) => {
    const index = waiting.findIndex((q) => q.id === id);
    return index < 0 ? null : waitingStatus(ahead(index), blocked && index === 0);
  };

  // The photo times are the camera's clock reading, without a time zone.
  const day = (time: string | null | undefined) => time?.slice(0, 10) ?? null;

  const jobRows = jobs.map((job): UploadRow => {
    const live = active !== null && active.jobUuid === job.uuid ? active : null;
    const queued = waitingStatusOf(job.uuid);
    return {
      key: job.uuid,
      number: job.number,
      job,
      queuedId: queued ? job.uuid : null,
      live: live !== null,
      folder: job.original_filename,
      camera: job.camera_name,
      photos: job.total_files,
      startedAt: job.created_at,
      startedBy: job.created_by_email,
      ...sitesOf(job.manifest?.site_id ?? null, job.sites, !!job.photos_without_site),
      firstPhoto: day(job.manifest?.date_range.start),
      lastPhoto: day(job.manifest?.date_range.end),
      timeOffsetSeconds: job.time_offset_seconds,
      status: queued ?? uploadStatus(job, live, live ? uploadEta : null, computeEta(job, jobs)),
    };
  });

  const newRows = waiting
    .filter((q): q is Extract<Queued, { kind: 'new' }> => q.kind === 'new' && q.args.projectId === projectId)
    .map((q): UploadRow => {
      const summary = queuedSummary(q);
      return {
        key: q.id,
        number: null,
        job: null,
        queuedId: q.id,
        live: false,
        folder: summary.folder,
        camera: summary.camera,
        photos: summary.photos,
        startedAt: null,
        startedBy: null,
        ...sitesOf(q.args.siteId ?? null, [], false),
        firstPhoto: day(q.args.manifest.date_range.start),
        lastPhoto: day(q.args.manifest.date_range.end),
        timeOffsetSeconds: q.args.timeOffsetSeconds,
        status: waitingStatusOf(q.id)!,
      };
    });

  return [...jobRows, ...newRows];
}

const uploadsAhead = (count: number) => t('bulkUpload.status.ahead', {
  count,
  defaultValue_one: '{{count}} upload ahead',
  defaultValue_other: '{{count}} uploads ahead',
});

function waitingStatus(ahead: number, blocked: boolean): UploadStatus {
  if (blocked) {
    return {
      label: t('bulkUpload.status.notStarted', 'Could not start'),
      detail: null, tone: 'error', spinner: false, group: 'active', order: 3,
    };
  }
  return {
    label: t('bulkUpload.status.waitingUpload', 'Waiting to upload'),
    detail: ahead > 0 ? uploadsAhead(ahead) : null,
    tone: 'muted', spinner: false, group: 'active', order: 3,
  };
}

export function uploadStatus(
  job: BulkUploadJob,
  live: ActiveUpload | null,
  uploadEta: string | null,
  processEta: string | null,
): UploadStatus {
  const counts = deriveRowCounts(job, live);
  if (live) {
    const parts = [
      uploadEta,
      live.failed > 0
        ? t('bulkUpload.status.filesFailed', {
            count: live.failed,
            shown: formatNumber(live.failed),
            defaultValue_one: '{{shown}} failed',
            defaultValue_other: '{{shown}} failed',
          })
        : null,
    ].filter(Boolean);
    return {
      label: t('bulkUpload.status.uploading', 'Uploading {{percent}} %', { percent: counts.uploadPercent }),
      detail: parts.length ? parts.join(', ') : null,
      tone: 'neutral', spinner: true, group: 'active', order: 0,
    };
  }
  switch (job.status) {
    case 'processing': {
      // Waiting behind other uploads with nothing analysed yet: say how many
      // are ahead instead of a 0 % with an estimate that means nothing.
      const ahead = job.queue_position ?? 0;
      if (ahead > 0 && counts.processDone === 0) {
        return {
          label: t('bulkUpload.status.waitingAnalysis', 'Waiting for analysis'),
          detail: uploadsAhead(ahead),
          tone: 'muted', spinner: false, group: 'active', order: 2,
        };
      }
      return {
        label: t('bulkUpload.status.analysing', 'Analysing {{percent}} %', { percent: counts.processPercent }),
        detail: processEta,
        tone: 'neutral', spinner: true, group: 'active', order: 1,
      };
    }
    case 'uploading':
      return { label: t('bulkUpload.status.paused', 'Paused'), detail: null, tone: 'warning', spinner: false, group: 'active', order: 4 };
    case 'failed':
      return { label: t('bulkUpload.status.failed', 'Failed'), detail: null, tone: 'error', spinner: false, group: 'failed', order: 5 };
    case 'done':
      return { label: t('bulkUpload.status.done', 'Done'), detail: null, tone: null, spinner: false, group: 'done', order: 6 };
    case 'cancelled':
      return { label: t('bulkUpload.status.stopped', 'Stopped'), detail: null, tone: null, spinner: false, group: 'stopped', order: 7 };
  }
}

/** "3 Jun 2026", or "3 Jun 2026 to 9 Jun 2026", in the language of the app. */
export function formatDateRange(start: string | null, end: string | null): string {
  if (start && end && start.slice(0, 10) === end.slice(0, 10)) return formatDate(start);
  return t('common.dateRange', '{{from}} to {{to}}', { from: formatDate(start, '?'), to: formatDate(end, '?') });
}

export function buildCurationHref(projectId: number, job: BulkUploadJob): string | null {
  // Done jobs that actually imported images. Curation shows classified images,
  // which is the whole import for a done job. Skip when nothing was imported
  // (all duplicates, or images later deleted) so the link never lands on an
  // empty curation view. A cancelled job has non-classified leftovers curation
  // cannot show, so it uses "Delete photos" (all statuses) instead.
  if (job.status !== 'done' || job.processed_files <= 0) return null;
  const params = new URLSearchParams();
  params.set('bulk_upload_job', job.uuid);
  return `/projects/${projectId}/manage-images?${params.toString()}`;
}

// ----- What came of a finished job -----

export interface ResultLine {
  id: string;
  label: string;
  value: number;
}

// The line a skipped photo counts on.
const SKIP_LABELS = {
  noLocation: t('bulkUpload.result.noLocation', 'Skipped without location'),
  noDate: t('bulkUpload.result.noDate', 'Skipped without date'),
  tooLarge: t('bulkUpload.result.tooLarge', 'Skipped as too large'),
  notJpeg: t('bulkUpload.result.notJpeg', 'Skipped as not a JPEG photo'),
  unknownCamera: t('bulkUpload.result.unknownCamera', 'Skipped from an unknown camera'),
  unreadable: t('bulkUpload.result.unreadable', 'Skipped as unreadable'),
  other: t('bulkUpload.result.otherReason', 'Skipped for another reason'),
};

// Why the worker skipped a photo. The keys are the reasons in
// services/bulk-upload/worker.py. Unknown keys fall back to "for another
// reason", so a new reason never breaks the list.
const SKIP_REASONS: Record<string, keyof typeof SKIP_LABELS> = {
  // Jobs from before photos without a usable location were kept.
  invalid_gps: 'noLocation',
  missing_gps: 'noLocation',
  missing_datetime: 'noDate',
  too_large: 'tooLarge',
  not_a_photo: 'notJpeg',
  unsupported_camera: 'unknownCamera',
  processing_timeout: 'unreadable',
  unexpected_error: 'unreadable',
};

/**
 * What came of a finished upload, one count per line: new photos, photos
 * already in the project, and the skipped ones by reason. The Log has the
 * same per photo. Empty while the upload still runs.
 */
export function resultLines(job: BulkUploadJob): ResultLine[] {
  if (!TERMINAL_STATUSES.has(job.status)) return [];
  const summary = job.manifest?.process_summary;
  const skippedTotal = (value: number): ResultLine => (
    { id: 'skipped', label: t('bulkUpload.result.skipped', 'Skipped'), value }
  );
  if (!summary) {
    // Jobs from before the worker kept a summary, or that ended before it.
    return [
      { id: 'analysed', label: t('bulkUpload.result.analysed', 'Analysed'), value: job.processed_files },
      skippedTotal(job.skipped_files),
    ].filter((line) => line.value > 0);
  }
  let skipped: ResultLine[];
  if (summary.skip_reasons) {
    const counts = new Map<keyof typeof SKIP_LABELS, number>();
    for (const [reason, n] of Object.entries(summary.skip_reasons)) {
      const id = SKIP_REASONS[reason] ?? 'other';
      counts.set(id, (counts.get(id) ?? 0) + n);
    }
    skipped = Array.from(counts, ([id, value]) => ({ id, label: SKIP_LABELS[id], value }));
  } else {
    // Jobs from before the worker recorded reasons only have the total.
    skipped = [skippedTotal(summary.other_skipped)];
  }
  // Two lines show also at 0, because the 0 is the answer. New photos: it
  // explains an upload without a Curation button. And for a stopped upload,
  // how many of its new photos are analysed and in the project: without it
  // "New photos 300" reads as if all 300 came in. The count drops when
  // photos are deleted, so the label says what is there now.
  return [
    { id: 'new', label: t('bulkUpload.result.newPhotos', 'New photos'), value: summary.queued_for_pipeline },
    ...(job.status === 'cancelled'
      ? [{
          id: 'analysed',
          label: t('bulkUpload.result.analysedInProject', 'Analysed photos in the project'),
          value: job.processed_files,
        }]
      : []),
    ...[
      { id: 'duplicates', label: t('bulkUpload.result.alreadyInProject', 'Already in the project'), value: summary.duplicates },
      ...skipped,
    ].filter((line) => line.value > 0),
  ];
}

// ----- Progress -----

interface RowCounts {
  uploadDone: number;
  uploadPercent: number;
  processDone: number;
  processPercent: number;
}

function deriveRowCounts(job: BulkUploadJob, active: ActiveUpload | null): RowCounts {
  const total = Math.max(job.total_files, 1);
  let uploadDone: number;
  if (active !== null) {
    uploadDone = active.uploaded + active.skipped;
  } else if (job.status === 'uploading') {
    // No live session for this job in this tab. Server doesn't track
    // partial upload progress yet, so it's effectively unknown.
    uploadDone = 0;
  } else {
    // Past the upload phase by definition.
    uploadDone = job.total_files;
  }
  const processDone = job.processed_files + job.skipped_files;
  const processPercent =
    job.status === 'done' || job.status === 'processing'
      ? honestPercent(processDone, total)
      : 0;
  return {
    uploadDone,
    uploadPercent: honestPercent(uploadDone, total),
    processDone,
    processPercent,
  };
}

// Floor instead of round so we never claim 100 % while files are
// still in flight. 19,345 / 19,380 is 99.81 %; rounded it would
// show as 100 % alongside "Less than a minute left", which reads
// contradictory. Only show 100 % when the phase is genuinely
// complete.
function honestPercent(done: number, total: number): number {
  if (total <= 0) return 0;
  if (done >= total) return 100;
  return Math.min(99, Math.max(0, Math.floor((done / total) * 100)));
}

// ----- Time left -----

// Seconds/image fallback used for the first MIN_SAMPLE files of any
// fresh job, before it has enough signal to calibrate from its own
// throughput. Tuned to the live detection + classification path.
const DEFAULT_PROCESS_SECONDS_PER_IMAGE = 2;
const MIN_SAMPLE = 20;

function remainingFiles(job: BulkUploadJob): number {
  return Math.max(0, job.total_files - job.processed_files - job.skipped_files);
}

// Per-job seconds/image, computed from THIS job's own progress when
// there's enough signal. Skipped duplicates count toward completion
// because each one took real wall-clock time (a DB lookup, ~20 ms)
// and we want the ETA to track the actual mix of skips and
// full-pipeline processing the worker is doing right now.
function jobRate(job: BulkUploadJob): number {
  if (job.status !== 'processing' || !job.process_started_at) {
    return DEFAULT_PROCESS_SECONDS_PER_IMAGE;
  }
  const completed = job.processed_files + job.skipped_files;
  if (completed < MIN_SAMPLE) return DEFAULT_PROCESS_SECONDS_PER_IMAGE;
  const elapsedSec =
    (Date.now() - new Date(job.process_started_at).getTime()) / 1000;
  if (elapsedSec <= 0) return DEFAULT_PROCESS_SECONDS_PER_IMAGE;
  return Math.max(0.001, elapsedSec / completed);
}

function bucketEta(seconds: number): string {
  if (seconds < 60) return t('bulkUpload.timeLeft.underMinute', 'Less than a minute left');
  if (seconds < 5 * 60) return t('bulkUpload.timeLeft.fewMinutes', 'A few minutes left');
  if (seconds < 15 * 60) return t('bulkUpload.timeLeft.tenMinutes', 'About 10 minutes left');
  if (seconds < 30 * 60) return t('bulkUpload.timeLeft.twentyMinutes', 'About 20 minutes left');
  if (seconds < 60 * 60) return t('bulkUpload.timeLeft.halfHour', 'About half an hour left');
  if (seconds < 2 * 3600) return t('bulkUpload.timeLeft.hour', 'About an hour left');
  if (seconds < 4 * 3600) return t('bulkUpload.timeLeft.fewHours', 'A few hours left');
  return t('bulkUpload.timeLeft.severalHours', 'Several hours left');
}

// Time left for a job in analysis: its own remaining files plus those of
// every job the worker runs before it, each at its own measured rate. Mixed
// queues (one job mostly duplicates, another all new images) get sane
// combined estimates without lumping every job onto one global rate.
function computeEta(job: BulkUploadJob, allJobs: BulkUploadJob[]): string | null {
  if (job.status !== 'processing') return null;
  const inFlight = allJobs
    .filter((j) => j.status === 'processing')
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const myIndex = inFlight.findIndex((j) => j.uuid === job.uuid);
  if (myIndex < 0) return null;
  const totalSeconds = inFlight
    .slice(0, myIndex + 1)
    .reduce((sum, j) => sum + remainingFiles(j) * jobRate(j), 0);
  return bucketEta(totalSeconds);
}

/** Time left for the folder this tab is sending, from its rate so far. */
export function computeUploadEta(active: ActiveUpload): string | null {
  const elapsedSeconds = (Date.now() - active.startedAt) / 1000;
  const remaining = Math.max(0, active.total - (active.uploaded + active.skipped));
  if (active.uploaded < 5 || elapsedSeconds <= 0 || remaining === 0) return null;
  const rate = active.uploaded / elapsedSeconds;
  if (rate <= 0) return null;
  return bucketEta(remaining / rate);
}
