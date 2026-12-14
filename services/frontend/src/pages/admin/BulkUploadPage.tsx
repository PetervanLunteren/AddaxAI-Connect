/**
 * Bulk image upload page (project admin only)
 *
 * Header has a single "+ Bulk upload" button that opens a modal. The
 * modal runs a three-step flow: pick a folder, scan EXIF locally, then
 * review the preview and pick a camera. Upload hands the folder to the
 * upload store, which sends it file by file. Body of the page is the
 * uploads table, which polls every 5 s while any upload is not finished.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Trans, useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Loader2,
  Upload,
  Plus,
  FolderOpen,
  RotateCw,
} from 'lucide-react';

import { Button } from '../../components/ui/Button';
import { Callout } from '../../components/ui/Callout';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from '../../components/ui/Dialog';
import { useProject } from '../../contexts/ProjectContext';
import { useToast } from '../../components/ui/Toaster';
import { apiErrorMessage } from '../../api/client';
import { sitesApi } from '../../api/sites';
import { SiteField } from '../../components/sites/SiteField';
import { CameraField } from '../../components/cameras/CameraField';
import type { Camera } from '../../api/types';
import { ClockOffsetDialog } from '../../components/ClockOffsetDialog';
import { UploadsTable } from '../../components/bulk-upload/UploadsTable';
import { TERMINAL_STATUSES, formatDateRange } from '../../components/bulk-upload/upload-rows';
import { formatOffset, shiftEntries } from '../../utils/clock-offset';
import {
  bulkUploadApi,
  bulkUploadJobsKey,
  type BulkUploadJob,
  type BulkUploadManifest,
  type DuplicateTarget,
  type ScanProfileEntry,
} from '../../api/bulkUpload';
import type { ScanEntry, ScanResult } from '../../workers/bulkScanWorker';
import { queuedSummary, useBulkUploadStore } from '../../lib/bulkUploadStore';
import { BULK_UPLOAD_SITE_PARAM, useOpenPanelFromLink } from '../../lib/panel-links';
import { formatNumber } from '../../utils/numbers';

const MAX_FILES_PER_JOB = 20000;
const ALWAYS_FRESH = { staleTime: 0, gcTime: 0 } as const;
// Same value as BULK_MAX_FILE_MB in shared/shared/bulk_jobs.py.
const MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024;

export const BulkUploadPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;
  const [modalOpen, setModalOpen] = useState(false);
  const queryClient = useQueryClient();
  const toast = useToast();

  const { data: jobs } = useQuery({
    queryKey: bulkUploadJobsKey(projectId!),
    queryFn: () => bulkUploadApi.list(projectId!),
    enabled: projectId !== undefined,
    refetchInterval: (query) => {
      const data = query.state.data as BulkUploadJob[] | undefined;
      if (!data) return 5000;
      const anyOpen = data.some((j) => !TERMINAL_STATUSES.has(j.status));
      return anyOpen ? 5000 : false;
    },
  });

  const cancelActiveUpload = useBulkUploadStore((s) => s.cancelActive);
  const activeUploadUuid = useBulkUploadStore((s) => s.active?.jobUuid ?? null);
  const waiting = useBulkUploadStore((s) => s.waiting);
  const blocked = useBulkUploadStore((s) => s.blocked);
  const continueLine = useBulkUploadStore((s) => s.continueLine);
  // A paused upload that runs or waits in this tab's line cannot be resumed
  // a second time.
  const inLine = new Set([activeUploadUuid, ...waiting.map((q) => q.id)]);

  const cancelMutation = useMutation({
    mutationFn: (uuid: string) => bulkUploadApi.cancel(projectId!, uuid),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: bulkUploadJobsKey(projectId!) });
      toast.success(t('bulkUpload.stop.done', 'Upload stopped'));
    },
    onError: (err: unknown) => {
      toast.error(t('bulkUpload.stop.failed', 'Stop failed, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  const deleteImagesMutation = useMutation({
    mutationFn: (uuid: string) => bulkUploadApi.deleteImages(projectId!, uuid),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: bulkUploadJobsKey(projectId!) });
      toast.success(t('bulkUpload.deletePhotos.done', {
        count: res.deleted,
        shown: formatNumber(res.deleted),
        defaultValue_one: 'Deleted {{shown}} photo',
        defaultValue_other: 'Deleted {{shown}} photos',
      }));
    },
    onError: (err: unknown) => {
      toast.error(t('bulkUpload.deletePhotos.failed', 'Delete failed, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  // One confirm dialog drives both the Stop and Delete-images actions.
  const [confirm, setConfirm] = useState<{ kind: 'stop' | 'delete-images'; job: BulkUploadJob } | null>(null);
  // Stop dialog only: also delete the images already imported by the job.
  const [alsoDelete, setAlsoDelete] = useState(false);

  const closeConfirm = useCallback(() => {
    setConfirm(null);
    setAlsoDelete(false);
  }, []);

  const handleConfirm = useCallback(() => {
    if (!confirm) return;
    const uuid = confirm.job.uuid;
    if (confirm.kind === 'stop') {
      // An active client-side upload stops via the store (which halts the
      // loop, then marks the job cancelled). Anything else hits the API.
      if (uuid === activeUploadUuid) {
        cancelActiveUpload();
      } else if (alsoDelete) {
        // Stop first so the workers stop touching the job, then delete what
        // already landed.
        cancelMutation
          .mutateAsync(uuid)
          .then(() => deleteImagesMutation.mutate(uuid))
          .catch(() => {});
      } else {
        cancelMutation.mutate(uuid);
      }
    } else {
      deleteImagesMutation.mutate(uuid);
    }
    closeConfirm();
  }, [confirm, alsoDelete, activeUploadUuid, cancelActiveUpload, cancelMutation, deleteImagesMutation, closeConfirm]);

  // Watch every poll for a job that just moved from 'processing' to a
  // terminal state and surface it. Toast for users on the page, plus
  // a desktop notification if they granted permission earlier.
  const prevStatusesRef = useRef<Map<string, BulkUploadJob['status']>>(new Map());
  useEffect(() => {
    if (!jobs) return;
    for (const job of jobs) {
      const prev = prevStatusesRef.current.get(job.uuid);
      const becameTerminal =
        prev === 'processing'
        && (job.status === 'done' || job.status === 'failed');
      if (becameTerminal) {
        const happy = job.status === 'done';
        const body = happy
          ? t('bulkUpload.finished.done', 'Upload {{number}} is done', { number: job.number })
          : t('bulkUpload.finished.failed', 'Upload {{number}} failed', { number: job.number });
        if (happy) toast.success(body);
        else toast.error(body);
        // Fire a desktop notification only when the user has already
        // granted permission. Asking from here would be a permission
        // prompt with no user gesture and would be ignored anyway.
        if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
          try {
            new Notification(t('bulkUpload.finished.title', 'Bulk upload finished'), { body });
          } catch {
            // Some browsers reject notifications from non-secure
            // contexts; that's fine, the toast already fired.
          }
        }
      }
      prevStatusesRef.current.set(job.uuid, job.status);
    }
  }, [jobs, toast, t]);

  // The modal can open in two modes: a fresh upload (no preset), or
  // a resume of a specific job (resumeIntent set). The resume mode
  // skips the banner step and goes straight to "pick the folder".
  const [resumeIntent, setResumeIntent] = useState<BulkUploadJob | null>(null);
  // The site the Upload button of a site panel came from. Only the start
  // value of the site field, cleared when the modal closes.
  const [presetSiteId, setPresetSiteId] = useState<number | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();

  // Permission is requested on the first click of the header button.
  // Browsers require a user gesture, and this is the natural moment
  // because the user is actively starting work that will run async.
  const openModal = () => {
    if (
      typeof Notification !== 'undefined'
      && Notification.permission === 'default'
    ) {
      try {
        Notification.requestPermission();
      } catch {
        // Older browsers throw on the sync call form; that's fine.
      }
    }
    setResumeIntent(null);
    setModalOpen(true);
  };

  // Same query as the uploads table, so it costs no extra request. A site
  // that no longer exists (an old link) is not preset.
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId!),
    enabled: projectId !== undefined,
  });
  useOpenPanelFromLink(BULK_UPLOAD_SITE_PARAM, searchParams, setSearchParams, !!sites, (siteId) => {
    if (sites!.some((s) => s.id === siteId)) setPresetSiteId(siteId);
    openModal();
  });

  const handleResume = useCallback((job: BulkUploadJob) => {
    setResumeIntent(job);
    setModalOpen(true);
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold mb-0">{t('bulkUpload.page.title', 'Bulk upload')}</h1>
          <p className="text-sm text-gray-600 mt-1">{t('bulkUpload.page.caption', 'Upload photos from SD cards and follow their analysis')}</p>
        </div>
        <Button onClick={openModal} className="shrink-0 self-start sm:self-auto">
          <Plus className="h-4 w-4 mr-2" />
          {t('bulkUpload.page.upload', 'Bulk upload')}
        </Button>
      </div>

      {blocked !== null && waiting[0] && (
        <Callout
          variant="error"
          action={<Button size="sm" variant="outline" onClick={continueLine}>{t('bulkUpload.blocked.continue', 'Continue')}</Button>}
        >
          {t('bulkUpload.blocked.text', '{{folder}} could not start. {{reason}} The uploads after it wait until you click Continue.', {
            folder: queuedSummary(waiting[0]).folder,
            reason: blocked.replace(/\.?$/, '.'),
          })}
        </Callout>
      )}

      <UploadsTable
        projectId={projectId!}
        jobs={jobs}
        onResume={handleResume}
        onStop={(job) => setConfirm({ kind: 'stop', job })}
        onDeleteImages={(job) => setConfirm({ kind: 'delete-images', job })}
      />

      <BulkUploadModal
        open={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setResumeIntent(null);
          setPresetSiteId(null);
        }}
        projectId={projectId!}
        resumableJobs={(jobs ?? []).filter((j) => j.status === 'uploading' && !inLine.has(j.uuid))}
        initialResumeJob={resumeIntent}
        initialSiteId={presetSiteId}
      />

      <ConfirmDialog
        open={confirm !== null}
        onClose={closeConfirm}
        onConfirm={handleConfirm}
        variant="destructive"
        // Deleting images has no way back; stopping an upload keeps what was analysed.
        focusCancel={confirm?.kind === 'delete-images'}
        title={confirm?.kind === 'delete-images'
          ? t('bulkUpload.deletePhotos.title', 'Delete imported photos?')
          : t('bulkUpload.stop.title', 'Stop this upload?')}
        confirmLabel={confirm?.kind === 'delete-images'
          ? t('bulkUpload.panel.deletePhotos', 'Delete photos')
          : t('bulkUpload.panel.stop', 'Stop')}
        body={
          confirm?.kind === 'delete-images' ? (
            t('bulkUpload.deletePhotos.body', 'This permanently deletes the photos this upload added, with their detections and stored files. The upload stays in the list.')
          ) : (
            <>
              {t('bulkUpload.stop.body', 'Photos already analysed stay in the project. The remaining photos are skipped.')}
              {confirm && confirm.job.processed_files > 0 && (
                <label className="mt-3 flex items-center gap-2 text-foreground">
                  <input
                    type="checkbox"
                    checked={alsoDelete}
                    onChange={(e) => setAlsoDelete(e.target.checked)}
                  />
                  {t('bulkUpload.stop.alsoDelete', {
                    count: confirm.job.processed_files,
                    shown: formatNumber(confirm.job.processed_files),
                    defaultValue_one: 'Also delete the {{shown}} photo already imported',
                    defaultValue_other: 'Also delete the {{shown}} photos already imported',
                  })}
                </label>
              )}
            </>
          )
        }
      />
    </div>
  );
};

// ----- Modal -----

// The modal only owns SETUP: pick a folder, scan EXIF, review and
// pick a camera. Once the user clicks Upload, the active session is
// handed to bulkUploadStore which runs the per-file POST loop in the
// background and the modal closes. The live progress is shown on
// the job row, same place as processing progress, so the user has
// one consistent surface for everything that is in flight.
type Step = 'pick' | 'scan' | 'review';

interface ScannedFolder {
  folderName: string;
  files: File[];
  entries: ScanEntry[];
}

/**
 * Decide whether a freshly-scanned folder looks like the one a
 * resumable job was originally uploaded from. Stricter than needed
 * would lock users out on innocent edits; looser than needed would
 * stream the wrong files into the existing job. The minimal-but-safe
 * check is: same valid count and same first/last EXIF datetime.
 */
function manifestsLookCompatible(job: BulkUploadJob, entries: ScanEntry[]): boolean {
  const jobManifest = job.manifest;
  if (!jobManifest) return false;
  const validCount = entries.filter((e) => e.status === 'valid').length;
  if (validCount !== jobManifest.valid_count) return false;
  const validSorted = entries
    .filter((e) => e.status === 'valid' && e.captured_at)
    .map((e) => e.captured_at!)
    .sort();
  const newStart = validSorted[0] ?? null;
  const newEnd = validSorted[validSorted.length - 1] ?? null;
  return (
    newStart === jobManifest.date_range.start
    && newEnd === jobManifest.date_range.end
  );
}

interface UploadContext {
  // Exactly one of device_id (Mode A, profile-matched camera) or site_id
  // (Mode B, a chosen site). With a site, camera is the camera chosen for
  // it; without one the photos have no camera.
  device_id?: string;
  site_id?: number;
  camera?: Camera;
  folder_name: string;
  manifest: BulkUploadManifest;
  // Paths of the files the server found already in the project. The
  // upload leaves them out.
  excluded_paths: string[];
  // The scan with the camera clock correction applied, and the correction
  // itself. Every captured_at above is in corrected time too.
  entries: ScanEntry[];
  time_offset_seconds: number;
}

const BulkUploadModal: React.FC<{
  open: boolean;
  onClose: () => void;
  projectId: number;
  resumableJobs: BulkUploadJob[];
  // Pre-populated when the user clicked Resume on a paused row.
  // Skips the banner-choose-which-job step and drops the user
  // straight at the folder picker for that job.
  initialResumeJob?: BulkUploadJob | null;
  // The site of the site panel the user came from, for the review step.
  initialSiteId: number | null;
}> = ({ open, onClose, projectId, resumableJobs, initialResumeJob, initialSiteId }) => {
  const { t } = useTranslation();
  const toast = useToast();

  const [step, setStep] = useState<Step>('pick');
  const [scanned, setScanned] = useState<ScannedFolder | null>(null);
  const [scanProgress, setScanProgress] = useState<{ done: number; total: number } | null>(null);
  // Set when the user clicks Resume on a banner row. Resuming skips
  // the review step and goes straight from scan to handing the
  // session over to bulkUploadStore.
  const [resumeJob, setResumeJob] = useState<BulkUploadJob | null>(null);

  // Reset everything when the modal opens. If initialResumeJob is
  // set, start the modal already in resume mode for that job so the
  // user does not have to click Resume on a banner again.
  useEffect(() => {
    if (!open) return;
    setStep('pick');
    setScanned(null);
    setScanProgress(null);
    setResumeJob(initialResumeJob ?? null);
  }, [open, initialResumeJob]);

  const beginNew = useBulkUploadStore((s) => s.beginNew);
  const beginResume = useBulkUploadStore((s) => s.beginResume);

  const closeModal = () => {
    onClose();
  };

  // Shown when the folder waits behind another upload in this tab's line.
  const sayQueued = (waits: boolean) => {
    if (waits) toast.success(t('bulkUpload.modal.queued', 'Added to the upload line'));
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) closeModal();
      }}
    >
      <DialogContent
        onClose={closeModal}
        className="max-w-2xl"
      >
        <DialogHeader>
          <DialogTitle>
            {step === 'pick' && t('bulkUpload.modal.titlePick', 'New bulk upload')}
            {step === 'scan' && t('bulkUpload.modal.titleScan', 'Scanning folder')}
            {step === 'review' && t('bulkUpload.modal.titleReview', 'Review upload')}
          </DialogTitle>
          <DialogDescription>
            {step === 'pick' && t(
              'bulkUpload.modal.captionPick',
              'One camera and one site per upload. Up to {{max}} photos per upload.',
              { max: formatNumber(MAX_FILES_PER_JOB) },
            )}
            {step === 'scan' && t('bulkUpload.modal.captionScan', 'Reading the date and camera details from every photo.')}
            {step === 'review' && t('bulkUpload.modal.captionReview', 'Check the details and start uploading.')}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 mt-2">
          {step === 'pick' && (
            <PickStep
              resumableJobs={resumableJobs}
              resumeJob={resumeJob}
              onResumePick={(job) => setResumeJob(job)}
              onCancel={closeModal}
              onFolder={(folderName, files) => {
                setScanned({ folderName, files, entries: [] });
                setScanProgress({ done: 0, total: files.length });
                setStep('scan');
              }}
            />
          )}

          {step === 'scan' && scanned && (
            <ScanStep
              files={scanned.files}
              progress={scanProgress}
              onProgress={setScanProgress}
              onCancel={closeModal}
              onDone={(entries) => {
                setScanned({ ...scanned, entries });
                if (resumeJob) {
                  // The job's manifest is in corrected time, so the fresh
                  // scan gets the job's correction before the comparison.
                  const corrected = shiftEntries(entries, resumeJob.time_offset_seconds);
                  if (!manifestsLookCompatible(resumeJob, corrected)) {
                    toast.error(
                      t('bulkUpload.modal.wrongFolder', 'This folder does not match the upload you are resuming. Pick the original folder, or cancel and start a new upload.'),
                    );
                    setStep('pick');
                    return;
                  }
                  // Hand off to the store and close. Progress shows
                  // on the row from here on.
                  sayQueued(beginResume({
                    projectId,
                    resumeJob,
                    files: scanned.files,
                    entries: corrected,
                    onError: (msg) => toast.error(msg),
                    onSuccess: () => toast.success(t('bulkUpload.modal.started', '{{folder}}, processing started', { folder: resumeJob.original_filename })),
                  }));
                  closeModal();
                } else {
                  setStep('review');
                }
              }}
            />
          )}

          {step === 'review' && scanned && (
            <ReviewStep
              projectId={projectId}
              folderName={scanned.folderName}
              files={scanned.files}
              entries={scanned.entries}
              initialSiteId={initialSiteId}
              onBack={() => setStep('pick')}
              onCancel={closeModal}
              onConfirm={(ctx) => {
                sayQueued(beginNew({
                  projectId,
                  folderName: ctx.folder_name,
                  deviceId: ctx.device_id,
                  siteId: ctx.site_id,
                  camera: ctx.camera,
                  manifest: ctx.manifest,
                  excludedPaths: ctx.excluded_paths,
                  timeOffsetSeconds: ctx.time_offset_seconds,
                  files: scanned.files,
                  entries: ctx.entries,
                  onError: (msg) => toast.error(msg),
                  onSuccess: () => toast.success(t('bulkUpload.modal.started', '{{folder}}, processing started', { folder: ctx.folder_name })),
                }));
                closeModal();
              }}
            />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
};

// ----- PickStep -----

const PickStep: React.FC<{
  resumableJobs: BulkUploadJob[];
  resumeJob: BulkUploadJob | null;
  onResumePick: (job: BulkUploadJob | null) => void;
  onCancel: () => void;
  onFolder: (folderName: string, files: File[]) => void;
}> = ({ resumableJobs, resumeJob, onResumePick, onCancel, onFolder }) => {
  const { t } = useTranslation();
  const toast = useToast();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [pending, setPending] = useState(false);

  const accept = useCallback(
    (files: File[], folderName: string) => {
      const images = files.filter((f) =>
        /\.jpe?g$/i.test(f.name)
      );
      if (images.length === 0) {
        toast.error(t('bulkUpload.pick.noPhotos', 'No JPEG photos found in the folder'));
        return;
      }
      if (images.length > MAX_FILES_PER_JOB) {
        toast.error(
          t('bulkUpload.pick.tooMany', 'Folder has {{shown}} images, the cap is {{max}}. Split into smaller batches.', {
            shown: formatNumber(images.length),
            max: formatNumber(MAX_FILES_PER_JOB),
          }),
        );
        return;
      }
      const oversize = images.find((f) => f.size > MAX_FILE_SIZE_BYTES);
      if (oversize) {
        toast.error(
          t('bulkUpload.pick.tooLarge', '{{name}} is larger than the {{max}} MB per-file cap', {
            name: oversize.name,
            max: MAX_FILE_SIZE_BYTES / (1024 * 1024),
          }),
        );
        return;
      }
      // The folder's name is stored with the upload, so it is not translated.
      onFolder(folderName || 'folder', images);
    },
    [onFolder, toast, t],
  );

  const onDrop = useCallback(
    async (event: React.DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setDragOver(false);
      setPending(true);
      try {
        // Read every dropped item before the first await. The browser keeps
        // the items readable only while the drop event runs, so after one
        // await the rest give nothing, and of several dropped folders only
        // the first went up.
        // webkitGetAsEntry is the right cross-browser path for drag-dropped
        // folders. The user can drag the SD-card folders straight into the
        // modal and we walk them recursively.
        const dropped = Array.from(event.dataTransfer.items).map((item) => ({
          entry: ((item as any).webkitGetAsEntry?.() ?? null) as
            | (FileSystemDirectoryEntry | FileSystemFileEntry)
            | null,
          file: item.getAsFile(),
        }));
        const collected: File[] = [];
        const folderNames: string[] = [];
        for (const { entry, file } of dropped) {
          if (!entry) {
            if (file) collected.push(file);
          } else if (entry.isDirectory) {
            folderNames.push(entry.name);
            await readDirectoryEntries(entry as FileSystemDirectoryEntry, collected);
          } else {
            const entryFile = await getFileFromEntry(entry as FileSystemFileEntry);
            if (entryFile) collected.push(entryFile);
          }
        }
        accept(collected, folderNames.join(', ') || 'folder');
      } finally {
        setPending(false);
      }
    },
    [accept],
  );

  const onPickerChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(event.target.files || []);
      if (files.length === 0) return;
      // webkitRelativePath looks like "FolderName/IMG_0001.JPG", so the
      // top-level directory name is the first segment.
      const first = (files[0] as File & { webkitRelativePath?: string }).webkitRelativePath;
      const folderName = first ? first.split('/')[0] : 'folder';
      accept(files, folderName);
    },
    [accept],
  );

  return (
    <>
      {resumeJob ? (
        <div className="border rounded-md p-3 bg-primary/5 text-sm flex items-center justify-between gap-3">
          <div>
            <Trans
              i18nKey="bulkUpload.pick.resuming"
              defaults="Resuming upload {{number}}. Pick the folder <folder/> again to continue."
              values={{ number: resumeJob.number }}
              components={{ folder: <span className="font-medium">{resumeJob.original_filename}</span> }}
            />
          </div>
          <button
            type="button"
            className="text-xs text-muted-foreground hover:text-foreground"
            onClick={() => onResumePick(null)}
          >
            {t('bulkUpload.pick.cancelResume', 'Cancel resume')}
          </button>
        </div>
      ) : (
        resumableJobs.length > 0 && (
          <div className="border rounded-md p-3 bg-muted/30 space-y-2">
            <div className="text-sm font-medium">
              {t('bulkUpload.pick.unfinished', {
                count: resumableJobs.length,
                defaultValue_one: 'Unfinished upload',
                defaultValue_other: 'Unfinished uploads',
              })}
            </div>
            <div className="space-y-1">
              {resumableJobs.map((job) => (
                <div
                  key={job.uuid}
                  className="flex items-center justify-between gap-2 text-sm"
                >
                  <div className="truncate">
                    {job.camera_name ? (
                      <Trans
                        i18nKey="bulkUpload.pick.unfinishedCamera"
                        count={job.total_files}
                        values={{ shown: formatNumber(job.total_files) }}
                        tOptions={{
                          defaultValue_one: '<folder/><muted>, {{shown}} photo, for <camera/></muted>',
                          defaultValue_other: '<folder/><muted>, {{shown}} photos, for <camera/></muted>',
                        }}
                        components={{
                          folder: <span className="font-medium">{job.original_filename}</span>,
                          muted: <span className="text-muted-foreground" />,
                          camera: <span>{job.camera_name}</span>,
                        }}
                      />
                    ) : (
                      <Trans
                        i18nKey="bulkUpload.pick.unfinishedFolder"
                        count={job.total_files}
                        values={{ shown: formatNumber(job.total_files) }}
                        tOptions={{
                          defaultValue_one: '<folder/><muted>, {{shown}} photo</muted>',
                          defaultValue_other: '<folder/><muted>, {{shown}} photos</muted>',
                        }}
                        components={{
                          folder: <span className="font-medium">{job.original_filename}</span>,
                          muted: <span className="text-muted-foreground" />,
                        }}
                      />
                    )}
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => onResumePick(job)}
                  >
                    <RotateCw className="h-3.5 w-3.5 mr-1" />
                    {t('bulkUpload.panel.resume', 'Resume')}
                  </Button>
                </div>
              ))}
            </div>
          </div>
        )
      )}

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => fileInputRef.current?.click()}
        className={`flex flex-col items-center justify-center gap-2 px-4 py-10 border-2 border-dashed rounded-md cursor-pointer transition-colors ${
          dragOver
            ? 'border-primary bg-primary/5'
            : 'border-input hover:border-primary/50'
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          // webkitdirectory triggers the native folder picker in Chromium
          // and WebKit. Firefox falls back to a multi-select picker that
          // also works for our scan code.
          {...({ webkitdirectory: '', directory: '' } as any)}
          multiple
          accept="image/jpeg"
          className="hidden"
          onChange={onPickerChange}
        />
        <FolderOpen className="h-8 w-8 text-muted-foreground" />
        {pending ? (
          <div className="text-sm text-muted-foreground flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin" />
            {t('bulkUpload.pick.reading', 'Reading folder')}
          </div>
        ) : (
          <div className="text-sm text-muted-foreground text-center">
            {resumeJob
              ? t('bulkUpload.pick.dropOriginal', 'Drop the original SD-card folder here, or click to pick.')
              : t('bulkUpload.pick.drop', 'Drop the SD-card folder here, or click to pick.')}
          </div>
        )}
      </div>

      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="outline" onClick={onCancel}>
          {t('common.cancel', 'Cancel')}
        </Button>
      </div>
    </>
  );
};

async function readDirectoryEntries(
  dir: FileSystemDirectoryEntry,
  out: File[],
): Promise<void> {
  const reader = dir.createReader();
  // readEntries returns batches; loop until empty.
  const batches: FileSystemEntry[][] = [];
  while (true) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => {
      reader.readEntries(resolve, reject);
    });
    if (batch.length === 0) break;
    batches.push(batch);
  }
  for (const batch of batches) {
    for (const entry of batch) {
      if (entry.isDirectory) {
        await readDirectoryEntries(entry as FileSystemDirectoryEntry, out);
      } else {
        const file = await getFileFromEntry(entry as FileSystemFileEntry);
        if (file) out.push(file);
      }
    }
  }
}

function getFileFromEntry(entry: FileSystemFileEntry): Promise<File | null> {
  return new Promise((resolve) => {
    entry.file((file) => {
      // fullPath is "/FolderName/sub/IMG_0001.JPG", the same shape a picked
      // folder gives in webkitRelativePath.
      droppedPaths.set(file, entry.fullPath.replace(/^\//, ''));
      resolve(file);
    }, () => resolve(null));
  });
}

// Paths of dropped files. A file read from a dropped folder has no
// webkitRelativePath, and without its path two files with the same name in
// different subfolders could not be told apart.
const droppedPaths = new WeakMap<File, string>();

// The file's path in the picked or dropped folder, unique per file.
function relativePathOf(file: File): string {
  return droppedPaths.get(file) || file.webkitRelativePath || file.name;
}

// ----- ScanStep -----

const ScanStep: React.FC<{
  files: File[];
  progress: { done: number; total: number } | null;
  onProgress: (p: { done: number; total: number }) => void;
  onCancel: () => void;
  onDone: (entries: ScanEntry[]) => void;
}> = ({ files, progress, onProgress, onCancel, onDone }) => {
  const { t } = useTranslation();
  // One worker per folder. The parent's inline onDone/onProgress callbacks
  // change reference on every progress-driven re-render, so if we depended
  // on them the useEffect would terminate the running worker and restart
  // from index 0 every 25 files. The refs let the latest callback fire
  // without retriggering the effect. In development StrictMode runs the
  // effect twice; the cleanup stops the first worker, the second run starts
  // a new one.
  const onProgressRef = useRef(onProgress);
  const onDoneRef = useRef(onDone);
  onProgressRef.current = onProgress;
  onDoneRef.current = onDone;

  useEffect(() => {
    const worker = new Worker(
      new URL('../../workers/bulkScanWorker.ts', import.meta.url),
      { type: 'module' },
    );
    worker.onmessage = (event: MessageEvent<ScanResult>) => {
      const msg = event.data;
      if (msg.type === 'progress') {
        onProgressRef.current({ done: msg.done, total: msg.total });
      } else if (msg.type === 'done') {
        onDoneRef.current(msg.entries);
        worker.terminate();
      }
    };
    worker.postMessage({ files, paths: files.map(relativePathOf) });
    return () => {
      worker.terminate();
    };
  }, [files]);

  const percent = progress && progress.total > 0
    ? Math.min(100, Math.round((progress.done / progress.total) * 100))
    : 0;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 py-3">
        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground shrink-0" />
        <span className="text-sm text-muted-foreground">
          {progress
            ? t('bulkUpload.scan.progress', 'Reading EXIF, {{done}} of {{total}} done.', {
                done: formatNumber(progress.done),
                total: formatNumber(progress.total),
              })
            : t('bulkUpload.scan.starting', 'Starting...')}
        </span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-secondary overflow-hidden">
        <div
          className="h-full bg-primary transition-all"
          style={{ width: `${percent}%` }}
        />
      </div>
      <div className="flex justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          {t('common.cancel', 'Cancel')}
        </Button>
      </div>
    </div>
  );
};

// ----- ReviewStep -----

const ReviewStep: React.FC<{
  projectId: number;
  folderName: string;
  files: File[];
  entries: ScanEntry[];
  // The start value of the site field. A camera the app knows ignores it,
  // because its photos follow the camera.
  initialSiteId: number | null;
  onBack: () => void;
  onCancel: () => void;
  onConfirm: (ctx: UploadContext) => void;
}> = ({ projectId, folderName, entries: rawEntries, files, initialSiteId, onBack, onCancel, onConfirm }) => {
  const { t } = useTranslation();
  const toast = useToast();
  const [siteId, setSiteId] = useState<string>(initialSiteId === null ? '' : String(initialSiteId));
  const [camera, setCamera] = useState<Camera | null>(null);
  const [timeOffset, setTimeOffset] = useState(0);
  const [showClockOffset, setShowClockOffset] = useState(false);

  // Photos for the clock dialog, in time order, with their raw camera time.
  const clockSamples = useMemo(
    () =>
      rawEntries
        .filter((e) => e.status === 'valid' && e.captured_at)
        .sort((a, b) => (a.captured_at! < b.captured_at! ? -1 : 1))
        .map((e) => ({ file: files[e.index], captured_at: e.captured_at! })),
    [rawEntries, files],
  );

  // Folders that hold photos, from the paths, so dropping three folders and
  // dropping their parent give the same number.
  const folderCount = useMemo(
    () => new Set(rawEntries.map((e) => e.relative_path.replace(/[^/]*$/, ''))).size,
    [rawEntries],
  );

  // Everything below reads the corrected times: the date range, the Mode B
  // deployment dates in the manifest, the duplicate pre-check and the skip
  // list. One shift in one place, so they cannot disagree.
  const entries = useMemo(() => shiftEntries(rawEntries, timeOffset), [rawEntries, timeOffset]);

  // Compute manifest from the local scan. Same shape the server used
  // to write itself, so all the downstream UI keeps working.
  const manifest: BulkUploadManifest = useMemo(() => {
    const byStatus: Record<string, number> = {};
    let minDt: string | null = null;
    let maxDt: string | null = null;
    for (const e of entries) {
      byStatus[e.status] = (byStatus[e.status] ?? 0) + 1;
      if (e.captured_at) {
        if (!minDt || e.captured_at < minDt) minDt = e.captured_at;
        if (!maxDt || e.captured_at > maxDt) maxDt = e.captured_at;
      }
    }
    return {
      total_entries: entries.length,
      valid_count: byStatus.valid ?? 0,
      by_status: byStatus,
      date_range: { start: minDt, end: maxDt },
    };
  }, [entries]);

  // Pre-flight: run the same camera-profile hunt as live ingestion on a sample
  // of the scanned EXIF, to decide the mode before any byte is uploaded.
  const profileSample = useMemo(() => {
    const n = entries.length;
    if (n === 0) return [] as ScanProfileEntry[];
    const size = Math.min(200, n);
    const out: ScanProfileEntry[] = [];
    for (let i = 0; i < size; i++) {
      const idx = Math.floor((i * (n - 1)) / Math.max(1, size - 1));
      const e = entries[idx];
      out.push({ make: e.make, model: e.model, serial: e.serial, filename: e.name });
    }
    return out;
  }, [entries]);

  // Both pre-flight answers change with every upload (a new camera, new
  // images), so never reuse one from the cache. The app default keeps
  // answers for five minutes, which made a second upload of the same folder
  // send everything again.
  const {
    data: profile,
    isLoading: profileLoading,
    isError: profileFailed,
    refetch: retryProfile,
  } = useQuery({
    queryKey: ['bulk-scan-profile', projectId, folderName, entries.length],
    queryFn: () => bulkUploadApi.scanProfile(projectId, profileSample),
    enabled: entries.length > 0,
    ...ALWAYS_FRESH,
    throwOnError: false, // shows its own error, and the work so far stays
  });

  // Which files are already in the project, decided by the server. Runs for
  // a registered camera (profile mode) or, once a site is picked, for the
  // camera chosen with it, else for the photos without a camera at that
  // site. A camera that does not exist yet has no images, so there is
  // nothing to ask.
  const duplicateTarget: DuplicateTarget | null =
    profile?.mode === 'profile'
      ? (profile.camera_registered && profile.camera_id ? { camera_id: profile.camera_id } : null)
      : camera ? { camera_id: camera.id } : (siteId ? { site_id: Number(siteId) } : null);
  const {
    data: skipPaths,
    isError: duplicatesFailed,
    refetch: retryDuplicates,
  } = useQuery({
    queryKey: ['bulk-check-duplicates', projectId, duplicateTarget, entries],
    queryFn: () => bulkUploadApi.checkDuplicates(projectId, duplicateTarget!, entries),
    enabled: duplicateTarget !== null,
    ...ALWAYS_FRESH,
    throwOnError: false, // shows its own error, and the work so far stays
  });
  // No upload without the server's answer, also when the check failed.
  // Uploading everything instead would bring the 4G doubles back.
  const duplicatesKnown = duplicateTarget === null || skipPaths !== undefined;
  const excludedPaths = duplicateTarget ? (skipPaths ?? []) : [];
  const duplicateCount = excludedPaths.length;

  const rawValidCount = manifest.by_status.valid ?? 0;
  // Files the scan leaves out. Said out loud, so a slow card reader cannot
  // silently drop part of a folder.
  const unreadableCount = manifest.by_status.corrupt ?? 0;
  const undatedCount = manifest.by_status.missing_exif_datetime ?? 0;
  const validCount = Math.max(0, rawValidCount - duplicateCount);
  // Photos of a recognised camera without a location of their own. They are
  // kept and follow the camera's deployments; this only says so in advance.
  const noLocationCount = useMemo(() => {
    if (profile?.mode !== 'profile') return 0;
    const excluded = new Set(excludedPaths);
    return entries.filter(
      (e) => e.status === 'valid' && !e.has_gps && !excluded.has(e.relative_path),
    ).length;
  }, [entries, excludedPaths, profile]);

  // Thumbnail strip: a few sample images so the user can confirm they picked
  // the right folder before uploading. Spread evenly so it is not all from one
  // moment. Render the File objects via createObjectURL.
  const thumbnails = useMemo(() => {
    const validEntries = entries
      .filter((e) => e.status === 'valid' && e.captured_at)
      .sort((a, b) => (a.captured_at! < b.captured_at! ? -1 : 1));
    if (validEntries.length === 0) return [];
    const sampleSize = Math.min(8, validEntries.length);
    const picks: ScanEntry[] = [];
    for (let i = 0; i < sampleSize; i++) {
      const idx = Math.floor((i * (validEntries.length - 1)) / Math.max(1, sampleSize - 1));
      picks.push(validEntries[idx]);
    }
    return picks.map((entry) => ({
      entry,
      url: URL.createObjectURL(files[entry.index]),
    }));
  }, [entries, files]);

  // Revoke thumbnail URLs when the review step unmounts so we don't
  // leak memory across modal opens.
  useEffect(() => {
    return () => {
      for (const thumbnail of thumbnails) URL.revokeObjectURL(thumbnail.url);
    };
  }, [thumbnails]);

  const handleConfirm = () => {
    if (validCount === 0) {
      toast.error(t('bulkUpload.review.nothingToUpload', 'No photos can be uploaded from this folder'));
      return;
    }
    // Mode A: the profile-matched camera (auto-created server-side if new).
    // Site and deployment are resolved per image from GPS, like a live upload.
    if (profile?.mode === 'profile' && profile.device_id) {
      onConfirm({
        device_id: profile.device_id,
        folder_name: folderName,
        manifest,
        excluded_paths: excludedPaths,
        entries,
        time_offset_seconds: timeOffset,
      });
      return;
    }
    // Mode B: no profile, so the whole batch is pinned to the chosen site.
    if (!siteId) {
      toast.error(t('bulkUpload.review.pickSite', 'Pick a site before uploading'));
      return;
    }
    onConfirm({
      site_id: Number(siteId),
      camera: camera ?? undefined,
      folder_name: folderName,
      manifest,
      excluded_paths: excludedPaths,
      entries,
      time_offset_seconds: timeOffset,
    });
  };

  return (
    <div className="space-y-4">
      <div className="border rounded-md p-3 space-y-2 bg-muted/30">
        <div className="text-sm">
          {/* A list of facts, each its own text because each has its own plural */}
          {folderCount > 1 ? (
            <Trans
              i18nKey="bulkUpload.review.inFolders"
              count={manifest.total_entries}
              values={{ shown: formatNumber(manifest.total_entries), folders: formatNumber(folderCount) }}
              tOptions={{
                defaultValue_one: '<bold>{{shown}}</bold> photo in {{folders}} folders',
                defaultValue_other: '<bold>{{shown}}</bold> photos in {{folders}} folders',
              }}
              components={{ bold: <span className="font-medium" /> }}
            />
          ) : (
            <Trans
              i18nKey="bulkUpload.review.inFolder"
              count={manifest.total_entries}
              values={{ shown: formatNumber(manifest.total_entries) }}
              tOptions={{
                defaultValue_one: '<bold>{{shown}}</bold> photo in the folder',
                defaultValue_other: '<bold>{{shown}}</bold> photos in the folder',
              }}
              components={{ bold: <span className="font-medium" /> }}
            />
          )}
          {', '}
          <Trans
            i18nKey="bulkUpload.review.ready"
            count={validCount}
            values={{ shown: formatNumber(validCount) }}
            tOptions={{
              defaultValue_one: '<bold>{{shown}}</bold> ready to process',
              defaultValue_other: '<bold>{{shown}}</bold> ready to process',
            }}
            components={{ bold: <span className="font-medium" /> }}
          />
          {duplicateCount > 0 && (
            <>
              {', '}
              <Trans
                i18nKey="bulkUpload.review.alreadyInProject"
                count={duplicateCount}
                values={{ shown: formatNumber(duplicateCount) }}
                tOptions={{
                  defaultValue_one: '<bold>{{shown}}</bold> already in the project',
                  defaultValue_other: '<bold>{{shown}}</bold> already in the project',
                }}
                components={{ bold: <span className="font-medium" /> }}
              />
            </>
          )}
        </div>
        {manifest.date_range.start && (
          <div className="text-xs text-muted-foreground">
            {timeOffset === 0
              ? t('bulkUpload.review.dateRange', 'Date range, {{range}}.', {
                  range: formatDateRange(manifest.date_range.start, manifest.date_range.end),
                })
              : t('bulkUpload.review.dateRangeCorrected', 'Date range, {{range}}, corrected by {{offset}}.', {
                  range: formatDateRange(manifest.date_range.start, manifest.date_range.end),
                  offset: formatOffset(timeOffset),
                })}
            {clockSamples.length > 0 && (
              <>
                {' '}
                <button
                  type="button"
                  onClick={() => setShowClockOffset(true)}
                  className="text-primary underline underline-offset-2 hover:text-primary/80"
                >
                  {timeOffset === 0
                    ? t('bulkUpload.review.wrongDates', 'Wrong dates? Correct the camera clock')
                    : t('bulkUpload.review.changeCorrection', 'Change the correction')}
                </button>
              </>
            )}
          </div>
        )}
        <ClockOffsetDialog
          open={showClockOffset}
          onClose={() => setShowClockOffset(false)}
          samples={clockSamples}
          currentOffsetSeconds={timeOffset}
          onApply={setTimeOffset}
        />
      </div>

      {thumbnails.length > 0 && (
        <div className="space-y-1">
          <div className="text-xs text-muted-foreground">{t('bulkUpload.review.thumbnails', 'Quick check you picked the right folder.')}</div>
          <div className="flex gap-1.5 overflow-x-auto">
            {thumbnails.map((thumbnail) => (
              <img
                key={thumbnail.entry.index}
                src={thumbnail.url}
                alt=""
                className="h-16 w-16 object-cover rounded border border-input shrink-0"
              />
            ))}
          </div>
        </div>
      )}

      {profileLoading ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t('bulkUpload.review.checkingCamera', 'Checking which camera these photos came from')}
        </div>
      ) : profileFailed ? (
        // Never fall through to choosing a site by hand: the photos of a
        // known camera would go to the wrong place.
        <Callout variant="error">
          <span className="font-medium">{t('bulkUpload.review.cameraCheckFailed', 'Could not check which camera these photos came from.')}</span>
          {' '}
          <button
            type="button"
            onClick={() => retryProfile()}
            className="underline underline-offset-2"
          >
            {t('common.tryAgain', 'Try again')}
          </button>
        </Callout>
      ) : profile?.multiple_cameras ? (
        <Callout variant="warning">
          <Trans
            i18nKey="bulkUpload.review.multipleCameras"
            defaults="<bold>This folder holds more than one camera.</bold> Bulk upload handles one camera per folder. Split the photos per camera and upload each set separately."
            components={{ bold: <span className="font-medium" /> }}
          />
        </Callout>
      ) : profile?.mode === 'profile' ? (
        <Callout variant="info">
          <Trans
            i18nKey="bulkUpload.review.detectedCamera"
            defaults="Detected camera ID <camera/>."
            components={{ camera: <span className="font-medium">{profile.device_id}</span> }}
          />
          {!profile.camera_registered && (
            <> {t('bulkUpload.review.cameraAdded', 'This camera will be added to this project.')}</>
          )}
          {initialSiteId !== null && (
            <> {t('bulkUpload.review.followsCamera', 'These photos follow this camera, not the site you came from.')}</>
          )}
        </Callout>
      ) : (
        <>
          <SiteField
            projectId={projectId}
            value={siteId ? Number(siteId) : null}
            onChange={(id) => setSiteId(id === null ? '' : String(id))}
            caption={t('bulkUpload.review.siteCaption', 'The place they were taken. All photos in one upload must be from a single site and a single camera.')}
          />
          <CameraField
            projectId={projectId}
            value={camera}
            onChange={setCamera}
            caption={t('bulkUpload.review.cameraCaption', 'Optional. Only cameras with no live signal are listed.')}
          />
        </>
      )}

      {duplicatesFailed && (
        <Callout variant="error">
          <span className="font-medium">{t('bulkUpload.review.duplicateCheckFailed', 'Could not check which photos are already in the project.')}</span>
          {' '}
          <button
            type="button"
            onClick={() => retryDuplicates()}
            className="underline underline-offset-2"
          >
            {t('common.tryAgain', 'Try again')}
          </button>
        </Callout>
      )}

      {(unreadableCount > 0 || undatedCount > 0 || noLocationCount > 0) && (
        <Callout variant="warning">
          {unreadableCount > 0 && (
            <>
              <Trans
                i18nKey="bulkUpload.review.unreadable"
                count={unreadableCount}
                values={{ shown: formatNumber(unreadableCount) }}
                tOptions={{
                  defaultValue_one: '<bold>{{shown}} photo cannot be opened and will not be uploaded.</bold> Copy the folder to this computer and pick that copy. The browser cannot read files that are only online in OneDrive, iCloud or Google Drive, or that are on a network drive.',
                  defaultValue_other: '<bold>{{shown}} photos cannot be opened and will not be uploaded.</bold> Copy the folder to this computer and pick that copy. The browser cannot read files that are only online in OneDrive, iCloud or Google Drive, or that are on a network drive.',
                }}
                components={{ bold: <span className="font-medium" /> }}
              />
              {' '}
            </>
          )}
          {undatedCount > 0 && rawValidCount === 0 ? (
            // Nothing can go up, so say where the date comes from and what to
            // try. Copying through a chat app or cloud service often strips
            // the EXIF (issue #99).
            <>
              <Trans
                i18nKey="bulkUpload.review.noDates"
                defaults="<bold>None of these photos has a date, so there is nothing to upload.</bold> The date comes from the camera, which writes it into each photo. Copy the folder straight from the SD card, because sending photos through a chat app, a cloud service or a photo editor can remove it. If that does not help, <issues>open an issue on GitHub</issues> with a few photos."
                components={{
                  bold: <span className="font-medium" />,
                  issues: (
                    <a
                      href="https://github.com/PetervanLunteren/AddaxAI-Connect/issues"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2"
                    />
                  ),
                }}
              />
              {' '}
            </>
          ) : undatedCount > 0 && (
            <>
              <span className="font-medium">
                {t('bulkUpload.review.undated', {
                  count: undatedCount,
                  shown: formatNumber(undatedCount),
                  defaultValue_one: '{{shown}} photo has no date and will not be uploaded.',
                  defaultValue_other: '{{shown}} photos have no date and will not be uploaded.',
                })}
              </span>
              {' '}
            </>
          )}
          {noLocationCount > 0 && (
            <span className="font-medium">
              {t('bulkUpload.review.noLocation', {
                count: noLocationCount,
                shown: formatNumber(noLocationCount),
                defaultValue_one: '{{shown}} photo has no location. It gets the site the camera has on that day. If it has none, set the site on the camera afterwards.',
                defaultValue_other: '{{shown}} photos have no location. They get the site the camera has on those days. If it has none, set the site on the camera afterwards.',
              })}
            </span>
          )}
        </Callout>
      )}

      <Callout variant="warning">
        <Trans
          i18nKey="bulkUpload.review.keepOpen"
          defaults="<bold>Keep this tab open during the upload.</bold> Once the analysis starts, you can close it."
          components={{ bold: <span className="font-medium" /> }}
        />
      </Callout>

      <div className="flex flex-wrap justify-between gap-2 pt-2">
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={onBack}>
            {t('bulkUpload.review.back', 'Back')}
          </Button>
          <Button type="button" variant="outline" onClick={onCancel}>
            {t('common.cancel', 'Cancel')}
          </Button>
        </div>
        <Button
          type="button"
          disabled={
            validCount === 0
            || profileLoading
            || profileFailed
            || !duplicatesKnown
            || profile?.multiple_cameras
            || (profile?.mode !== 'profile' && !siteId)
          }
          onClick={handleConfirm}
        >
          <Upload className="h-4 w-4 mr-1" />
          {t('bulkUpload.review.upload', {
            count: validCount,
            shown: formatNumber(validCount),
            defaultValue_one: 'Upload {{shown}} photo',
            defaultValue_other: 'Upload {{shown}} photos',
          })}
        </Button>
      </div>

    </div>
  );
};
