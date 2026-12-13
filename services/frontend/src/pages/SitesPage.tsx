/**
 * Sites page.
 *
 * Lists the project's sites (physical places that group camera deployments)
 * with their camera, deployment and image counts. Project admins can add,
 * rename, merge and delete sites. Clicking a site opens the SiteDetailSheet
 * with its deployments. Filter, sort and view-mode are URL-synced so links
 * and refreshes preserve state, same as CamerasPage.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { usePersistedFilterParams } from '../lib/use-persisted-filter-params';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ChevronDown,
  MapPin,
  Loader2,
  Map as MapIcon,
  Plus,
  Table as TableIcon,
  Upload,
} from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../components/ui/DropdownMenu';
import { SiteFormModal } from '../components/sites/SiteFormModal';
import { SiteImportDialog } from '../components/sites/SiteImportDialog';
import { Card, CardContent } from '../components/ui/Card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/Table';
import { Button } from '../components/ui/Button';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../components/ui/Dialog';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import {
  FilterBar,
  type FilterFieldDef,
  type FilterValue,
} from '../components/ui/FilterBar';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../lib/filter-url';
import { useProject } from '../contexts/ProjectContext';
import { useToast } from '../components/ui/Toaster';
import { cn } from '../lib/utils';
import { sitesApi, type SiteListItem } from '../api/sites';
import { camerasApi } from '../api/cameras';
import { buildSiteHealth, type SiteColorMode } from '../utils/site-health';
import { SitesMapView } from '../components/sites/SitesMapView';
import { useNoSiteText } from '../components/sites/NoSiteNote';
import { CardCaption } from '../components/ui/CardCaption';
import { MapSelectButton, MapSelectDialog } from '../components/map/MapSelectDialog';
import { SiteMergePicker } from '../components/sites/SiteMergePicker';
import { UnnamedSiteChip } from '../components/sites/UnnamedSiteChip';
import { SiteDetailSheet } from '../components/SiteDetailSheet';
import type { TagChange, TagManagement } from '../components/TagInput';
import { ColumnPicker } from '../components/ui/ColumnPicker';
import { SortableHeader } from '../components/ui/SortableHeader';
import { SelectAllCheckbox } from '../components/ui/SelectAllCheckbox';
import { useBulkSelection } from '../hooks/useBulkSelection';
import { BulkActionBar } from '../components/ui/BulkActionBar';
import { TabStrip } from '../components/ui/TabStrip';
import { PlanServiceDialog } from '../components/service/ServiceDialogs';
import { usePlanService } from '../components/service/usePlanService';
import {
  BulkAddTagsDialog,
  BulkRemoveTagsDialog,
  BulkSetNotesDialog,
  BulkSetHabitatDialog,
} from '../components/BulkEditDialogs';
import { siteColumnPrefs, type SiteColumnId } from '../components/sites/columnDefs';
import { SITE_PANEL_PARAM, useOpenPanelFromLink } from '../lib/panel-links';
import { apiErrorMessage } from '../api/client';
import { formatDate } from '../utils/datetime';
import { formatNumber } from '../utils/numbers';

const FILTER_SCHEMA: FilterSchema = {
  search: 'string',
  habitat: 'string',
  tag: 'string',
  // Focus the list on a single site, set by deep links from the camera and
  // deployment slideouts. Cleared via its chip or Clear all.
  site: 'string',
  view_mode: 'string',
  color_mode: 'string',
};

const COLOR_MODES: { value: SiteColorMode; label: string }[] = [
  { value: 'none', label: t('sites.colour.none', 'None') },
  { value: 'status', label: t('sites.colour.status', 'Status') },
  { value: 'battery', label: t('sites.colour.battery', 'Battery') },
  { value: 'signal', label: t('sites.colour.signal', 'Signal') },
];

function fmtCoords(lat: number | null, lon: number | null): string {
  if (lat == null || lon == null) return '-';
  return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';

// Columns whose numbers read better right-aligned.

function siteSortValue(site: SiteListItem, column: SiteColumnId): string | number | null {
  switch (column) {
    case 'name':
      return site.name.toLowerCase();
    case 'tags':
      return (site.tags ?? []).join(', ').toLowerCase() || null;
    case 'habitat':
      return site.habitat_type?.toLowerCase() ?? null;
    case 'cameras':
      return site.camera_count;
    case 'deployments':
      return site.deployment_count;
    case 'images':
      return site.image_count;
    case 'last_activity':
      return site.last_activity ?? null;
    default:
      // Non-sortable columns (coordinates, notes) fall through to unsorted.
      return null;
  }
}

export const SitesPage: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const pid = Number(projectId);
  const { selectedProject, isProjectAdmin, isServerAdmin } = useProject();
  const canEdit = isProjectAdmin || isServerAdmin;
  const [adding, setAdding] = useState<'single' | 'csv' | null>(null);
  const toast = useToast();
  const queryClient = useQueryClient();
  const { t } = useTranslation();

  // Filter and view-mode live in the URL so refreshing or sharing a link
  // preserves state. Same pattern as CamerasPage.
  const [searchParams, setSearchParams] = usePersistedFilterParams('sites', FILTER_SCHEMA);
  const parsedFilters = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const searchQuery = asString(parsedFilters.search);
  const habitatFilter = asString(parsedFilters.habitat);
  const tagFilter = asString(parsedFilters.tag);
  const siteFocus = asString(parsedFilters.site);
  const viewMode = (parsedFilters.view_mode === 'map' ? 'map' : 'table') as
    | 'table'
    | 'map';
  const colorModeRaw = asString(parsedFilters.color_mode);
  const colorMode: SiteColorMode =
    colorModeRaw === 'status' || colorModeRaw === 'battery' || colorModeRaw === 'signal'
      ? colorModeRaw
      : 'none';

  // Local UI state
  const [detailSiteId, setDetailSiteId] = useState<number | null>(null);
  // Open one site straight from a link (sitePanelHref), e.g. a deployment card.
  useOpenPanelFromLink(SITE_PANEL_PARAM, searchParams, setSearchParams, true, setDetailSiteId);
  const [mergeSite, setMergeSite] = useState<{ id: number; name: string } | null>(null);
  const [mergeTargetId, setMergeTargetId] = useState('');
  const [deleteSite, setDeleteSite] = useState<{ id: number; name: string } | null>(null);
  // Tag picked for project-wide deletion from inside a TagInput.
  const [deleteTagTarget, setDeleteTagTarget] = useState<string | null>(null);
  const [lastTagChange, setLastTagChange] = useState<TagChange | null>(null);
  const [showMapSelect, setShowMapSelect] = useState(false);

  // Bulk-edit selection, shared hook with the cameras page.
  const {
    selected: selectedSiteIds,
    toggle: toggleSiteSelection,
    clear: clearSiteSelection,
    setMany: setSiteSelection,
  } = useBulkSelection();
  const [showBulkAddTags, setShowBulkAddTags] = useState(false);
  const [showBulkRemoveTags, setShowBulkRemoveTags] = useState(false);
  const [showBulkSetHabitat, setShowBulkSetHabitat] = useState(false);
  const [showBulkSetNotes, setShowBulkSetNotes] = useState(false);
  // Planning service from selected sites: the cameras at those sites now,
  // and the names of selected sites that have none (a task needs a camera).
  const [planFromSites, setPlanFromSites] = useState<{ cameraIds: number[]; notice?: string } | null>(null);

  // Visible columns persist per-browser, same pattern as the cameras table.
  const [visibleColumns, setVisibleColumns] = useState<SiteColumnId[]>(() => siteColumnPrefs.load());
  useEffect(() => {
    siteColumnPrefs.save(visibleColumns);
  }, [visibleColumns]);
  const visibleColumnSet = useMemo(() => new Set(visibleColumns), [visibleColumns]);
  const visibleColumnDefs = useMemo(
    () => siteColumnPrefs.columns.filter((c) => visibleColumnSet.has(c.id)),
    [visibleColumnSet],
  );

  // Sort state stays local, like cameras. Default Name asc.
  const [sort, setSort] = useState<{
    column: SiteColumnId | null;
    direction: 'asc' | 'desc';
  }>({ column: 'name', direction: 'asc' });

  const { data: sites, isLoading } = useQuery({
    queryKey: ['sites', pid],
    queryFn: () => sitesApi.list(pid),
    enabled: Number.isFinite(pid),
  });

  // Tag autocomplete + filter options, project-wide. Loads in parallel with the
  // sites list.
  const { data: tagSuggestions } = useQuery({
    queryKey: ['site-tags', pid],
    queryFn: () => sitesApi.getTags(pid),
    enabled: Number.isFinite(pid),
  });

  // Project cameras feed the map's health colouring. Loads in parallel; the
  // map renders without waiting for it and recolours when it arrives.
  const { data: cameras } = useQuery({
    queryKey: ['cameras', pid],
    queryFn: () => camerasApi.getAll(pid),
    enabled: Number.isFinite(pid),
  });

  // Worst-camera health per site, for the map's colours.
  const siteHealth = useMemo(() => buildSiteHealth(cameras ?? []), [cameras]);
  // Photos without a site are not on the map; the line under it says how
  // many, as on the Insights pages.
  const noSite = useNoSiteText(pid, [
    t('sites.noSite.notOnMapOne', 'is not on this map'),
    t('sites.noSite.notOnMapMany', 'are not on this map'),
  ]);

  // Habitat options: distinct non-null habitat_type values across the project.
  const habitatOptions = useMemo(() => {
    const set = new Set<string>();
    for (const s of sites ?? []) {
      if (s.habitat_type) set.add(s.habitat_type);
    }
    return Array.from(set).sort();
  }, [sites]);

  const filterValues: Record<string, FilterValue> = {
    search: searchQuery || undefined,
    habitat: habitatFilter || undefined,
    tag: tagFilter || undefined,
    site: siteFocus || undefined,
  };

  const writeAll = (next: Record<string, FilterValue | undefined>) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      view_mode: viewMode === 'table' ? undefined : viewMode,
      color_mode: colorMode === 'none' ? undefined : colorMode,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), {
      replace: true,
    });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () =>
    writeAll({ search: undefined, habitat: undefined, tag: undefined, site: undefined });
  const setViewMode = (m: 'table' | 'map') =>
    writeAll({ view_mode: m === 'table' ? undefined : m });
  const setColorMode = (m: SiteColorMode) =>
    writeAll({ color_mode: m === 'none' ? undefined : m });

  const filterFields: FilterFieldDef[] = useMemo(
    () => [
      {
        kind: 'search',
        key: 'search',
        label: t('common.search', 'Search'),
        placeholder: t('sites.filter.searchPlaceholder', 'Name, habitat, tag, notes...'),
      },
      {
        kind: 'select',
        key: 'habitat',
        label: t('sites.filter.habitat', 'Habitat'),
        options: habitatOptions.map((h) => ({ value: h, label: h })),
      },
      {
        kind: 'select',
        key: 'tag',
        label: t('sites.filter.tag', 'Tag'),
        options: (tagSuggestions ?? []).map((tag) => ({ value: tag, label: tag })),
      },
      // Single-site focus from a slideout deep link. Only present while active,
      // so it shows as a chip (the site's name) you can clear, like any filter.
      ...(siteFocus
        ? [{
            kind: 'select' as const,
            key: 'site',
            label: t('sites.filter.site', 'Site'),
            primary: false,
            options: [{
              value: siteFocus,
              label: (sites ?? []).find((s) => String(s.id) === siteFocus)?.name ?? t('sites.filter.thisSite', 'This site'),
            }],
          }]
        : []),
    ],
    [habitatOptions, tagSuggestions, siteFocus, sites, t],
  );

  // Filter then sort. Nulls last regardless of direction.
  const filteredSites = useMemo(() => {
    let result = sites ?? [];
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      result = result.filter(
        (s) =>
          s.name.toLowerCase().includes(q) ||
          (s.habitat_type ?? '').toLowerCase().includes(q) ||
          (s.notes ?? '').toLowerCase().includes(q) ||
          (s.tags ?? []).some((tag) => tag.toLowerCase().includes(q)),
      );
    }
    if (habitatFilter) {
      result = result.filter((s) => s.habitat_type === habitatFilter);
    }
    if (tagFilter) {
      result = result.filter((s) => (s.tags ?? []).includes(tagFilter));
    }
    if (siteFocus) {
      result = result.filter((s) => String(s.id) === siteFocus);
    }
    return result;
  }, [sites, searchQuery, habitatFilter, tagFilter, siteFocus]);

  const sortedSites = useMemo(() => {
    if (!sort.column) return filteredSites;
    const dir = sort.direction === 'asc' ? 1 : -1;
    const col = sort.column;
    return [...filteredSites].sort((a, b) => {
      const av = siteSortValue(a, col);
      const bv = siteSortValue(b, col);
      if (av === null && bv === null) return 0;
      if (av === null) return 1;
      if (bv === null) return -1;
      if (av < bv) return -1 * dir;
      if (av > bv) return 1 * dir;
      return 0;
    });
  }, [filteredSites, sort]);

  const handleSort = (column: SiteColumnId) =>
    setSort((prev) =>
      prev.column === column
        ? { column, direction: prev.direction === 'asc' ? 'desc' : 'asc' }
        : { column, direction: 'asc' },
    );

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['sites', pid] });
    queryClient.invalidateQueries({ queryKey: ['site', pid] });
    queryClient.invalidateQueries({ queryKey: ['site-tags', pid] });
  };

  // Shared success/error handlers for the bulk-edit mutations. On success:
  // refresh the sites queries, drop the selection (so the bar disappears),
  // and show a count toast. On error: show the API detail.
  const planMutation = usePlanService(pid, () => {
    setPlanFromSites(null);
    clearSiteSelection();
  });

  const openPlanFromSites = () => {
    const atSites = (cameras ?? []).filter((c) => c.current_site && selectedSiteIds.has(c.current_site.id));
    const withCamera = new Set(atSites.map((c) => c.current_site!.id));
    const empty = (sites ?? []).filter((site) => selectedSiteIds.has(site.id) && !withCamera.has(site.id));
    setPlanFromSites({
      cameraIds: atSites.map((c) => c.id),
      notice:
        empty.length > 0
          ? t('sites.plan.skipped', {
              count: empty.length,
              names: empty.map((site) => site.name).join(', '),
              defaultValue_one: '{{names}} has no camera now and is skipped.',
              defaultValue_other: '{{names}} have no camera now and are skipped.',
            })
          : undefined,
    });
  };

  const onBulkSuccess = (res: { updated_count: number }) => {
    invalidate();
    clearSiteSelection();
    setShowBulkAddTags(false);
    setShowBulkRemoveTags(false);
    setShowBulkSetHabitat(false);
    setShowBulkSetNotes(false);
    toast.success(t('sites.bulk.updated', {
      count: res.updated_count,
      defaultValue_one: 'Updated {{count}} site',
      defaultValue_other: 'Updated {{count}} sites',
    }));
  };
  const onBulkError = (err: unknown) => {
    toast.error(t('sites.bulk.failed', 'Bulk update failed, {{reason}}', { reason: apiErrorMessage(err) }));
  };

  const bulkAddTagsMutation = useMutation({
    mutationFn: (tags: string[]) =>
      sitesApi.bulkAddTags(pid, Array.from(selectedSiteIds), tags),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkRemoveTagsMutation = useMutation({
    mutationFn: (tags: string[]) =>
      sitesApi.bulkRemoveTags(pid, Array.from(selectedSiteIds), tags),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkSetHabitatMutation = useMutation({
    mutationFn: (habitat: string) =>
      sitesApi.bulkSetHabitat(pid, Array.from(selectedSiteIds), habitat),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkSetNotesMutation = useMutation({
    mutationFn: (notes: string) =>
      sitesApi.bulkSetNotes(pid, Array.from(selectedSiteIds), notes),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });

  // Project-wide tag management, surfaced inside every TagInput on this
  // page (site sheet and both bulk tag dialogs). Rename is one atomic call
  // on the server and merges when the new name already exists; delete asks
  // first, with the site count in the confirmation.
  const renameTagMutation = useMutation({
    mutationFn: ({ oldTag, newTag }: { oldTag: string; newTag: string }) =>
      sitesApi.renameTag(pid, oldTag, newTag),
    onSuccess: (res, { oldTag, newTag }) => {
      invalidate();
      setLastTagChange({ from: oldTag, to: newTag });
      toast.success(t('sites.tag.renamed', {
        count: res.updated_count,
        defaultValue_one: 'Renamed the tag on {{count}} site',
        defaultValue_other: 'Renamed the tag on {{count}} sites',
      }));
    },
    onError: (err: unknown) => toast.error(
      t('sites.tag.renameFailed', 'Rename failed, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });
  const deleteTagMutation = useMutation({
    mutationFn: (tag: string) => sitesApi.deleteTag(pid, tag),
    onSuccess: (res, tag) => {
      invalidate();
      setDeleteTagTarget(null);
      setLastTagChange({ from: tag, to: null });
      toast.success(t('sites.tag.removed', {
        count: res.updated_count,
        defaultValue_one: 'Removed the tag from {{count}} site',
        defaultValue_other: 'Removed the tag from {{count}} sites',
      }));
    },
    onError: (err: unknown) => toast.error(
      t('sites.tag.deleteFailed', 'Delete failed, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  const tagCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const site of sites ?? []) {
      for (const tag of site.tags ?? []) counts[tag] = (counts[tag] ?? 0) + 1;
    }
    return counts;
  }, [sites]);

  const tagManagement = useMemo<TagManagement | undefined>(
    () =>
      canEdit
        ? {
            onRenameTag: (oldTag: string, newTag: string) =>
              renameTagMutation.mutate({ oldTag, newTag }),
            onDeleteTag: setDeleteTagTarget,
            counts: tagCounts,
            countText: (count: number) =>
              t('sites.tag.count', { count, defaultValue_one: 'on {{count}} site', defaultValue_other: 'on {{count}} sites' }),
            alreadyOnRow: t('sites.tag.alreadyOn', 'Already on this site'),
            lastChange: lastTagChange,
          }
        : undefined,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [canEdit, tagCounts, renameTagMutation.mutate, lastTagChange],
  );

  const mergeMutation = useMutation({
    mutationFn: () => sitesApi.merge(pid, mergeSite!.id, Number(mergeTargetId)),
    onSuccess: () => {
      invalidate();
      setMergeSite(null);
      setMergeTargetId('');
      setDetailSiteId(null);
      toast.success(t('sites.merge.done', 'Sites merged'));
    },
    onError: (err) => toast.error(
      t('sites.merge.failed', 'Could not merge sites, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  const deleteMutation = useMutation({
    mutationFn: () => sitesApi.remove(pid, deleteSite!.id),
    onSuccess: () => {
      invalidate();
      setDeleteSite(null);
      setDetailSiteId(null);
      toast.success(t('sites.delete.done', 'Site deleted'));
    },
    onError: (err) => toast.error(
      t('sites.delete.failed', 'Could not delete site, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  // Per-column cell renderer. Each SiteColumnId returns the cell body, not
  // the wrapping <TableCell>. Same pattern as the cameras table.
  const renderSiteCell = (id: SiteColumnId, site: SiteListItem): React.ReactNode => {
    switch (id) {
      case 'name':
        // The Unnamed chip is the only sign of a site nobody named. Naming
        // is optional: many projects keep the names the app gives.
        return (
          <span className="inline-flex items-center gap-2">
            {site.name}
            <UnnamedSiteChip name={site.name} />
          </span>
        );
      case 'tags':
        return site.tags && site.tags.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {site.tags.slice(0, 2).map((tag) => (
              <span
                key={tag}
                className="px-2 py-0.5 text-xs font-medium rounded-full bg-accent text-accent-foreground"
              >
                {tag}
              </span>
            ))}
            {site.tags.length > 2 && (
              <span className="px-2 py-0.5 text-xs font-medium rounded-full bg-muted text-muted-foreground">
                +{site.tags.length - 2}
              </span>
            )}
          </div>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'habitat':
        return site.habitat_type ? (
          <span className="text-sm">{site.habitat_type}</span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'cameras':
        return site.camera_count;
      case 'deployments':
        return site.deployment_count;
      case 'images':
        return formatNumber(site.image_count);
      case 'last_activity':
        return formatDate(site.last_activity, '-');
      case 'coordinates':
        return (
          <span className="text-muted-foreground text-sm">
            {fmtCoords(site.latitude, site.longitude)}
          </span>
        );
      case 'notes':
        return site.notes ? (
          <span
            className="text-sm text-muted-foreground block max-w-[16rem] truncate"
            title={site.notes}
          >
            {site.notes}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
    }
  };

  // AppLayout shows a page only once its project is selected.
  if (!selectedProject) return null;

  const hasSites = !isLoading && sites && sites.length > 0;
  const isFiltered = !!(searchQuery || habitatFilter || tagFilter || siteFocus);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold mb-0">{t('sites.page.title', 'Sites')}</h1>
          <p className="text-sm text-gray-600 mt-1">
            {t('sites.page.caption', 'Physical places that group camera deployments')}
          </p>
        </div>
        {canEdit && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button className="whitespace-nowrap self-start">
                <Plus className="h-4 w-4 mr-2" />
                {t('sites.add.title', 'Add site')}
                <ChevronDown className="h-3.5 w-3.5 ml-1" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={() => setAdding('single')}>
                <Plus className="h-4 w-4 mr-2" />
                {t('sites.add.single', 'Add a single site')}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => setAdding('csv')}>
                <Upload className="h-4 w-4 mr-2" />
                {t('sites.add.fromCsv', 'Import from CSV')}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </div>

      {adding === 'single' && (
        <SiteFormModal open onClose={() => setAdding(null)} projectId={pid} sites={sites ?? []} />
      )}
      {adding === 'csv' && (
        <SiteImportDialog projectId={pid} onClose={() => setAdding(null)} />
      )}

      {/* Filter bar (drives both table and map views) */}
      {hasSites && (
        <div className="space-y-3">
          <FilterBar
            fields={filterFields}
            values={filterValues}
            onChange={onFilterChange}
            onClearAll={onClearAll}
            // Column visibility only applies to the table, so the Display
            // popover is hidden in map view.
            displayControls={
              viewMode === 'table'
                ? [
                    {
                      key: 'columns',
                      label: t('sites.table.visibleColumns', 'Visible columns'),
                      render: () => (
                        <ColumnPicker
                          prefs={siteColumnPrefs}
                          visible={visibleColumns}
                          onChange={setVisibleColumns}
                        />
                      ),
                    },
                  ]
                : []
            }
            displayValues={{}}
            onDisplayChange={() => {}}
          />
          {isFiltered && (
            <p className="text-sm text-muted-foreground">
              {t('sites.table.shownOfTotal', '{{shown}} of {{total}} sites', {
                shown: sortedSites.length,
                total: sites.length,
              })}
            </p>
          )}

          {/* Table / map switcher, with the map colour control on the same
              row (map view only) so it stays visible without a separate bar.
              The row wraps, so on phones the colour control drops to its
              own line instead of pushing off screen. */}
          <TabStrip
            tabs={[
              { key: 'table', label: t('sites.view.table', 'Table'), icon: TableIcon },
              { key: 'map', label: t('sites.view.map', 'Map'), icon: MapIcon },
            ]}
            value={viewMode}
            onChange={setViewMode}
            extra={
              <div className="flex flex-wrap items-center gap-2 pb-1">
                {viewMode === 'map' && (
                  <div className="flex items-center gap-2">
                    <span className="text-sm text-muted-foreground">{t('sites.colour.label', 'Colour')}</span>
                    <div className="inline-flex rounded-md border divide-x overflow-hidden">
                      {COLOR_MODES.map((m) => (
                        <button
                          key={m.value}
                          onClick={() => setColorMode(m.value)}
                          className={cn(
                            'px-3 py-1.5 text-sm transition-colors',
                            colorMode === m.value
                              ? 'bg-primary text-primary-foreground'
                              : 'bg-background text-muted-foreground hover:text-foreground',
                          )}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            }
          />
        </div>
      )}

      {/* Bulk-action bar. Only renders for admins with at least one site
          selected. Sits between the toolbar and the table, shared with the
          cameras and service tables. */}
      {/* Selection belongs to the table; the map tab is only for looking. */}
      {canEdit && viewMode === 'table' && selectedSiteIds.size > 0 && sites && sites.length > 0 && (
        <BulkActionBar
          summary={t('sites.bulk.selected', '{{selected}} of {{total}} sites selected', {
            selected: selectedSiteIds.size,
            total: sites.length,
          })}
          onClear={clearSiteSelection}
        >
          <Button variant="outline" size="sm" onClick={() => setShowBulkAddTags(true)}>
            {t('sites.bulk.addTags', 'Add tags')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkRemoveTags(true)}>
            {t('sites.bulk.removeTags', 'Remove tags')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkSetHabitat(true)}>
            {t('sites.bulk.setHabitat', 'Set habitat')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkSetNotes(true)}>
            {t('sites.bulk.setNotes', 'Set notes')}
          </Button>
          <Button variant="outline" size="sm" onClick={openPlanFromSites}>
            {t('sites.bulk.planService', 'Plan service')}
          </Button>
        </BulkActionBar>
      )}

      {/* List / empty / loading */}
      {isLoading ? (
        <div className="flex items-center justify-center py-16 text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin mr-2" />
          {t('sites.page.loading', 'Loading sites')}
        </div>
      ) : !sites || sites.length === 0 ? (
        <Card>
          <CardContent className="py-16 text-center text-muted-foreground">
            <MapPin className="h-8 w-8 mx-auto mb-3 opacity-50" />
            <p>
              {t(
                'sites.page.empty',
                'No sites yet. Sites are created automatically as cameras report their location, or you can add them with Add site.',
              )}
            </p>
          </CardContent>
        </Card>
      ) : viewMode === 'map' ? (
        <div className="rounded-lg border bg-card p-4">
          <SitesMapView
            sites={sortedSites}
            onSiteClick={(id) => setDetailSiteId(id)}
            colorMode={colorMode}
            siteHealth={siteHealth}
          />
          <CardCaption className="mt-3" parts={[noSite]} />
        </div>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    {canEdit && (
                      <TableHead className="w-20">
                        {/* Every way of selecting lives in this one cell. */}
                        <div className="flex items-center gap-1">
                          <MapSelectButton onClick={() => setShowMapSelect(true)} />
                          <SelectAllCheckbox
                            visibleIds={sortedSites.map((s) => s.id)}
                            selected={selectedSiteIds}
                            onToggle={setSiteSelection}
                            ariaLabel={t('sites.table.selectAll', 'Select all visible sites')}
                          />
                        </div>
                      </TableHead>
                    )}
                    {visibleColumnDefs.map((col) => (
                      <TableHead key={col.id}>
                        {col.sortable ? (
                          <SortableHeader
                            label={col.label}
                            column={col.id}
                            sort={sort}
                            onSort={handleSort}
                          />
                        ) : (
                          col.label
                        )}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sortedSites.length === 0 && (
                    <TableRow>
                      <TableCell
                        colSpan={visibleColumnDefs.length + (canEdit ? 1 : 0)}
                        className="text-center py-8 text-muted-foreground"
                      >
                        {t('sites.table.noMatch', 'No sites match your filters.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {sortedSites.map((site) => (
                    <TableRow
                      key={site.id}
                      className="cursor-pointer"
                      onClick={() => setDetailSiteId(site.id)}
                    >
                      {canEdit && (
                        <TableCell className="w-10 pl-12" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            aria-label={t('sites.table.selectOne', 'Select site {{name}}', { name: site.name })}
                            checked={selectedSiteIds.has(site.id)}
                            onChange={() => toggleSiteSelection(site.id)}
                            className="w-4 h-4 cursor-pointer accent-primary"
                          />
                        </TableCell>
                      )}
                      {visibleColumnDefs.map((col) => (
                        <TableCell
                          key={col.id}
                          className={col.id === 'name' ? 'font-medium' : undefined}
                        >
                          {renderSiteCell(col.id, site)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      <SiteDetailSheet
        open={detailSiteId != null}
        onClose={() => setDetailSiteId(null)}
        projectId={pid}
        siteId={detailSiteId}
        // When a health colour is active on the map, open on the site's
        // deployments: its cameras, each a click from its health. Otherwise
        // overview.
        initialTab={viewMode === 'map' && colorMode !== 'none' ? 'deployments' : 'overview'}
        canEdit={canEdit}
        onMergeRequested={(s) => {
          setMergeSite(s);
          setMergeTargetId('');
        }}
        onDeleteRequested={setDeleteSite}
        tagManagement={tagManagement}
      />

      {/* Bulk-edit dialogs. Suggestions for the remove dialog come from
          tags currently on the selected sites only, so the user cannot
          accidentally type a tag that no selected site carries. */}
      <BulkAddTagsDialog
        open={showBulkAddTags}
        onClose={() => setShowBulkAddTags(false)}
        title={t('sites.bulk.addTagsTitle', {
          count: selectedSiteIds.size,
          defaultValue_one: 'Add tags to {{count}} site',
          defaultValue_other: 'Add tags to {{count}} sites',
        })}
        description={t('sites.bulk.addTagsHelp', 'Tags are appended to each selected site. Existing tags are kept and duplicates collapse.')}
        isPending={bulkAddTagsMutation.isPending}
        suggestions={tagSuggestions ?? []}
        onConfirm={(tags) => bulkAddTagsMutation.mutate(tags)}
        tagManagement={tagManagement}
      />
      <BulkRemoveTagsDialog
        open={showBulkRemoveTags}
        onClose={() => setShowBulkRemoveTags(false)}
        title={t('sites.bulk.removeTagsTitle', {
          count: selectedSiteIds.size,
          defaultValue_one: 'Remove tags from {{count}} site',
          defaultValue_other: 'Remove tags from {{count}} sites',
        })}
        description={t('sites.bulk.removeTagsHelp', 'Each tag listed here is taken off every selected site. Tags that are not present on a site are skipped.')}
        isPending={bulkRemoveTagsMutation.isPending}
        suggestions={Array.from(
          new Set(
            (sites ?? [])
              .filter((s) => selectedSiteIds.has(s.id))
              .flatMap((s) => s.tags ?? []),
          ),
        ).sort()}
        onConfirm={(tags) => bulkRemoveTagsMutation.mutate(tags)}
        tagManagement={tagManagement}
      />
      <BulkSetHabitatDialog
        open={showBulkSetHabitat}
        onClose={() => setShowBulkSetHabitat(false)}
        title={t('sites.bulk.setHabitatTitle', {
          count: selectedSiteIds.size,
          defaultValue_one: 'Set habitat on {{count}} site',
          defaultValue_other: 'Set habitat on {{count}} sites',
        })}
        description={t('sites.bulk.setHabitatHelp', 'This replaces the habitat type on every selected site. Leave it empty to clear it.')}
        isPending={bulkSetHabitatMutation.isPending}
        onConfirm={(habitat) => bulkSetHabitatMutation.mutate(habitat)}
      />
      <PlanServiceDialog
        open={planFromSites !== null}
        onClose={() => setPlanFromSites(null)}
        projectId={pid}
        initialCameraIds={planFromSites?.cameraIds}
        notice={planFromSites?.notice}
        isPending={planMutation.isPending}
        onConfirm={(cameraIds, fields) => planMutation.mutate({ cameraIds, fields })}
      />
      <BulkSetNotesDialog
        open={showBulkSetNotes}
        onClose={() => setShowBulkSetNotes(false)}
        title={t('sites.bulk.setNotesTitle', {
          count: selectedSiteIds.size,
          defaultValue_one: 'Set notes on {{count}} site',
          defaultValue_other: 'Set notes on {{count}} sites',
        })}
        description={t('sites.bulk.setNotesHelp', 'This replaces the notes field on every selected site with the text below. Leave it empty to clear notes.')}
        isPending={bulkSetNotesMutation.isPending}
        placeholder={t('sites.bulk.notesPlaceholder', 'e.g. Clearing next to the river')}
        onConfirm={(notes) => bulkSetNotesMutation.mutate(notes)}
      />

      {/* Map selection, feeding the same bulk selection as the checkboxes.
          It shows the rows the table shows, so filters narrow it too. */}
      <MapSelectDialog
        open={showMapSelect}
        onClose={() => setShowMapSelect(false)}
        rows="site"
        items={sortedSites.map((site) => ({
          id: site.id,
          label: site.name,
          latitude: site.latitude,
          longitude: site.longitude,
        }))}
        initialSelected={selectedSiteIds}
        onConfirm={(on, off) => {
          setSiteSelection(off, false);
          setSiteSelection(on, true);
        }}
      />

      {/* Project-wide tag delete, requested from inside a TagInput */}
      <ConfirmDialog
        open={deleteTagTarget != null}
        onClose={() => setDeleteTagTarget(null)}
        onConfirm={() => deleteTagTarget && deleteTagMutation.mutate(deleteTagTarget)}
        title={t('sites.tag.deleteTitle', 'Delete tag everywhere')}
        body={
          deleteTagTarget
            ? t('sites.tag.deleteBody', {
                count: tagCounts[deleteTagTarget] ?? 0,
                tag: deleteTagTarget,
                defaultValue_one: 'Removes "{{tag}}" from {{count}} site. The sites keep their other tags.',
                defaultValue_other: 'Removes "{{tag}}" from {{count}} sites. The sites keep their other tags.',
              })
            : undefined
        }
        confirmLabel={t('sites.tag.deleteConfirm', 'Delete everywhere')}
        variant="destructive"
        focusCancel
        isPending={deleteTagMutation.isPending}
      />

      {/* Merge dialog */}
      <Dialog open={mergeSite != null} onOpenChange={(o) => !o && setMergeSite(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{t('sites.merge.title', 'Merge site')}</DialogTitle>
            <DialogDescription>
              {t(
                'sites.merge.description',
                'Pick the site to keep. "{{name}}" will be merged into it and then removed. This cannot be undone.',
                { name: mergeSite?.name },
              )}
            </DialogDescription>
          </DialogHeader>
          {mergeSite && (
            <SiteMergePicker
              sites={sites ?? []}
              sourceSiteId={mergeSite.id}
              selectedTargetId={mergeTargetId ? Number(mergeTargetId) : null}
              onSelectTarget={(id) => setMergeTargetId(String(id))}
            />
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setMergeSite(null)}>
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              onClick={() => mergeMutation.mutate()}
              disabled={mergeMutation.isPending || mergeTargetId === ''}
            >
              {mergeMutation.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              {t('sites.merge.submit', 'Merge')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete confirm */}
      <ConfirmDialog
        open={deleteSite != null}
        onClose={() => setDeleteSite(null)}
        onConfirm={() => deleteMutation.mutate()}
        title={t('sites.delete.title', 'Delete site')}
        body={t(
          'sites.delete.body',
          'Delete "{{name}}"? Only a site where no camera has stood can be deleted. To clean up a site that is in use, merge it into another site.',
          { name: deleteSite?.name },
        )}
        confirmLabel={t('common.delete', 'Delete')}
        variant="destructive"
        focusCancel
        isPending={deleteMutation.isPending}
      />
    </div>
  );
};
