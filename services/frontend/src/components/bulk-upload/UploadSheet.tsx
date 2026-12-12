/**
 * One upload, in a slide-out like a deployment's, a site's and a camera's.
 * It opens on a row of the bulk upload table and holds the whole upload,
 * top to bottom:
 * - its number, which people use to refer to it ("Upload 12");
 * - what can be done with it now, as buttons;
 * - everything the table shows, and more: status with its progress (time
 *   left, uploads ahead), when, site, photo days, photos,
 *   folder, camera, clock correction, who. An upload to a chosen site that
 *   named no camera reads "Not known";
 * - what came of it, one count per line (resultLines). The Log has the
 *   same per photo.
 *
 * A folder that waits in this tab's upload line has no job yet: it shows
 * what it has, and Remove. Stop, Delete photos and Resume open a dialog of
 * the page, so they close the panel first.
 */
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { CircleStop, FileDown, Images, RotateCw, Trash2, X, type LucideIcon } from 'lucide-react';

import { bulkUploadApi, type BulkUploadJob } from '../../api/bulkUpload';
import { apiErrorMessage } from '../../api/client';
import { useBulkUploadStore } from '../../lib/bulkUploadStore';
import { cn } from '../../lib/utils';
import { formatOffset } from '../../utils/clock-offset';
import { formatDateTime } from '../../utils/datetime';
import { downloadBlob } from '../../utils/download';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Callout';
import { cameraLabel } from '../deployments/format';
import { DetailRow } from '../ui/DetailRow';
import { Sheet, SheetBody, SheetContent, SheetHeader, SheetTitle } from '../ui/Sheet';
import { useToast } from '../ui/Toaster';
import { UploadStatusLabel } from './UploadStatusLabel';
import { DayText } from './DayText';
import { buildCurationHref, resultLines, type UploadRow } from './upload-rows';
import { formatNumber } from '../../utils/numbers';

interface Action {
  label: string;
  icon: LucideIcon;
  onClick: () => void;
  /** Red text, for an action that stops or removes something. */
  destructive?: boolean;
}

interface UploadSheetProps {
  projectId: number;
  row: UploadRow; // kept fresh by the table
  onClose: () => void;
  onResume: (job: BulkUploadJob) => void;
  onStop: (job: BulkUploadJob) => void;
  onDeleteImages: (job: BulkUploadJob) => void;
}

export const UploadSheet: React.FC<UploadSheetProps> = ({
  projectId, row, onClose, onResume, onStop, onDeleteImages,
}) => {
  const navigate = useNavigate();
  const toast = useToast();
  const removeWaiting = useBulkUploadStore((s) => s.removeWaiting);
  const { job } = row;
  // Paused: a job that is still uploading while this tab does not send it,
  // and that does not wait in the line.
  const paused = job !== null && job.status === 'uploading' && !row.live && row.queuedId === null;
  const lines = job ? resultLines(job) : [];

  const downloadLog = async (j: BulkUploadJob) => {
    try {
      const { blob, filename } = await bulkUploadApi.downloadLog(projectId, j.uuid);
      downloadBlob(blob, filename);
    } catch (err) {
      toast.error(`Log download failed, ${apiErrorMessage(err)}`);
    }
  };

  // Close the panel, then act: the action opens a dialog or leaves the page.
  const closeThen = (act: () => void) => () => {
    onClose();
    act();
  };

  // What an upload offers follows its status. Stop and Delete photos ask
  // first, on the page.
  const actions = ((): Action[] => {
    if (row.queuedId !== null || job === null) {
      const id = row.queuedId ?? row.key;
      return [{ label: 'Remove', icon: X, onClick: closeThen(() => removeWaiting(id)), destructive: true }];
    }
    const curationHref = buildCurationHref(projectId, job);
    const running = row.live || job.status === 'uploading' || job.status === 'processing';
    return [
      ...(paused ? [{ label: 'Resume', icon: RotateCw, onClick: closeThen(() => onResume(job)) }] : []),
      ...(curationHref
        ? [{ label: 'Review in curation', icon: Images, onClick: closeThen(() => navigate(curationHref)) }]
        : []),
      ...(!running ? [{ label: 'Log', icon: FileDown, onClick: () => downloadLog(job) }] : []),
      ...(running ? [{ label: 'Stop', icon: CircleStop, onClick: closeThen(() => onStop(job)), destructive: true }] : []),
      // The worker stamps process_started_at before it imports the first
      // photo. Without it the upload brought nothing in to delete.
      ...(job.status === 'cancelled' && job.process_started_at
        ? [{ label: 'Delete photos', icon: Trash2, onClick: closeThen(() => onDeleteImages(job)), destructive: true }]
        : []),
    ];
  })();

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent onClose={onClose}>
        <SheetHeader>
          <SheetTitle className="pr-8 break-words">
            {row.number !== null ? `Upload ${row.number}` : row.folder}
          </SheetTitle>
        </SheetHeader>

        <SheetBody className="space-y-6">
          {/* grid-cols-2 caps each button at half the width, as in the camera panel. */}
          <div>
            <p className="text-xs text-muted-foreground">Actions</p>
            <div className="mt-1 grid grid-cols-2 gap-2">
              {actions.map(({ label, icon: Icon, onClick, destructive }) => (
                <Button
                  key={label}
                  variant="outline"
                  onClick={onClick}
                  className={cn(destructive && 'text-destructive hover:text-destructive')}
                >
                  <Icon className="h-4 w-4 mr-2" />
                  {label}
                </Button>
              ))}
            </div>
          </div>

          {job?.status === 'failed' && job.error_message && <Callout variant="error">{job.error_message}</Callout>}
          {paused && <p className="text-sm">Resume to send the rest of the folder.</p>}

          <div className="rounded-lg border p-4 space-y-3 text-sm">
            <DetailRow label="Status"><UploadStatusLabel status={row.status} /></DetailRow>
            <DetailRow label="Progress">{row.status.detail}</DetailRow>
            <DetailRow label="Uploaded">{row.startedAt && formatDateTime(row.startedAt)}</DetailRow>
            <DetailRow label="Site">{row.site}</DetailRow>
            {/* Only when the photos are not (all) where the upload was pointed. */}
            <DetailRow label="Chosen at upload">{row.chosenSite !== row.site && row.chosenSite}</DetailRow>
            <DetailRow label="First photo"><DayText value={row.firstPhoto} /></DetailRow>
            <DetailRow label="Last photo"><DayText value={row.lastPhoto} /></DetailRow>
            <DetailRow label="Photos">{formatNumber(row.photos)}</DetailRow>
            <DetailRow label="Folder">{row.folder}</DetailRow>
            <DetailRow label="Camera">{cameraLabel(row.camera)}</DetailRow>
            <DetailRow label="Clock correction">
              {row.timeOffsetSeconds !== 0 && formatOffset(row.timeOffsetSeconds)}
            </DetailRow>
            <DetailRow label="By">{row.startedBy}</DetailRow>
          </div>

          {lines.length > 0 && (
            <div>
              <p className="text-xs text-muted-foreground">Result</p>
              <div className="mt-1 rounded-lg border p-4 space-y-3 text-sm">
                {lines.map(({ label, value }) => (
                  <DetailRow key={label} label={label}>{formatNumber(value)}</DetailRow>
                ))}
              </div>
            </div>
          )}
        </SheetBody>
      </SheetContent>
    </Sheet>
  );
};
