/**
 * One upload, in a slide-out like a deployment's, a site's and a camera's.
 * It opens on a row of the bulk upload table and shows, top to bottom:
 * - its number and its status, the same as in the table;
 * - what can be done with it now, as buttons;
 * - what came of it;
 * - the facts of the upload: folder, site, photos, their dates, a clock
 *   correction, when it was bulk uploaded and by whom. The camera only for
 *   an upload whose photos find their site by GPS: an upload to a chosen
 *   site has a made-up camera that means nothing to anyone.
 *
 * A folder that waits in this tab's upload line has no job yet: it shows
 * what it has, and Remove. Stop, Delete images and Resume open a dialog of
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
import { DetailRow } from '../ui/DetailRow';
import { Sheet, SheetBody, SheetContent, SheetHeader, SheetTitle } from '../ui/Sheet';
import { useToast } from '../ui/Toaster';
import { UploadStatusLabel } from './UploadStatusLabel';
import { buildCurationHref, formatDateRange, type UploadRow } from './upload-rows';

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

  // What an upload offers follows its status. Stop and Delete images ask
  // first, on the page.
  const actions = ((): Action[] => {
    if (row.queuedId !== null || job === null) {
      const id = row.queuedId ?? row.key;
      return [{ label: 'Remove', icon: X, onClick: closeThen(() => removeWaiting(id)), destructive: true }];
    }
    const curationHref = buildCurationHref(projectId, job);
    const paused = job.status === 'uploading' && !row.live;
    const running = row.live || job.status === 'uploading' || job.status === 'processing';
    return [
      ...(paused ? [{ label: 'Resume', icon: RotateCw, onClick: closeThen(() => onResume(job)) }] : []),
      ...(curationHref
        ? [{ label: 'Review in curation', icon: Images, onClick: closeThen(() => navigate(curationHref)) }]
        : []),
      ...(!running ? [{ label: 'Log', icon: FileDown, onClick: () => downloadLog(job) }] : []),
      ...(running ? [{ label: 'Stop', icon: CircleStop, onClick: closeThen(() => onStop(job)), destructive: true }] : []),
      ...(job.status === 'cancelled'
        ? [{ label: 'Delete images', icon: Trash2, onClick: closeThen(() => onDeleteImages(job)), destructive: true }]
        : []),
    ];
  })();

  const dates = row.dateRange && (row.dateRange.start || row.dateRange.end)
    ? formatDateRange(row.dateRange.start, row.dateRange.end)
    : null;

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent onClose={onClose}>
        <SheetHeader>
          <SheetTitle className="pr-8 break-words">{row.id !== null ? `Upload ${row.id}` : row.folder}</SheetTitle>
          <UploadStatusLabel status={row.status} />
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

          {job?.status === 'failed'
            ? <Callout variant="error">{row.result}</Callout>
            : row.result && <p className="text-sm">{row.result}</p>}

          <div className="rounded-lg border p-4 space-y-3 text-sm">
            <DetailRow label="Folder">{row.folder}</DetailRow>
            <DetailRow label="Site">{row.site}</DetailRow>
            <DetailRow label="Camera">{row.siteId === null && row.camera}</DetailRow>
            <DetailRow label="Photos">{row.photos.toLocaleString()}</DetailRow>
            <DetailRow label="Photo dates">{dates}</DetailRow>
            <DetailRow label="Clock correction">
              {row.timeOffsetSeconds !== 0 && formatOffset(row.timeOffsetSeconds)}
            </DetailRow>
            <DetailRow label="Bulk uploaded">{row.startedAt && formatDateTime(row.startedAt)}</DetailRow>
            <DetailRow label="By">{row.startedBy}</DetailRow>
          </div>
        </SheetBody>
      </SheetContent>
    </Sheet>
  );
};
