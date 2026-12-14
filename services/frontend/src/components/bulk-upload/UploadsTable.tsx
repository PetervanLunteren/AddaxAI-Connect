/**
 * The uploads of a project as a table, with a filter bar, like Deployments.
 *
 * One row per upload. The rows and their status come from upload-rows.ts;
 * this file draws them. A row click opens the upload's panel (UploadSheet),
 * as on the other tables of a project, with its details and its actions.
 * A folder that waits in this tab's upload line is a row too.
 *
 * Opens with what runs on top, then newest first. A header sorts.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';

import type { BulkUploadJob } from '../../api/bulkUpload';
import { daysOverlap } from '../deployments/format';
import { sitesApi } from '../../api/sites';
import { useBulkUploadStore, type ActiveUpload } from '../../lib/bulkUploadStore';
import type { FilterSchema } from '../../lib/filter-url';
import { compareValues, nextSort } from '../../lib/table-sort';
import { useStringFilters } from '../../lib/use-persisted-filter-params';
import { formatDateTime } from '../../utils/datetime';
import { Card, CardContent } from '../ui/Card';
import { Clip } from '../ui/Clip';
import { FilterBar, type FilterFieldDef } from '../ui/FilterBar';
import { SortableHeader, type SortState } from '../ui/SortableHeader';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../ui/Table';
import { DayText } from './DayText';
import { UploadSheet } from './UploadSheet';
import { UploadStatusLabel } from './UploadStatusLabel';
import { DELETED_SITE, computeUploadEta, uploadRows, type StatusGroup, type UploadRow } from './upload-rows';
import { formatNumber } from '../../utils/numbers';

type Column = 'id' | 'uploaded' | 'site' | 'first' | 'last' | 'photos' | 'status';

const FILTER_SCHEMA: FilterSchema = { status: 'string', site: 'string', from: 'date', to: 'date' };

const STATUS_OPTIONS: { value: StatusGroup; label: string }[] = [
  { value: 'active', label: t('bulkUpload.status.active', 'Active') },
  { value: 'done', label: t('bulkUpload.status.done', 'Done') },
  { value: 'failed', label: t('bulkUpload.status.failed', 'Failed') },
  { value: 'stopped', label: t('bulkUpload.status.stopped', 'Stopped') },
];

// A folder still waiting in the line has no number and no upload day yet,
// so it sorts after the uploads that have them.
const SORT: Record<Column, (row: UploadRow) => string | number> = {
  id: (row) => row.number ?? Infinity,
  uploaded: (row) => row.startedAt ?? '9999',
  site: (row) => row.site,
  first: (row) => row.firstPhoto ?? '9999',
  last: (row) => row.lastPhoto ?? '9999',
  photos: (row) => row.photos,
  status: (row) => row.status.order,
};

// The site takes the width that is left; the rest is fixed. Below the
// minimum width the table scrolls sideways. Every row is one line.
const COLUMN_WIDTHS = ['4.5rem', '8.5rem', undefined, '8.5rem', '8.5rem', '5.5rem', '12rem'];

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
  const { t } = useTranslation();
  const { filters: f, values, write } = useStringFilters('bulk-upload', FILTER_SCHEMA);
  const [sort, setSort] = useState<SortState<Column>>({ column: 'status', direction: 'asc' });

  const active = useBulkUploadStore((s) => s.active);
  const waiting = useBulkUploadStore((s) => s.waiting);
  const blocked = useBulkUploadStore((s) => s.blocked !== null);
  const uploadEta = useThrottledUploadEta(active);
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId),
  });
  const siteNames = useMemo(() => (sites ? new Map(sites.map((s) => [s.id, s.name])) : null), [sites]);
  const rows = useMemo(
    () => uploadRows(projectId, jobs ?? [], active, uploadEta, waiting, blocked, siteNames),
    [projectId, jobs, active, uploadEta, waiting, blocked, siteNames],
  );

  // The key of the row whose panel is open. The row itself is read from the
  // fresh rows, so the panel follows the upload's progress. A folder that
  // leaves the line becomes a job with another key, and its panel closes.
  const [opened, setOpened] = useState<string | null>(null);
  const openedRow = rows.find((r) => r.key === opened);

  const siteOptions = useMemo(
    () => [...new Map(rows.flatMap((r) => r.siteOptions).map((o) => [o.value, o])).values()]
      .sort((a, b) => a.label.localeCompare(b.label)),
    [rows],
  );

  const fields: FilterFieldDef[] = [
    { kind: 'select', key: 'status', label: t('bulkUpload.filter.status', 'Status'), options: STATUS_OPTIONS },
    { kind: 'select', key: 'site', label: t('bulkUpload.filter.site', 'Site'), options: siteOptions },
    { kind: 'date-range', fromKey: 'from', toKey: 'to', label: t('bulkUpload.filter.photoDates', 'Photo dates') },
  ];

  const shown = useMemo(() => {
    const matches = rows.filter((row) =>
      (!f.status || row.status.group === f.status) &&
      (!f.site || row.siteOptions.some((o) => o.value === f.site)) &&
      // Photo dates: the photos of the upload overlap the chosen days, as
      // the Date filter on Deployments.
      ((!f.from && !f.to) ||
        daysOverlap(row.firstPhoto, row.lastPhoto, f.from || '0000-01-01', f.to || null)));
    const value = SORT[sort.column ?? 'status'];
    const sign = sort.direction === 'asc' ? 1 : -1;
    // Ties: what is not finished goes oldest first, the order it runs in;
    // what is finished goes newest first. Folders still waiting to upload
    // have no start and keep the order of the line.
    const byStart = (a: UploadRow, b: UploadRow) => {
      const older = (a.startedAt ?? '').localeCompare(b.startedAt ?? '');
      return a.status.group === 'active' ? older : -older;
    };
    return [...matches].sort((a, b) => sign * compareValues(value(a), value(b)) || byStart(a, b));
  }, [rows, f.status, f.site, f.from, f.to, sort]);
  const isFiltered = Object.values(f).some(Boolean);

  const onSort = (column: Column) => setSort((p) => nextSort(p, column));
  const header = (label: string, column: Column) => (
    <TableHead className="whitespace-nowrap">
      <SortableHeader label={label} column={column} sort={sort} onSort={onSort} />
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
          <p className="text-sm text-muted-foreground">
            {t('bulkUpload.table.shownOfTotal', '{{shown}} of {{total}} uploads', {
              shown: formatNumber(shown.length),
              total: formatNumber(rows.length),
            })}
          </p>
        )}
      </div>

      {jobs === undefined ? (
        <p className="py-8 text-center text-muted-foreground">{t('bulkUpload.table.loading', 'Loading uploads...')}</p>
      ) : rows.length === 0 ? (
        <p className="py-8 text-center text-muted-foreground">{t('bulkUpload.table.empty', 'No uploads yet.')}</p>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table className="table-fixed min-w-[61rem]">
                <colgroup>
                  {COLUMN_WIDTHS.map((w, i) => <col key={i} style={w ? { width: w } : undefined} />)}
                </colgroup>
                <TableHeader>
                  <TableRow>
                    {header(t('bulkUpload.column.id', 'ID'), 'id')}
                    {header(t('bulkUpload.column.uploaded', 'Uploaded'), 'uploaded')}
                    {header(t('bulkUpload.column.site', 'Site'), 'site')}
                    {header(t('bulkUpload.column.firstPhoto', 'First photo'), 'first')}
                    {header(t('bulkUpload.column.lastPhoto', 'Last photo'), 'last')}
                    {header(t('bulkUpload.column.photos', 'Photos'), 'photos')}
                    {header(t('bulkUpload.column.status', 'Status'), 'status')}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                        {t('bulkUpload.table.noMatch', 'No uploads match your filters.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {shown.map((row) => (
                    <TableRow key={row.key} className="cursor-pointer" onClick={() => setOpened(row.key)}>
                      <TableCell className={`whitespace-nowrap tabular-nums ${row.number === null ? 'text-muted-foreground' : ''}`}>
                        {row.number ?? '-'}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <DayText value={row.startedAt} title={row.startedAt ? formatDateTime(row.startedAt) : undefined} />
                      </TableCell>
                      <TableCell className={!row.site || row.siteOptions[0].value === DELETED_SITE ? 'text-muted-foreground' : undefined}>
                        <Clip text={row.site || '-'} />
                      </TableCell>
                      <TableCell className="whitespace-nowrap"><DayText value={row.firstPhoto} /></TableCell>
                      <TableCell className="whitespace-nowrap"><DayText value={row.lastPhoto} /></TableCell>
                      <TableCell className="whitespace-nowrap tabular-nums">{formatNumber(row.photos)}</TableCell>
                      <TableCell title={row.status.detail ?? undefined}><UploadStatusLabel status={row.status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {openedRow && (
        <UploadSheet
          projectId={projectId}
          row={openedRow}
          onClose={() => setOpened(null)}
          onResume={onResume}
          onStop={onStop}
          onDeleteImages={onDeleteImages}
        />
      )}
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
