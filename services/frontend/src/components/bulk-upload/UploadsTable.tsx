/**
 * The uploads of a project as a table, with a filter bar, like Deployments.
 *
 * One row per upload. The rows and their status come from upload-rows.ts;
 * this file draws them and offers the actions of a row. The actions that
 * need a confirmation (Stop, Delete images) and Resume, which opens the
 * upload dialog, are handed back to the page. A folder that waits in this
 * tab's upload line is a row too, with Remove as its one action.
 *
 * Opens with what runs on top, then newest first. A header sorts.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { format } from 'date-fns';
import { CircleStop, FileDown, Images, Loader2, RotateCw, Trash2, X } from 'lucide-react';

import { bulkUploadApi, type BulkUploadJob } from '../../api/bulkUpload';
import { apiErrorMessage } from '../../api/client';
import { useBulkUploadStore, type ActiveUpload } from '../../lib/bulkUploadStore';
import type { FilterSchema } from '../../lib/filter-url';
import { compareValues, nextSort } from '../../lib/table-sort';
import { useStringFilters } from '../../lib/use-persisted-filter-params';
import { downloadBlob } from '../../utils/download';
import { formatDateTime, formatRelative } from '../../utils/datetime';
import { Card, CardContent } from '../ui/Card';
import { Clip } from '../ui/Clip';
import { FilterBar, type FilterFieldDef } from '../ui/FilterBar';
import { RowActionsMenu, type RowAction } from '../ui/RowActionsMenu';
import { SortableHeader, type SortState } from '../ui/SortableHeader';
import { StatusPill } from '../ui/StatusPill';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../ui/Table';
import { useToast } from '../ui/Toaster';
import {
  buildCurationHref, computeUploadEta, uploadRows, type StatusGroup, type UploadRow,
} from './upload-rows';

type Column = 'folder' | 'camera' | 'photos' | 'status' | 'started';

const FILTER_SCHEMA: FilterSchema = { status: 'string', camera: 'string', from: 'date', to: 'date' };

const STATUS_OPTIONS: { value: StatusGroup; label: string }[] = [
  { value: 'active', label: 'Active' },
  { value: 'done', label: 'Done' },
  { value: 'failed', label: 'Failed' },
  { value: 'stopped', label: 'Stopped' },
];

const SORT: Record<Column, (row: UploadRow) => string | number> = {
  folder: (row) => row.folder,
  camera: (row) => row.camera ?? '',
  photos: (row) => row.photos,
  status: (row) => row.status.order,
  started: (row) => row.startedAt ?? '',
};

// The day an upload started, in the browser's time, for the Date filter.
// Empty for a folder that has not started yet.
const startDay = (row: UploadRow) => (row.startedAt ? format(new Date(row.startedAt), 'yyyy-MM-dd') : '');

// Folder, camera and result share the width that is left; the rest is fixed.
// Below the minimum width the table scrolls sideways.
const COLUMN_WIDTHS = [undefined, '10rem', '6rem', '11rem', undefined, '8rem', '3rem'];

interface UploadsTableProps {
  projectId: number;
  jobs: BulkUploadJob[] | undefined;
  onResume: (job: BulkUploadJob) => void;
  onStop: (job: BulkUploadJob) => void;
  onDeleteImages: (job: BulkUploadJob) => void;
}

export const UploadsTable: React.FC<UploadsTableProps> = ({
  projectId, jobs, onResume, onStop, onDeleteImages,
}) => {
  const navigate = useNavigate();
  const toast = useToast();
  const { filters: f, values, write } = useStringFilters('bulk-upload', FILTER_SCHEMA);
  const [sort, setSort] = useState<SortState<Column>>({ column: 'status', direction: 'asc' });

  const active = useBulkUploadStore((s) => s.active);
  const waiting = useBulkUploadStore((s) => s.waiting);
  const blocked = useBulkUploadStore((s) => s.blocked !== null);
  const removeWaiting = useBulkUploadStore((s) => s.removeWaiting);
  const uploadEta = useThrottledUploadEta(active);
  const rows = useMemo(
    () => uploadRows(projectId, jobs ?? [], active, uploadEta, waiting, blocked),
    [projectId, jobs, active, uploadEta, waiting, blocked],
  );

  const cameraOptions = useMemo(
    () => [...new Set(rows.map((r) => r.camera).filter((c): c is string => !!c))]
      .sort((a, b) => a.localeCompare(b))
      .map((c) => ({ value: c, label: c })),
    [rows],
  );

  const fields: FilterFieldDef[] = [
    { kind: 'select', key: 'status', label: 'Status', options: STATUS_OPTIONS },
    { kind: 'select', key: 'camera', label: 'Camera', options: cameraOptions },
    { kind: 'date-range', fromKey: 'from', toKey: 'to', label: 'Date' },
  ];

  const shown = useMemo(() => {
    const matches = rows.filter((row) =>
      (!f.status || row.status.group === f.status) &&
      (!f.camera || row.camera === f.camera) &&
      (!f.from || (startDay(row) !== '' && startDay(row) >= f.from)) &&
      (!f.to || (startDay(row) !== '' && startDay(row) <= f.to)));
    const value = SORT[sort.column ?? 'status'];
    const sign = sort.direction === 'asc' ? 1 : -1;
    // Ties go newest first, so rows of one status read as a timeline.
    // Folders still waiting have no start and keep the order of the line.
    return [...matches].sort((a, b) =>
      sign * compareValues(value(a), value(b)) || (b.startedAt ?? '').localeCompare(a.startedAt ?? ''));
  }, [rows, f.status, f.camera, f.from, f.to, sort]);
  const isFiltered = Object.values(f).some(Boolean);

  const downloadLog = async (job: BulkUploadJob) => {
    try {
      const { blob, filename } = await bulkUploadApi.downloadLog(projectId, job.uuid);
      downloadBlob(blob, filename);
    } catch (err) {
      toast.error(`Log download failed, ${apiErrorMessage(err)}`);
    }
  };

  // What a row offers follows its status. Stop and Delete images ask first,
  // on the page.
  const actionsOf = (row: UploadRow): RowAction[] => {
    const { job, queuedId } = row;
    if (queuedId !== null || job === null) {
      return [{ label: 'Remove', icon: X, onClick: () => removeWaiting(queuedId ?? row.key) }];
    }
    const curationHref = buildCurationHref(projectId, job);
    const paused = job.status === 'uploading' && !row.live;
    const running = row.live || job.status === 'uploading' || job.status === 'processing';
    return [
      ...(paused ? [{ label: 'Resume', icon: RotateCw, onClick: () => onResume(job) }] : []),
      ...(curationHref ? [{ label: 'Review in curation', icon: Images, onClick: () => navigate(curationHref) }] : []),
      ...(!running ? [{ label: 'Log', icon: FileDown, onClick: () => downloadLog(job) }] : []),
      ...(running ? [{ label: 'Stop', icon: CircleStop, onClick: () => onStop(job), destructive: true }] : []),
      ...(job.status === 'cancelled'
        ? [{ label: 'Delete images', icon: Trash2, onClick: () => onDeleteImages(job), destructive: true }]
        : []),
    ];
  };

  const onSort = (column: Column) => setSort((p) => nextSort(p, column));
  const header = (label: string, column: Column, align: 'left' | 'right' = 'left') => (
    <TableHead className="whitespace-nowrap">
      <SortableHeader label={label} column={column} sort={sort} onSort={onSort} align={align} />
    </TableHead>
  );

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <FilterBar
          fields={fields}
          values={values}
          onChange={(patch) => write({ ...values, ...patch })}
          onClearAll={() => write({})}
        />
        {isFiltered && rows.length > 0 && (
          <p className="text-sm text-muted-foreground">{shown.length} of {rows.length} uploads</p>
        )}
      </div>

      {jobs === undefined ? (
        <p className="py-8 text-center text-muted-foreground">Loading uploads...</p>
      ) : rows.length === 0 ? (
        <p className="py-8 text-center text-muted-foreground">No uploads yet.</p>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table className="table-fixed min-w-[60rem]">
                <colgroup>
                  {COLUMN_WIDTHS.map((w, i) => <col key={i} style={w ? { width: w } : undefined} />)}
                </colgroup>
                <TableHeader>
                  <TableRow>
                    {header('Folder', 'folder')}
                    {header('Camera', 'camera')}
                    {header('Photos', 'photos', 'right')}
                    {header('Status', 'status')}
                    <TableHead>Result</TableHead>
                    {header('Started', 'started')}
                    <TableHead><span className="sr-only">Actions</span></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                        No uploads match your filters.
                      </TableCell>
                    </TableRow>
                  )}
                  {shown.map((row) => (
                    <TableRow key={row.key}>
                      <TableCell className="font-medium"><Clip text={row.folder} /></TableCell>
                      <TableCell>{row.camera ? <Clip text={row.camera} /> : '-'}</TableCell>
                      <TableCell className="text-right tabular-nums">{row.photos.toLocaleString()}</TableCell>
                      <TableCell><StatusCell row={row} /></TableCell>
                      <TableCell className="text-muted-foreground"><Clip text={row.result} /></TableCell>
                      <TableCell className="whitespace-nowrap">
                        {row.startedAt ? (
                          <span
                            title={`${formatDateTime(row.startedAt)}${row.startedBy ? `, by ${row.startedBy}` : ''}`}
                          >
                            {formatRelative(row.startedAt)}
                          </span>
                        ) : (
                          <span className="text-muted-foreground">-</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        <RowActionsMenu actions={actionsOf(row)} rowLabel={row.folder} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
};

const StatusCell: React.FC<{ row: UploadRow }> = ({ row }) => {
  const { label, detail, tone, spinner, group } = row.status;
  return (
    <div className="min-w-0">
      {tone ? (
        <StatusPill tone={tone} className="gap-1.5">
          {spinner && <Loader2 className="h-3 w-3 animate-spin" />}
          {label}
        </StatusPill>
      ) : (
        <span className={group === 'stopped' ? 'text-muted-foreground' : undefined}>{label}</span>
      )}
      {detail && <p className="mt-1 truncate text-xs text-muted-foreground" title={detail}>{detail}</p>}
    </div>
  );
};

// Re-evaluate the upload ETA at most every ETA_THROTTLE_MS. The bucket
// labels are coarse step values, so without this they flicker
// between two neighbouring buckets as the since-start rate drifts.
// 5 s is fast enough that the displayed estimate keeps up with
// real changes in throughput, slow enough that boundary jitter
// disappears.
const ETA_THROTTLE_MS = 5000;

function useThrottledUploadEta(active: ActiveUpload | null): string | null {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    if (!active) {
      setText(null);
      return;
    }
    // Refresh immediately on mount so the first display isn't blank
    // for 5 s, then on a fixed cadence. Each tick reads the latest
    // active from the store rather than the closure-captured copy
    // so we always compute against fresh counts.
    const refresh = () => {
      const cur = useBulkUploadStore.getState().active;
      if (cur && cur.jobUuid === active.jobUuid) {
        setText(computeUploadEta(cur));
      }
    };
    refresh();
    const id = window.setInterval(refresh, ETA_THROTTLE_MS);
    return () => {
      window.clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active?.jobUuid, active === null]);
  return text;
}
