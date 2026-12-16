/**
 * Deployments: every camera at a site for a period, one row each, with the
 * same facts as the deployment card. Project admins only, under Admin
 * tools: the app is automatic first, so this is an overview for
 * administration and history, not a to-do list.
 *
 * A move is not a row of its own but how a deployment started (rows.ts).
 * The table does not show it: the deployment's panel does, with the map,
 * and the Moved filter lists the deployments that started with one. Status
 * is quiet: only Suspicious (the app doubts
 * the deployment) and Corrected (a person set it) show a pill. To do and
 * a card's Details link here, with the right filter or panel.
 *
 * A row click opens the deployment's panel (DeploymentSheet), a slide-out
 * as on the Sites and Cameras pages: the card with Edit, the map and the
 * photos. Only a suspicious deployment asks a question there. No
 * checkboxes and no bulk actions: nothing here has to be answered, so there
 * is nothing to answer in bulk. It opens newest first, and stays in that
 * order while you work, so rows do not jump; a header sorts.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { useQuery } from '@tanstack/react-query';

import { deploymentKeys, deploymentsApi } from '../api/deployments';
import { sitesApi } from '../api/sites';
import { DeploymentStatus } from '../components/deployments/DeploymentStatus';
import { DeploymentSheet } from '../components/deployments/DeploymentSheet';
import { cameraLabel, dayLabel, daysOverlap, siteLabel } from '../components/deployments/format';
import { deploymentRows, type DeploymentRow } from '../components/deployments/rows';
import { UnnamedSiteChip } from '../components/sites/UnnamedSiteChip';
import { Card, CardContent } from '../components/ui/Card';
import { Clip } from '../components/ui/Clip';
import { FilterBar, type FilterFieldDef } from '../components/ui/FilterBar';
import { SortableHeader, type SortState } from '../components/ui/SortableHeader';
import { useToast } from '../components/ui/Toaster';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/Table';
import { useProject } from '../contexts/ProjectContext';
import type { FilterSchema } from '../lib/filter-url';
import { DEPLOYMENT_PANEL_PARAM, useOpenPanelFromLink } from '../lib/panel-links';
import { compareValues, nextSort } from '../lib/table-sort';
import { useStringFilters } from '../lib/use-persisted-filter-params';
import { formatNumber } from '../utils/numbers';

type Column = 'site' | 'camera' | 'first' | 'last' | 'days' | 'photos' | 'status';

const FILTER_SCHEMA: FilterSchema = {
  camera: 'string',
  site: 'string',
  status: 'string',
  moved: 'string',
  from: 'date',
  to: 'date',
};

const STATUS_OPTIONS = [
  { value: 'suspicious', label: t('deployments.status.suspicious', 'Suspicious') },
  { value: 'corrected', label: t('deployments.status.corrected', 'Corrected') },
];
const MOVED_OPTIONS = [
  { value: 'yes', label: t('deployments.filter.movedYes', 'From another site') },
  { value: 'no', label: t('deployments.filter.movedNo', 'Did not move') },
];

const statusOrder = (row: DeploymentRow) => (row.suspicious ? 0 : row.corrected ? 1 : 2);

// An open deployment (no end) sorts as the latest last day: "now".
const SORT: Record<Column, (row: DeploymentRow) => string | number> = {
  site: (row) => row.deployment.site_name ?? '',
  camera: (row) => row.deployment.camera_label ?? '',
  first: (row) => row.deployment.start_at,
  last: (row) => row.deployment.end_at ?? '9999',
  days: (row) => row.deployment.trap_nights,
  photos: (row) => row.deployment.image_count,
  status: statusOrder,
};

const cameraOf = (row: DeploymentRow) => cameraLabel(row.deployment.camera_label);

// A site in a cell: its name, cut to fit, and the Unnamed marker of the
// Sites page while it still has its automatic name.
const SiteCell: React.FC<{ name: string | null }> = ({ name }) =>
  name === null ? <span className="text-muted-foreground">{siteLabel(name)}</span> : (
    <span className="flex min-w-0 items-center gap-2">
      <span className="min-w-0 truncate" title={name}>{name}</span>
      <span className="shrink-0"><UnnamedSiteChip name={name} /></span>
    </span>
  );

// Where, what, when, how long, how much, as the card reads: site, camera,
// first and last day, trap nights, photos, status.
// A fixed layout: the short columns get a set width, the two text
// columns (site and camera; undefined here) share the rest, and
// long text is cut to fit. Every row is one line. Below the minimum width
// the table scrolls sideways instead.
const COLUMN_WIDTHS = [undefined, undefined, '8.5rem', '8.5rem', '6.5rem', '5.5rem', '8rem'];

export const DeploymentsPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject, canAdminCurrentProject: canAdmin } = useProject();
  const projectId = selectedProject?.id ?? 0;

  const {
    filters: f, values: filterValues, write, searchParams, setSearchParams,
  } = useStringFilters('deployments', FILTER_SCHEMA);

  const enabled = projectId > 0 && canAdmin;
  const { data: deployments, isLoading } = useQuery({
    queryKey: deploymentKeys.list(projectId),
    queryFn: () => deploymentsApi.list(projectId),
    enabled,
  });
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId),
    enabled,
  });
  const { data: corrections } = useQuery({
    queryKey: deploymentKeys.corrections(projectId),
    queryFn: () => deploymentsApi.corrections(projectId),
    enabled,
  });
  const rows = useMemo(
    () => (deployments ? deploymentRows(deployments, corrections) : []),
    [deployments, corrections],
  );

  const [sort, setSort] = useState<SortState<Column>>({ column: 'first', direction: 'desc' });
  // The key of the row whose panel is open. The row itself is read from
  // the fresh rows, so the panel always shows the deployment as it is now.
  const [opened, setOpened] = useState<string | null>(null);
  const openedRow = rows.find((r) => r.key === opened);
  const toast = useToast();
  // An Edit or an Undo can change where a deployment starts, or join it
  // with its neighbour: its row is gone then, and so is its panel.
  const gone = opened !== null && !!deployments && !openedRow;
  useEffect(() => {
    if (!gone) return;
    setOpened(null);
    toast.success(t('deployments.panel.changed', 'This deployment changed. The table shows what it is now.'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gone]);

  // Filter options come from the rows, so each one can match.
  const options = useMemo(() => {
    const cameras = new Map<string, string>();
    const siteNames = new Map<string, string>();
    for (const row of rows) {
      const d = row.deployment;
      // A deployment without a camera name is of no camera to choose.
      if (d.camera_label) cameras.set(String(d.camera_id), d.camera_label);
      if (d.site_id != null) siteNames.set(String(d.site_id), d.site_name ?? '');
    }
    const sorted = (m: Map<string, string>) =>
      [...m.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([value, label]) => ({ value, label }));
    return { cameras: sorted(cameras), sites: sorted(siteNames) };
  }, [rows]);

  const fields: FilterFieldDef[] = [
    { kind: 'select', key: 'site', label: t('deployments.filter.site', 'Site'), options: options.sites, primary: true },
    { kind: 'select', key: 'camera', label: t('deployments.filter.camera', 'Camera'), options: options.cameras, primary: true },
    { kind: 'select', key: 'status', label: t('deployments.filter.status', 'Status'), options: STATUS_OPTIONS, primary: true },
    { kind: 'date-range', fromKey: 'from', toKey: 'to', label: t('deployments.filter.date', 'Date'), primary: true },
    { kind: 'select', key: 'moved', label: t('deployments.filter.moved', 'Moved'), options: MOVED_OPTIONS, primary: false },
  ];

  const shown = useMemo(() => {
    const matches = rows.filter(({ deployment: d, previous, suspicious, corrected }) =>
      (!f.camera || String(d.camera_id) === f.camera) &&
      (!f.site || String(d.site_id) === f.site) &&
      (!f.status || (f.status === 'suspicious' ? suspicious : corrected)) &&
      (!f.moved || (f.moved === 'yes') === !!previous) &&
      // Days in the range: the deployment's period overlaps it.
      ((!f.from && !f.to) ||
        daysOverlap(d.start_date, d.end_date, f.from || '0000-01-01', f.to || null)));
    const value = SORT[sort.column ?? 'first'];
    const sign = sort.direction === 'asc' ? 1 : -1;
    // Ties go by camera, then by key, so equal rows never swap places when
    // the list reloads after an answer.
    return [...matches].sort((a, b) =>
      sign * compareValues(value(a), value(b)) || cameraOf(a).localeCompare(cameraOf(b)) || a.key.localeCompare(b.key));
  }, [rows, f.camera, f.site, f.status, f.moved, f.from, f.to, sort]);
  const isFiltered = Object.values(f).some(Boolean);

  // Open one deployment's panel straight from a link (deploymentPanelHref),
  // Details on a card.
  useOpenPanelFromLink(DEPLOYMENT_PANEL_PARAM, searchParams, setSearchParams, !!deployments, (id) => {
    const row = rows.find((r) => r.deployment.id === id);
    if (row) setOpened(row.key);
  });

  // AppLayout shows a page only once its project is selected.
  if (!selectedProject) return null;
  if (!canAdmin) {
    return <p className="py-8 text-center text-muted-foreground">{t('deployments.page.adminsOnly', 'Deployments are for project admins.')}</p>;
  }

  const onSort = (column: Column) => setSort((p) => nextSort(p, column));
  const header = (label: string, column: Column, className = '') => (
    <TableHead className={`whitespace-nowrap ${className}`}>
      <SortableHeader label={label} column={column} sort={sort} onSort={onSort} />
    </TableHead>
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-0">{t('deployments.page.title', 'Deployments')}</h1>
        <p className="text-sm text-gray-600 mt-1">{t('deployments.page.caption', 'Every camera at a site for a period')}</p>
      </div>

      <div className="space-y-3">
        <FilterBar
          fields={fields}
          values={filterValues}
          onChange={(patch) => write({ ...filterValues, ...patch })}
          onClearAll={() => write({})}
        />
        {isFiltered && rows.length > 0 && (
          <p className="text-sm text-muted-foreground">
            {t('deployments.page.shown', '{{shown}} of {{total}} deployments', { shown: shown.length, total: rows.length })}
          </p>
        )}
      </div>

      {isLoading ? (
        <p className="py-8 text-center text-muted-foreground">{t('deployments.page.loading', 'Loading deployments...')}</p>
      ) : rows.length === 0 ? (
        <p className="py-8 text-center text-muted-foreground">{t('deployments.page.empty', 'No deployments yet.')}</p>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table className="table-fixed min-w-[54rem]">
                <colgroup>
                  {COLUMN_WIDTHS.map((w, i) => <col key={i} style={w ? { width: w } : undefined} />)}
                </colgroup>
                <TableHeader>
                  <TableRow>
                    {header(t('deployments.column.site', 'Site'), 'site')}
                    {header(t('deployments.column.camera', 'Camera'), 'camera')}
                    {header(t('deployments.column.firstDay', 'First day'), 'first')}
                    {header(t('deployments.column.lastDay', 'Last day'), 'last')}
                    {header(t('deployments.column.trapNights', 'Trap nights'), 'days')}
                    {header(t('deployments.column.photos', 'Photos'), 'photos')}
                    {header(t('deployments.column.status', 'Status'), 'status')}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                        {t('deployments.table.noMatch', 'No deployments match your filters.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {shown.map((row) => {
                    const d = row.deployment;
                    return (
                      <TableRow
                        key={row.key}
                        className="cursor-pointer"
                        onClick={() => setOpened(row.key)}
                      >
                        <TableCell className="font-medium"><SiteCell name={d.site_name} /></TableCell>
                        <TableCell><Clip text={cameraOf(row)} /></TableCell>
                        <TableCell className="whitespace-nowrap">{d.start_date ? dayLabel(d.start_date) : '-'}</TableCell>
                        <TableCell className="whitespace-nowrap">{d.end_date ? dayLabel(d.end_date) : t('deployments.table.now', 'now')}</TableCell>
                        <TableCell className="whitespace-nowrap tabular-nums">{formatNumber(d.trap_nights)}</TableCell>
                        <TableCell className="whitespace-nowrap tabular-nums">{formatNumber(d.image_count)}</TableCell>
                        <TableCell className="whitespace-nowrap">
                          <DeploymentStatus row={row} />
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {openedRow && (
        <DeploymentSheet
          projectId={projectId}
          row={openedRow}
          sites={sites ?? []}
          onClose={() => setOpened(null)}
        />
      )}
    </div>
  );
};
