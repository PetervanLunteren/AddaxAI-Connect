/**
 * Bulk-upload runtime store: the upload line of this browser tab.
 *
 * Folders the user confirms wait in `waiting` and go up one at a time, in
 * the order they were added. The store owns the line and the upload loop,
 * so the dialog can close right after Upload and the line survives moving
 * to another page. Module-level (Zustand outside React) because the loop
 * must outlive every component.
 *
 * The rule of the line:
 * - An upload that started and ended (done, paused because files did not
 *   arrive, or stopped by the user) lets the next one start.
 * - An upload that could not start at all (the server refused the job,
 *   no connection) goes back to the front of the line, and the line stops
 *   with the reason in `blocked` until the user clicks Continue.
 *
 * A new folder gets its server job only when its turn comes, so the
 * server's disk check and job limit see the state of that moment.
 *
 * One runner, `drain`, is the only thing that starts an upload.
 */
import { t } from 'i18next';
import { create } from 'zustand';
import {
  bulkUploadApi,
  bulkUploadJobsKey,
  type BulkUploadJob,
  type BulkUploadManifest,
} from '../api/bulkUpload';
import { apiErrorMessage } from '../api/client';
import type { ScanEntry } from '../workers/bulkScanWorker';
import { queryClient } from './query-client';
import type { Camera } from '../api/types';
import { formatNumber } from '../utils/numbers';

const UPLOAD_CONCURRENCY = 4;
const UPLOAD_RETRIES = 3;

export interface ActiveUpload {
  jobUuid: string;
  projectId: number;
  // Number of files this upload sends in total, over all sessions.
  // Excludes files the scan could not read and files already in the
  // project.
  total: number;
  uploaded: number;
  // Files already on the server when we started (resume case, or
  // pre-flight dedup hits). Counted into "done" so the bar and
  // percent reflect what's left for THIS session.
  skipped: number;
  failed: number;
  startedAt: number;
  // Set by cancelActive(). The loop reads it on each iteration
  // and exits cleanly without calling finalize. The cancel call
  // happens once the loop has actually stopped, so MinIO doesn't
  // see partial-state races.
  cancelled: boolean;
}

interface Callbacks {
  onError: (msg: string) => void;
  onSuccess: () => void;
}

interface BeginNewArgs extends Callbacks {
  projectId: number;
  folderName: string;
  // Exactly one of deviceId (Mode A, profile-matched camera) or siteId
  // (Mode B, a chosen site). With a site, camera is the camera chosen for
  // it; without one the photos have no camera.
  deviceId?: string;
  siteId?: number;
  camera?: Camera;
  manifest: BulkUploadManifest;
  // Paths of files already in the project, left out of the upload.
  excludedPaths: string[];
  // Camera clock correction, already applied to manifest and entries.
  timeOffsetSeconds: number;
  files: File[];
  entries: ScanEntry[];
}

interface BeginResumeArgs extends Callbacks {
  projectId: number;
  resumeJob: BulkUploadJob;
  files: File[];
  entries: ScanEntry[];
}

/** An upload in the line. A resume's id is its job's uuid. */
export type Queued =
  | { id: string; kind: 'new'; args: BeginNewArgs }
  | { id: string; kind: 'resume'; args: BeginResumeArgs };

interface State {
  active: ActiveUpload | null;
  waiting: Queued[];
  /** Why the first upload in the line could not start. The line waits. */
  blocked: string | null;
}

interface Actions {
  /** Add a folder to the line. True when it waits behind another upload. */
  beginNew: (args: BeginNewArgs) => boolean;
  beginResume: (args: BeginResumeArgs) => boolean;
  cancelActive: () => void;
  removeWaiting: (id: string) => void;
  continueLine: () => void;
}

/** For useBulkUploadStore: a reload of the page now would stop an upload. */
export const isUploading = (state: State): boolean =>
  state.active !== null || state.waiting.length > 0;

export const useBulkUploadStore = create<State & Actions>((set, get) => ({
  active: null,
  waiting: [],
  blocked: null,
  beginNew: (args) => enqueue({ id: crypto.randomUUID(), kind: 'new', args }),
  beginResume: (args) => enqueue({ id: args.resumeJob.uuid, kind: 'resume', args }),
  cancelActive: () => {
    const active = get().active;
    if (active) set({ active: { ...active, cancelled: true } });
  },
  removeWaiting: (id) => {
    const { waiting, blocked } = get();
    // Removing the upload that blocks the line lets the rest go on.
    const wasBlockedHead = blocked !== null && waiting[0]?.id === id;
    set({
      waiting: waiting.filter((q) => q.id !== id),
      blocked: wasBlockedHead ? null : blocked,
    });
    if (wasBlockedHead) void drain();
  },
  continueLine: () => {
    set({ blocked: null });
    void drain();
  },
}));

const getState = () => useBulkUploadStore.getState();
const setState = (partial: Partial<State>) => useBulkUploadStore.setState(partial);

// True while drain runs. The one fact `active` cannot express: between two
// uploads, and while a job is being created, nothing is active yet.
let draining = false;

/** True while an upload runs or waits in this tab. */
export function lineIsBusy(): boolean {
  const { active, waiting } = getState();
  return draining || active !== null || waiting.length > 0;
}

function enqueue(item: Queued): boolean {
  const waits = lineIsBusy();
  setState({ waiting: [...getState().waiting, item] });
  void drain();
  return waits;
}

async function drain(): Promise<void> {
  if (draining) return;
  draining = true;
  try {
    for (;;) {
      const { waiting, blocked } = getState();
      const next = waiting[0];
      if (blocked !== null || !next) return;
      setState({ waiting: waiting.slice(1) });
      const refusal = next.kind === 'new'
        ? await runNewUpload(next.args)
        : await runResumeUpload(next.args);
      if (refusal !== null) {
        setState({ waiting: [next, ...getState().waiting], blocked: refusal });
        return;
      }
    }
  } finally {
    draining = false;
  }
}

/** What the table shows of an upload that waits: its folder, camera and size. */
export function queuedSummary(item: Queued) {
  if (item.kind === 'resume') {
    const job = item.args.resumeJob;
    return { projectId: item.args.projectId, folder: job.original_filename, camera: job.camera_name, photos: job.total_files };
  }
  const { args } = item;
  return {
    projectId: args.projectId,
    folder: args.folderName,
    camera: args.deviceId ?? args.camera?.name ?? null,
    photos: planUpload(args.entries, args.excludedPaths).length,
  };
}

/**
 * The upload plan for a scanned folder.
 *
 * Every valid file gets a fixed index: its position in the valid files
 * sorted by path. The index is the file's key on the server, so a resume
 * must give every file the same index again. That is why files already in
 * the project are left out of `toSend`, never out of the numbering.
 */
function planUpload(entries: ScanEntry[], excludedPaths: string[]) {
  const excluded = new Set(excludedPaths);
  const indexed = entries
    .filter((e) => e.status === 'valid')
    .sort((a, b) => a.relative_path.localeCompare(b.relative_path))
    .map((entry, index) => ({ entry, index }));
  return indexed.filter(({ entry }) => !excluded.has(entry.relative_path));
}

type PlannedFile = ReturnType<typeof planUpload>[number];

// Each returns null once the upload started and ended, however it ended,
// or the reason it could not start.

async function runNewUpload(args: BeginNewArgs): Promise<string | null> {
  const toSend = planUpload(args.entries, args.excludedPaths);
  const totalBytes = toSend.reduce((sum, f) => sum + f.entry.size, 0);

  let job: BulkUploadJob;
  try {
    job = await bulkUploadApi.createJob(args.projectId, {
      folder_name: args.folderName,
      device_id: args.deviceId,
      site_id: args.siteId,
      camera_id: args.camera?.id,
      total_files: toSend.length,
      total_bytes: totalBytes,
      manifest: args.manifest,
      time_offset_seconds: args.timeOffsetSeconds,
    });
  } catch (err) {
    return apiErrorMessage(err);
  }

  await runSession(args, job.uuid, toSend, new Set());
  return null;
}

async function runResumeUpload(args: BeginResumeArgs): Promise<string | null> {
  const job = args.resumeJob;
  // Ask the server again which files are already in the project, so the
  // plan, and with it every file's index, matches the first session.
  let excludedPaths: string[];
  let alreadyUploaded: Set<number>;
  try {
    excludedPaths = job.camera_id
      ? await bulkUploadApi.checkDuplicates(args.projectId, { camera_id: job.camera_id }, args.entries)
      : [];
    alreadyUploaded = new Set(await bulkUploadApi.uploadedIndexes(args.projectId, job.uuid));
  } catch (err) {
    return apiErrorMessage(err);
  }

  const toSend = planUpload(args.entries, excludedPaths);
  await runSession(args, job.uuid, toSend, alreadyUploaded);
  return null;
}

/**
 * Send what is not on the server yet, then hand the job to the worker.
 * Shared by a new upload and a resume.
 */
async function runSession(
  args: Pick<BeginNewArgs, 'projectId' | 'files' | 'onError' | 'onSuccess'>,
  jobUuid: string,
  toSend: PlannedFile[],
  alreadyUploaded: Set<number>,
) {
  const queue = toSend.filter((f) => !alreadyUploaded.has(f.index));
  setState({
    active: {
      jobUuid,
      projectId: args.projectId,
      total: toSend.length,
      uploaded: 0,
      skipped: toSend.length - queue.length,
      failed: 0,
      startedAt: Date.now(),
      cancelled: false,
    },
  });
  void refreshJobs(args.projectId);

  await runUploadLoop(args.projectId, jobUuid, args.files, queue);

  if (getState().active?.cancelled) {
    try {
      // Mark the job cancelled (keeps the row as "Stopped", clears staging)
      // rather than removing it, so a stopped upload behaves like a stopped
      // processing job.
      await bulkUploadApi.cancel(args.projectId, jobUuid);
    } catch {
      // The row may already be gone, or the worker may have flipped
      // state. Either way the user asked to stop, do not block.
    }
  } else if ((getState().active?.failed ?? 0) > 0) {
    // Never start an incomplete job. The job stays paused and the row offers
    // Resume, which sends only the files that are missing.
    const failed = getState().active!.failed;
    args.onError(
      t('bulkUpload.filesFailed', {
        count: failed,
        written: formatNumber(failed),
        defaultValue_one: '{{written}} file did not upload. Check the connection and resume the upload.',
        defaultValue_other: '{{written}} files did not upload. Check the connection and resume the upload.',
      }),
    );
  } else {
    try {
      await bulkUploadApi.finalize(args.projectId, jobUuid, toSend.length);
      args.onSuccess();
    } catch (err) {
      args.onError(t('bulkUpload.startFailed', 'Failed to start processing, {{reason}}', { reason: apiErrorMessage(err) }));
    }
  }

  // Load the job's new state before letting go of the live row, so the row
  // goes straight from the live progress to the server's state.
  await refreshJobs(args.projectId);
  setState({ active: null });
}

function refreshJobs(projectId: number): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: bulkUploadJobsKey(projectId) });
}

async function runUploadLoop(
  projectId: number,
  jobUuid: string,
  files: File[],
  queue: PlannedFile[],
) {
  let cursor = 0;

  const isCancelled = () => Boolean(getState().active?.cancelled);
  const bump = (field: 'uploaded' | 'failed') => {
    const a = getState().active;
    if (a) setState({ active: { ...a, [field]: a[field] + 1 } });
  };

  const worker = async () => {
    while (true) {
      if (isCancelled()) return;
      const next = queue[cursor];
      if (!next) return;
      cursor += 1;
      const { entry, index } = next;
      let attempt = 0;
      while (attempt < UPLOAD_RETRIES) {
        try {
          await bulkUploadApi.uploadFile(projectId, jobUuid, index, files[entry.index]);
          bump('uploaded');
          break;
        } catch {
          attempt += 1;
          if (attempt >= UPLOAD_RETRIES) {
            bump('failed');
          } else {
            await new Promise((r) => setTimeout(r, 500 * attempt));
          }
        }
      }
    }
  };

  await Promise.all(
    Array.from({ length: UPLOAD_CONCURRENCY }, () => worker()),
  );
}

// Closing the tab drops the line and stops the upload that runs. Ask first.
window.addEventListener('beforeunload', (event) => {
  if (!lineIsBusy()) return;
  event.preventDefault();
  // Older browsers only show the prompt when returnValue is set.
  event.returnValue = '';
});
