/**
 * Cameras page with health status table and management functionality
 *
 * All users can view camera health metrics.
 * Server admins can add, delete cameras and import from CSV.
 * Project admins can edit camera notes (remarks, custom fields).
 */
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ExternalLink,
  Plus,
  Upload,
  Loader2,
  CheckCircle,
  XCircle,
  ChevronDown,
} from 'lucide-react';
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
import { MapSelectButton, MapSelectDialog } from '../components/map/MapSelectDialog';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from '../components/ui/DropdownMenu';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../components/ui/Dialog';
import { useProject } from '../contexts/ProjectContext';
import { CameraDetailSheet } from '../components/CameraDetailSheet';
import { AddCameraDialog } from '../components/cameras/AddCameraDialog';
import { CameraStatusBadge } from '../components/CameraStatusBadge';
import { camerasApi, type BulkImportResponse } from '../api/cameras';
import { apiErrorMessage } from '../api/client';
import type { Camera } from '../api/types';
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
import { usePersistedFilterParams } from '../lib/use-persisted-filter-params';

// Local type now that the old CameraFilters component is gone.
type CameraFilterState = {
  status: string;
  tag: string;
  battery: string;
  signal: string;
  sd_usage: string;
  location: string;
  site: string;
  rejected: string;
  unplaced: string;
  sim: string;
};

const FILTER_SCHEMA: FilterSchema = {
  status: 'string',
  tag: 'string',
  battery: 'string',
  signal: 'string',
  sd_usage: 'string',
  location: 'string',
  site: 'string',
  rejected: 'string',
  unplaced: 'string',
  sim: 'string',
  search: 'string',
};

const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';
import { ColumnPicker } from '../components/ui/ColumnPicker';
import { SortableHeader } from '../components/ui/SortableHeader';
import { SelectAllCheckbox } from '../components/ui/SelectAllCheckbox';
import { useBulkSelection } from '../hooks/useBulkSelection';
import { BulkActionBar } from '../components/ui/BulkActionBar';
import { PlanServiceDialog } from '../components/service/ServiceDialogs';
import { usePlanService } from '../components/service/usePlanService';
import {
  BulkAddTagsDialog,
  BulkRemoveTagsDialog,
  BulkSetSimExpiryDialog,
  BulkSetNotesDialog,
} from '../components/BulkEditDialogs';
import { DeleteCamerasModal } from '../components/cameras/DeleteCamerasModal';
import { ALERT_COLOR } from '../components/map/marker-style';
import { getBatteryColor, getSdColor, getSignalColor, getSignalLabel, getTimestampColor, STATUS_LABELS } from '../utils/camera-colors';
import { useToast } from '../components/ui/Toaster';
import { cameraColumnPrefs, type ColumnId } from '../components/cameras/columnDefs';
import { formatRelative } from '../utils/datetime';
import { formatDecimals } from '../utils/numbers';
import { formatSimExpiryStatus, simExpiryClass } from '../utils/sim-expiry';
import { useDropzone } from 'react-dropzone';
import { CAMERA_PANEL_PARAM, useOpenPanelFromLink } from '../lib/panel-links';

export const CamerasPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();
  const { selectedProject: currentProject, canAdminCurrentProject, isServerAdmin } = useProject();

  // Filter and view-mode state live in the URL via FILTER_SCHEMA so the
  // bar, the chip row below it, and shareable links all agree.
  const [searchParams, setSearchParams] = usePersistedFilterParams('cameras', FILTER_SCHEMA);

  // Side panel state
  const [selectedCamera, setSelectedCamera] = useState<Camera | null>(null);
  const [showDetailSheet, setShowDetailSheet] = useState(false);
  // Single-camera delete requested from the detail sheet (server admins).
  const [cameraToDelete, setCameraToDelete] = useState<{ id: number; name: string } | null>(null);

  // Bulk-edit selection, shared hook with the sites page.
  const {
    selected: selectedCameraIds,
    toggle: toggleCameraSelection,
    clear: clearCameraSelection,
    setMany: setCameraSelection,
  } = useBulkSelection();
  const [showBulkAddTags, setShowBulkAddTags] = useState(false);
  const [showBulkRemoveTags, setShowBulkRemoveTags] = useState(false);
  const [showBulkSetSimExpiry, setShowBulkSetSimExpiry] = useState(false);
  const [showBulkSetNotes, setShowBulkSetNotes] = useState(false);
  // Cameras to plan service for, a snapshot of the selection.
  const [planCameraIds, setPlanCameraIds] = useState<number[] | null>(null);
  const [showMapSelect, setShowMapSelect] = useState(false);
  const [showBulkDelete, setShowBulkDelete] = useState(false);

  // Add camera dialog state
  const [showAddDialog, setShowAddDialog] = useState(false);

  // CSV Import state
  const [showImportDialog, setShowImportDialog] = useState(false);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [importResults, setImportResults] = useState<BulkImportResponse | null>(null);

  // Sort state stays local (column toggles do not deserve URL noise).
  const [sort, setSort] = useState<{ column: ColumnId | null; direction: 'asc' | 'desc' }>({
    column: null,
    direction: 'asc',
  });

  const parsedFilters = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const filters: CameraFilterState = {
    status: asString(parsedFilters.status),
    tag: asString(parsedFilters.tag),
    battery: asString(parsedFilters.battery),
    signal: asString(parsedFilters.signal),
    sd_usage: asString(parsedFilters.sd_usage),
    location: asString(parsedFilters.location),
    site: asString(parsedFilters.site),
    rejected: asString(parsedFilters.rejected),
    unplaced: asString(parsedFilters.unplaced),
    sim: asString(parsedFilters.sim),
  };
  const searchQuery = asString(parsedFilters.search);

  const filterValues: Record<string, FilterValue> = {
    status: filters.status || undefined,
    tag: filters.tag || undefined,
    battery: filters.battery || undefined,
    signal: filters.signal || undefined,
    sd_usage: filters.sd_usage || undefined,
    location: filters.location || undefined,
    site: filters.site || undefined,
    rejected: filters.rejected || undefined,
    unplaced: filters.unplaced || undefined,
    sim: filters.sim || undefined,
    search: searchQuery || undefined,
  };

  const writeAll = (next: Record<string, FilterValue | undefined>) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), {
      replace: true,
    });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () =>
    writeAll({
      status: undefined,
      tag: undefined,
      battery: undefined,
      signal: undefined,
      sd_usage: undefined,
      location: undefined,
      site: undefined,
      rejected: undefined,
      unplaced: undefined,
      search: undefined,
    });

  // Visible columns persist per-browser, same pattern as cameras-view-mode.
  const [visibleColumns, setVisibleColumns] = useState<ColumnId[]>(() => cameraColumnPrefs.load());
  useEffect(() => {
    cameraColumnPrefs.save(visibleColumns);
  }, [visibleColumns]);
  const visibleColumnSet = useMemo(() => new Set(visibleColumns), [visibleColumns]);

  // Fetch cameras for current project
  const { data: cameras, isLoading } = useQuery({
    queryKey: ['cameras', currentProject?.id],
    queryFn: () => camerasApi.getAll(currentProject?.id),
    enabled: !!currentProject,
  });

  // Site-restricted viewers get null counts (they see no rejections at
  // all). Then the column would be a row of dashes and the filter could
  // never match, so both go.
  const showRejected = cameras?.some((c) => c.rejected_count_recent !== null) ?? false;
  const visibleColumnDefs = useMemo(
    () =>
      cameraColumnPrefs.columns.filter(
        (c) => visibleColumnSet.has(c.id) && ((c.id !== 'rejected' && c.id !== 'unplaced') || showRejected),
      ),
    [visibleColumnSet, showRejected],
  );

  // Keep the open detail sheet in sync with the list. The sheet holds a
  // snapshot row, so derived fields (e.g. last service after a visit is
  // logged on the Service page) would go stale after a refetch.
  useEffect(() => {
    if (!selectedCamera || !cameras) return;
    const fresh = cameras.find((c) => c.id === selectedCamera.id);
    if (fresh && fresh !== selectedCamera) setSelectedCamera(fresh);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cameras]);

  // Open one camera straight from a link (cameraPanelHref), e.g. a
  // deployment card or the image detail.
  useOpenPanelFromLink(CAMERA_PANEL_PARAM, searchParams, setSearchParams, !!cameras, (id) => {
    const camera = cameras?.find((c) => c.id === id);
    if (camera) {
      setSelectedCamera(camera);
      setShowDetailSheet(true);
    }
  });

  // CSV Import mutation
  const importMutation = useMutation({
    mutationFn: ({ file, projectId }: { file: File; projectId?: number }) =>
      camerasApi.importCSV(file, projectId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      setImportResults(data);
      setCsvFile(null);
    },
    onError: (err) => {
      toast.error(t('cameras.import.failed', 'Failed to import CSV, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  // Shared success/error handlers for the four bulk-edit mutations. On
  // success: refresh the cameras query, drop the selection (so the bar
  // disappears), and show a count toast. On error: show the API detail.
  const onBulkSuccess = (res: { updated_count: number }) => {
    queryClient.invalidateQueries({ queryKey: ['cameras'] });
    queryClient.invalidateQueries({ queryKey: ['camera-tags'] });
    clearCameraSelection();
    setShowBulkAddTags(false);
    setShowBulkRemoveTags(false);
    setShowBulkSetSimExpiry(false);
    setShowBulkSetNotes(false);
    toast.success(t('cameras.bulk.updated', {
      count: res.updated_count,
      defaultValue_one: 'Updated {{count}} camera',
      defaultValue_other: 'Updated {{count}} cameras',
    }));
  };
  const onBulkError = (err: unknown) => {
    toast.error(t('cameras.bulk.failed', 'Bulk update failed, {{reason}}', { reason: apiErrorMessage(err) }));
  };

  const planMutation = usePlanService(currentProject?.id ?? 0, () => {
    setPlanCameraIds(null);
    clearCameraSelection();
  });

  const bulkAddTagsMutation = useMutation({
    mutationFn: ({ ids, tags }: { ids: number[]; tags: string[] }) =>
      camerasApi.bulkAddTags(ids, tags),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkRemoveTagsMutation = useMutation({
    mutationFn: ({ ids, tags }: { ids: number[]; tags: string[] }) =>
      camerasApi.bulkRemoveTags(ids, tags),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkSetSimExpiryMutation = useMutation({
    mutationFn: ({ ids, date }: { ids: number[]; date: string | null }) =>
      camerasApi.bulkSetSimExpiry(ids, date),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });
  const bulkSetNotesMutation = useMutation({
    mutationFn: ({ ids, notes }: { ids: number[]; notes: string }) =>
      camerasApi.bulkSetNotes(ids, notes),
    onSuccess: onBulkSuccess,
    onError: onBulkError,
  });

  const handleImportCSV = () => {
    if (!csvFile) {
      toast.error(t('cameras.import.noFile', 'Please select a CSV file'));
      return;
    }
    if (!currentProject) {
      toast.error(t('cameras.import.noProject', 'Please select a project first'));
      return;
    }
    importMutation.mutate({ file: csvFile, projectId: currentProject.id });
  };

  const onDropCsv = useCallback((acceptedFiles: File[]) => {
    if (acceptedFiles.length > 0) {
      setCsvFile(acceptedFiles[0]);
      setImportResults(null);
    }
  }, []);

  const { getRootProps: getCsvRootProps, getInputProps: getCsvInputProps, isDragActive: isCsvDragActive } = useDropzone({
    onDrop: onDropCsv,
    accept: { 'text/csv': ['.csv'] },
    multiple: false,
  });

  const openImportDialog = () => {
    setCsvFile(null);
    setImportResults(null);
    setShowImportDialog(true);
  };

  const handleRowClick = (camera: Camera) => {
    setSelectedCamera(camera);
    setShowDetailSheet(true);
  };

  // Tag options for filter popover
  const { data: allTags } = useQuery({
    queryKey: ['camera-tags', currentProject?.id],
    queryFn: () => camerasApi.getTags(currentProject?.id),
    enabled: !!currentProject,
  });
  const tagOptions = allTags || [];

  // Site options for the site filter, built from the cameras' current site so
  // there is no extra fetch. A camera links to its site via its deployment.
  const siteOptions = useMemo(() => {
    const byId = new Map<string, string>();
    for (const c of cameras ?? []) {
      if (c.current_site) byId.set(String(c.current_site.id), c.current_site.name);
    }
    return Array.from(byId, ([value, label]) => ({ value, label })).sort((a, b) =>
      a.label.localeCompare(b.label),
    );
  }, [cameras]);

  const allFilterFields: FilterFieldDef[] = [
    {
      kind: 'search',
      key: 'search',
      label: t('common.search', 'Search'),
      placeholder: t('cameras.filter.searchPlaceholder', 'Name, device ID, tag, notes...'),
    },
    {
      kind: 'select',
      key: 'status',
      label: t('cameras.column.status', 'Status'),
      options: [
        { value: 'active', label: STATUS_LABELS.active },
        { value: 'inactive', label: STATUS_LABELS.inactive },
        { value: 'never_reported', label: STATUS_LABELS.never_reported },
        { value: 'retired', label: STATUS_LABELS.retired },
      ],
    },
    {
      kind: 'select',
      key: 'tag',
      label: t('cameras.filter.tag', 'Tag'),
      primary: false,
      options: tagOptions.map((tag) => ({ value: tag, label: tag })),
    },
    {
      kind: 'select',
      key: 'site',
      label: t('cameras.column.site', 'Site'),
      options: siteOptions,
    },
    {
      kind: 'select',
      key: 'battery',
      label: t('cameras.column.battery', 'Battery'),
      options: [
        { value: 'low', label: t('cameras.filter.batteryLow', 'Low (<30%)') },
        { value: 'medium', label: t('cameras.filter.batteryMedium', 'Medium (30-70%)') },
        { value: 'high', label: t('cameras.filter.batteryHigh', 'High (>70%)') },
        { value: 'unknown', label: t('common.unknown', 'Unknown') },
      ],
    },
    {
      kind: 'select',
      key: 'signal',
      label: t('cameras.filter.signalQuality', 'Signal quality'),
      primary: false,
      options: [
        { value: 'excellent', label: t('cameras.filter.signalExcellent', 'Excellent (20+)') },
        { value: 'good', label: t('cameras.filter.signalGood', 'Good (15-19)') },
        { value: 'fair', label: t('cameras.filter.signalFair', 'Fair (10-14)') },
        { value: 'poor', label: t('cameras.filter.signalPoor', 'Poor (2-9)') },
        { value: 'no_signal', label: t('cameras.filter.signalNone', 'No signal (0-1)') },
        { value: 'unknown', label: t('common.unknown', 'Unknown') },
      ],
    },
    {
      kind: 'select',
      key: 'sd_usage',
      label: t('cameras.filter.sdUsage', 'SD usage'),
      primary: false,
      options: [
        { value: 'low', label: t('cameras.filter.sdLow', 'Low (<50%)') },
        { value: 'medium', label: t('cameras.filter.sdMedium', 'Medium (50-80%)') },
        { value: 'high', label: t('cameras.filter.sdHigh', 'High (>80%)') },
        { value: 'unknown', label: t('common.unknown', 'Unknown') },
      ],
    },
    {
      kind: 'select',
      key: 'location',
      label: t('cameras.column.location', 'Last GPS reading'),
      primary: false,
      options: [
        { value: 'known', label: t('cameras.location.known', 'Known') },
        { value: 'unknown', label: t('common.unknown', 'Unknown') },
      ],
    },
    {
      kind: 'select',
      key: 'rejected',
      label: t('cameras.column.rejected', 'Rejected files'),
      primary: false,
      options: [
        { value: 'rejecting', label: t('cameras.filter.rejecting', 'Rejecting files') },
        { value: 'not_rejecting', label: t('cameras.filter.notRejecting', 'Not rejecting') },
      ],
    },
    {
      kind: 'select',
      key: 'unplaced',
      label: t('cameras.filter.unplaced', 'Photos without site'),
      primary: false,
      options: [
        { value: 'yes', label: t('cameras.filter.unplacedYes', 'Has photos without site') },
        { value: 'no', label: t('cameras.filter.unplacedNo', 'All photos have a site') },
      ],
    },
    {
      kind: 'select',
      key: 'sim',
      label: t('cameras.filter.sim', 'SIM card'),
      primary: false,
      options: [{ value: 'expiring', label: t('cameras.filter.simExpiring', 'SIM expiring') }],
    },
  ];
  // Site-restricted viewers see neither rejections nor photos without a site.
  const filterFields = allFilterFields.filter(
    (f) => showRejected || !('key' in f) || (f.key !== 'rejected' && f.key !== 'unplaced'),
  );

  const handleSort = (column: ColumnId) => {
    setSort((prev) =>
      prev.column === column
        ? { column, direction: prev.direction === 'asc' ? 'desc' : 'asc' }
        : { column, direction: 'asc' }
    );
  };

  // Colours and signal words come from utils/camera-colors.ts, shared with
  // the sites map and the site panel.
  const getGoogleMapsUrl = (location: { lat: number; lon: number }) => {
    return `https://www.google.com/maps?q=${location.lat},${location.lon}`; // eslint-disable-line i18next/no-literal-string
  };

  // Filter + sort pipeline
  const filteredCameras = useMemo(() => {
    if (!cameras) return [];
    let result = [...cameras];

    // Text search
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      result = result.filter((c) => {
        const fields = [
          c.name,
          c.device_id,
          c.status,
          c.notes,
          ...(c.tags || []),
          ...(c.custom_fields ? Object.keys(c.custom_fields).concat(Object.values(c.custom_fields)) : []),
          getSignalLabel(c.signal_quality),
          formatRelative(c.last_report_timestamp),
          formatRelative(c.last_image_timestamp),
          c.location ? t('cameras.location.known', 'Known') : t('common.unknown', 'Unknown'),
          c.battery_percentage !== null ? `${c.battery_percentage}%` : t('common.notAvailable', 'N/A'),
          c.sd_utilization_percentage !== null ? `${Math.round(c.sd_utilization_percentage)}%` : t('common.notAvailable', 'N/A'),
        ];
        return fields.some((f) => f && f.toLowerCase().includes(q));
      });
    }

    // Structured filters
    if (filters.status) {
      result = result.filter((c) => c.status === filters.status);
    }
    if (filters.tag) {
      result = result.filter((c) => c.tags?.includes(filters.tag));
    }
    if (filters.battery) {
      result = result.filter((c) => {
        const b = c.battery_percentage;
        if (filters.battery === 'unknown') return b === null;
        if (b === null) return false;
        if (filters.battery === 'low') return c.low_battery;
        if (filters.battery === 'medium') return b >= 30 && b <= 70;
        return b > 70; // high
      });
    }
    if (filters.signal) {
      result = result.filter((c) => {
        const s = c.signal_quality;
        if (filters.signal === 'unknown') return s === null;
        if (s === null) return false;
        if (filters.signal === 'excellent') return s >= 20;
        if (filters.signal === 'good') return s >= 15 && s <= 19;
        if (filters.signal === 'fair') return s >= 10 && s <= 14;
        if (filters.signal === 'poor') return s >= 2 && s <= 9;
        return s <= 1; // no_signal
      });
    }
    if (filters.sd_usage) {
      result = result.filter((c) => {
        const sd = c.sd_utilization_percentage;
        if (filters.sd_usage === 'unknown') return sd === null;
        if (sd === null) return false;
        if (filters.sd_usage === 'low') return sd < 50;
        if (filters.sd_usage === 'medium') return sd >= 50 && sd <= 80;
        return c.sd_nearly_full; // high
      });
    }
    if (filters.location) {
      result = result.filter((c) =>
        filters.location === 'known' ? c.location !== null : c.location === null
      );
    }
    if (filters.site) {
      result = result.filter((c) => String(c.current_site?.id) === filters.site);
    }
    if (filters.rejected) {
      // The flag To do counts, so its line and this filter agree. Null means
      // the viewer sees no rejections; neither option fits.
      result = result.filter((c) =>
        filters.rejected === 'rejecting' ? c.rejecting === true : c.rejecting === false
      );
    }
    if (filters.unplaced) {
      // The test To do counts.
      result = result.filter((c) =>
        filters.unplaced === 'yes'
          ? (c.unplaced_photo_count ?? 0) > 0
          : c.unplaced_photo_count === 0
      );
    }

    if (filters.sim) {
      result = result.filter((c) => c.sim_expiring);
    }

    // Sort (nulls last). Non-sortable columns return null and fall through
    // to the unsorted branch below if the user somehow ends up sorting on one.
    if (sort.column) {
      const dir = sort.direction === 'asc' ? 1 : -1;
      result.sort((a, b) => {
        const getValue = (c: Camera): string | number | null => {
          switch (sort.column) {
            case 'device_id': return (c.device_id || '').toLowerCase() || null;
            case 'tags': return (c.tags || []).join(', ').toLowerCase() || null;
            case 'status': return c.status;
            case 'site': return c.current_site?.name.toLowerCase() ?? null;
            case 'battery': return c.battery_percentage;
            case 'signal': return c.signal_quality;
            case 'sd_used': return c.sd_utilization_percentage;
            case 'temperature': return c.temperature;
            case 'last_report': return c.last_report_timestamp;
            case 'last_image': return c.last_image_timestamp;
            case 'location': return c.location ? 1 : 0;
            case 'sim_expiry': return c.sim_expiry_date;
            case 'last_maintenance': return c.last_maintenance_date;
            case 'rejected': return c.rejected_count_recent;
            case 'unplaced': return c.unplaced_photo_count;
            default: return null;
          }
        };
        const va = getValue(a);
        const vb = getValue(b);
        if (va === null && vb === null) return 0;
        if (va === null) return 1;
        if (vb === null) return -1;
        if (va < vb) return -dir;
        if (va > vb) return dir;
        return 0;
      });
    }

    return result;
  }, [cameras, searchQuery, filters, sort]);

  const isFiltered = searchQuery.trim() !== '' ||
    !!filters.status || !!filters.tag ||
    !!filters.battery || !!filters.signal || !!filters.sd_usage ||
    !!filters.location || !!filters.site || !!filters.rejected || !!filters.unplaced || !!filters.sim;

  // Point-in-time health readings (battery, signal, SD, temperature) keep
  // showing the last value a camera reported even after it goes silent,
  // which reads as if the camera is still healthy. For any non-active
  // camera, grey the dot and mute the text so the value reads as stale.
  const STALE_DOT = '#9ca3af';
  const STALE_TITLE = t('cameras.table.stale', 'Camera is not active, showing the last reported value');
  const renderMetricCell = (active: boolean, dotColor: string, text: string) => (
    <div className="flex items-center gap-1.5" title={active ? undefined : STALE_TITLE}>
      <span
        className="w-3 h-3 rounded-full"
        style={{ backgroundColor: active ? dotColor : STALE_DOT }}
      />
      <span className={active ? 'text-sm' : 'text-sm text-muted-foreground'}>{text}</span>
    </div>
  );

  // Per-column cell renderer. Lives inside the component so it closes over
  // the format helpers (getBatteryColor, getSignalLabel, etc.) defined
  // above. Each ColumnId returns the cell body, not the wrapping <TableCell>.
  const renderCameraCell = (id: ColumnId, camera: Camera): React.ReactNode => {
    const isActive = camera.status === 'active';
    // Every column below comes from a daily health report, so a camera that
    // never sent one has nothing to show and gets a plain "N/A" rather than
    // stale dates or a red "unknown" flag. Some camera models (INSTAR) never
    // send a report at all while delivering images fine, so this keys on the
    // absence of a report and not on the liveness status. Last image is not
    // in the set: it comes from the images, which such a camera does have.
    const REPORT_COLUMNS = new Set<ColumnId>([
      'battery', 'signal', 'sd_used', 'temperature', 'last_report', 'location',
    ]);
    if (camera.last_report_timestamp === null && REPORT_COLUMNS.has(id)) {
      return (
        <span className="text-sm text-muted-foreground" title={t('cameras.table.noReports', 'This camera does not send daily reports')}>
          {t('common.notAvailable', 'N/A')}
        </span>
      );
    }
    switch (id) {
      case 'device_id':
        return camera.device_id ? (
          camera.device_id
        ) : (
          <span className="text-muted-foreground">-</span>
        );
      case 'tags':
        return camera.tags && camera.tags.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {camera.tags.slice(0, 2).map((tag) => (
              <span
                key={tag}
                className="px-2 py-0.5 text-xs font-medium rounded-full bg-accent text-accent-foreground"
              >
                {tag}
              </span>
            ))}
            {camera.tags.length > 2 && (
              <span className="px-2 py-0.5 text-xs font-medium rounded-full bg-muted text-muted-foreground">
                +{camera.tags.length - 2}
              </span>
            )}
          </div>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'status':
        return <CameraStatusBadge status={camera.status} />;
      case 'battery':
        return renderMetricCell(
          isActive,
          getBatteryColor(camera.battery_percentage),
          camera.battery_percentage !== null ? `${camera.battery_percentage}%` : t('common.notAvailable', 'N/A'),
        );
      case 'signal':
        return renderMetricCell(
          isActive,
          getSignalColor(camera.signal_quality),
          getSignalLabel(camera.signal_quality),
        );
      case 'sd_used':
        return renderMetricCell(
          isActive,
          getSdColor(camera.sd_utilization_percentage),
          camera.sd_utilization_percentage !== null
            ? `${Math.round(camera.sd_utilization_percentage)}%`
            : t('common.notAvailable', 'N/A'),
        );
      case 'temperature':
        return (
          <span
            className={isActive ? 'text-sm' : 'text-sm text-muted-foreground'}
            title={isActive ? undefined : STALE_TITLE}
          >
            {/* eslint-disable-next-line i18next/no-literal-string -- a unit */}
            {camera.temperature !== null ? `${camera.temperature} °C` : t('common.notAvailable', 'N/A')}
          </span>
        );
      case 'last_report':
        return (
          <div className="flex items-center gap-1.5">
            <span
              className="w-3 h-3 rounded-full"
              style={{ backgroundColor: getTimestampColor(camera.last_report_timestamp) }}
            />
            <span className="text-sm">{formatRelative(camera.last_report_timestamp)}</span>
          </div>
        );
      case 'last_image':
        return (
          <div className="flex items-center gap-1.5">
            <span
              className="w-3 h-3 rounded-full"
              style={{ backgroundColor: getTimestampColor(camera.last_image_timestamp) }}
            />
            <span className="text-sm">{formatRelative(camera.last_image_timestamp)}</span>
          </div>
        );
      case 'site':
        return camera.current_site ? (
          <span className="text-sm">
            {camera.current_site.name}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'rejected':
        // The recent count, blank at zero: the number is a problem signal,
        // and a column of old setup shots would drown the few that matter.
        // The 30-day total is in the slide-out. Null (restricted viewer)
        // reads the same, they see no rejections anywhere.
        return camera.rejected_count_recent ? (
          <span className="text-sm font-medium" style={{ color: ALERT_COLOR }}>
            {camera.rejected_count_recent}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'unplaced':
        // Blank at zero, like rejected files: the number is a to-do.
        return camera.unplaced_photo_count ? (
          <span className="text-sm font-medium" style={{ color: ALERT_COLOR }}>
            {camera.unplaced_photo_count}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'location':
        return (
          <div className="flex items-center gap-1.5">
            <span
              className="w-3 h-3 rounded-full"
              style={{ backgroundColor: camera.location ? '#0f6064' : ALERT_COLOR }}
            />
            <span className="text-sm">{camera.location ? t('cameras.location.known', 'Known') : t('common.unknown', 'Unknown')}</span>
            {camera.location && (
              <a
                href={getGoogleMapsUrl(camera.location)}
                target="_blank"
                rel="noopener noreferrer"
                className="p-1 rounded hover:bg-gray-100 text-gray-400 hover:text-gray-600"
                onClick={(e) => e.stopPropagation()}
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>
        );
      case 'notes':
        return camera.notes ? (
          <span
            className="text-sm text-muted-foreground block max-w-[16rem] truncate"
            title={camera.notes}
          >
            {camera.notes}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
      case 'sim_expiry':
        return (
          <span className={`text-sm ${simExpiryClass(camera.sim_expiring)}`}>
            {formatSimExpiryStatus(camera.sim_expiry_date)}
          </span>
        );
      case 'last_maintenance':
        return camera.last_maintenance_date ? (
          <span className="text-sm">{camera.last_maintenance_date}</span>
        ) : (
          <span className="text-xs text-muted-foreground">-</span>
        );
    }
  };

  // AppLayout shows a page only once its project is selected.
  if (!currentProject) return null;

  return (
    <div className="space-y-6">
      {/* Header with title and page-level actions */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold mb-0">{t('cameras.page.title', 'Cameras')}</h1>
          <p className="text-sm text-gray-600 mt-1">
            {t('cameras.page.caption', 'Monitor camera health, battery levels, and connectivity status')}
          </p>
        </div>
        <div className="flex gap-2 self-start">
          {canAdminCurrentProject && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button className="whitespace-nowrap">
                  <Plus className="h-4 w-4 mr-2" />
                  {t('cameras.add.title', 'Add camera')}
                  <ChevronDown className="h-3.5 w-3.5 ml-1" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => setShowAddDialog(true)}>
                  <Plus className="h-4 w-4 mr-2" />
                  {t('cameras.add.single', 'Add a single camera')}
                </DropdownMenuItem>
                <DropdownMenuItem onClick={openImportDialog}>
                  <Upload className="h-4 w-4 mr-2" />
                  {t('cameras.add.fromCsv', 'Import from CSV')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
      </div>

      {/* Shared filter bar */}
      {cameras && cameras.length > 0 && (
        <div className="space-y-3">
          <FilterBar
            fields={filterFields}
            values={filterValues}
            onChange={onFilterChange}
            onClearAll={onClearAll}
            displayControls={[
              {
                key: 'columns',
                label: t('cameras.table.visibleColumns', 'Visible columns'),
                render: () => (
                  <ColumnPicker
                    prefs={cameraColumnPrefs}
                    visible={visibleColumns}
                    onChange={setVisibleColumns}
                  />
                ),
              },
            ]}
            displayValues={{}}
            onDisplayChange={() => {}}
          />
          {isFiltered && (
            <p className="text-sm text-muted-foreground">
              {t('cameras.table.shownOfTotal', '{{shown}} of {{total}} cameras', {
                shown: filteredCameras.length,
                total: cameras.length,
              })}
            </p>
          )}
        </div>
      )}

      {/* Bulk-action bar. Only renders for admins with at least one camera
          selected. Sits between the toolbar and the table, shared with the
          sites and service tables. */}
      {canAdminCurrentProject && selectedCameraIds.size > 0 && cameras && cameras.length > 0 && (
        <BulkActionBar
          summary={t('cameras.bulk.selected', '{{selected}} of {{total}} cameras selected', {
            selected: selectedCameraIds.size,
            total: cameras.length,
          })}
          onClear={clearCameraSelection}
        >
          <Button variant="outline" size="sm" onClick={() => setShowBulkAddTags(true)}>
            {t('cameras.bulk.addTags', 'Add tags')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkRemoveTags(true)}>
            {t('cameras.bulk.removeTags', 'Remove tags')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkSetSimExpiry(true)}>
            {t('cameras.bulk.setSimExpiry', 'Set SIM expiry')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkSetNotes(true)}>
            {t('cameras.bulk.setNotes', 'Set notes')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setPlanCameraIds(Array.from(selectedCameraIds))}>
            {t('cameras.bulk.planService', 'Plan service')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShowBulkDelete(true)}>
            {t('cameras.delete.open', 'Retire or delete')}
          </Button>
        </BulkActionBar>
      )}

      {/* Camera table */}
      {isLoading ? (
        <div className="flex items-center justify-center py-8">
          <p className="text-muted-foreground">{t('cameras.page.loading', 'Loading cameras...')}</p>
        </div>
      ) : cameras && cameras.length > 0 ? (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    {canAdminCurrentProject && (
                      <TableHead className="w-20">
                        {/* Every way of selecting lives in this one cell. */}
                        <div className="flex items-center gap-1">
                          <MapSelectButton onClick={() => setShowMapSelect(true)} />
                          <SelectAllCheckbox
                            visibleIds={filteredCameras.map((c) => c.id)}
                            selected={selectedCameraIds}
                            onToggle={setCameraSelection}
                            ariaLabel={t('cameras.table.selectAll', 'Select all visible cameras')}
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
                  {filteredCameras.length === 0 && (
                    <TableRow>
                      <TableCell
                        colSpan={visibleColumnDefs.length + (canAdminCurrentProject ? 1 : 0)}
                        className="text-center py-8 text-muted-foreground"
                      >
                        {t('cameras.table.noMatch', 'No cameras match your filters.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {filteredCameras.map((camera: Camera) => (
                    <TableRow
                      key={camera.id}
                      className="cursor-pointer"
                      onClick={() => handleRowClick(camera)}
                    >
                      {canAdminCurrentProject && (
                        <TableCell className="w-10 pl-12" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            aria-label={t('cameras.table.selectOne', 'Select camera {{name}}', { name: camera.name })}
                            checked={selectedCameraIds.has(camera.id)}
                            onChange={() => toggleCameraSelection(camera.id)}
                            className="w-4 h-4 cursor-pointer accent-primary"
                          />
                        </TableCell>
                      )}
                      {visibleColumnDefs.map((col) => (
                        <TableCell
                          key={col.id}
                          className={col.id === 'device_id' ? 'font-medium' : undefined}
                        >
                          {renderCameraCell(col.id, camera)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="flex items-center justify-center py-8">
          <p className="text-muted-foreground">{t('cameras.page.empty', 'No cameras registered yet.')}</p>
        </div>
      )}

      {/* Camera Detail Side Panel */}
      <CameraDetailSheet
        camera={selectedCamera}
        isOpen={showDetailSheet}
        onClose={() => {
          setShowDetailSheet(false);
          setSelectedCamera(null);
        }}
        canAdmin={canAdminCurrentProject}
        isServerAdmin={isServerAdmin}
        projectId={currentProject?.id}
        onUpdate={(updatedCamera) => setSelectedCamera(updatedCamera)}
        onDeleteRequested={(cam) => setCameraToDelete(cam)}
      />

      {/* Retire or delete one camera, requested from its detail sheet. The
          dialog stays open after the action, to show what was done. */}
      <DeleteCamerasModal
        open={cameraToDelete != null}
        onClose={() => setCameraToDelete(null)}
        cameraIds={cameraToDelete ? [cameraToDelete.id] : []}
        onDeleted={() => {
          setShowDetailSheet(false);
          setSelectedCamera(null);
        }}
      />

      {/* Bulk-edit dialogs. Suggestions for the remove dialog come from
          tags currently on the selected cameras only, so the user cannot
          accidentally type a tag that no selected camera carries. */}
      {/* Map selection, feeding the same bulk selection as the checkboxes.
          It shows the rows the table shows, so filters narrow it too. The
          position is the GPS of the camera's last health report, so cameras
          that send no reports are listed as without a location. */}
      <MapSelectDialog
        open={showMapSelect}
        onClose={() => setShowMapSelect(false)}
        rows="camera"
        items={filteredCameras.map((camera) => ({
          id: camera.id,
          label: camera.name,
          latitude: camera.location?.lat ?? null,
          longitude: camera.location?.lon ?? null,
        }))}
        initialSelected={selectedCameraIds}
        onConfirm={(on, off) => {
          setCameraSelection(off, false);
          setCameraSelection(on, true);
        }}
      />

      <BulkAddTagsDialog
        open={showBulkAddTags}
        onClose={() => setShowBulkAddTags(false)}
        title={t('cameras.bulk.addTagsTitle', {
          count: selectedCameraIds.size,
          defaultValue_one: 'Add tags to {{count}} camera',
          defaultValue_other: 'Add tags to {{count}} cameras',
        })}
        description={t('cameras.bulk.addTagsHelp', 'Tags are appended to each selected camera. Existing tags are kept and duplicates collapse.')}
        isPending={bulkAddTagsMutation.isPending}
        suggestions={tagOptions}
        onConfirm={(tags) =>
          bulkAddTagsMutation.mutate({ ids: Array.from(selectedCameraIds), tags })
        }
      />
      <BulkRemoveTagsDialog
        open={showBulkRemoveTags}
        onClose={() => setShowBulkRemoveTags(false)}
        title={t('cameras.bulk.removeTagsTitle', {
          count: selectedCameraIds.size,
          defaultValue_one: 'Remove tags from {{count}} camera',
          defaultValue_other: 'Remove tags from {{count}} cameras',
        })}
        description={t('cameras.bulk.removeTagsHelp', 'Each tag listed here is taken off every selected camera. Tags that are not present on a camera are skipped.')}
        isPending={bulkRemoveTagsMutation.isPending}
        suggestions={Array.from(
          new Set(
            (cameras || [])
              .filter((c) => selectedCameraIds.has(c.id))
              .flatMap((c) => c.tags || []),
          ),
        ).sort()}
        onConfirm={(tags) =>
          bulkRemoveTagsMutation.mutate({ ids: Array.from(selectedCameraIds), tags })
        }
      />
      <BulkSetSimExpiryDialog
        open={showBulkSetSimExpiry}
        onClose={() => setShowBulkSetSimExpiry(false)}
        title={t('cameras.bulk.setSimExpiryTitle', {
          count: selectedCameraIds.size,
          defaultValue_one: 'Set SIM expiry on {{count}} camera',
          defaultValue_other: 'Set SIM expiry on {{count}} cameras',
        })}
        description={t('cameras.bulk.setSimExpiryHelp', 'This overwrites any existing SIM expiry date on every selected camera.')}
        isPending={bulkSetSimExpiryMutation.isPending}
        onConfirm={(date) =>
          bulkSetSimExpiryMutation.mutate({ ids: Array.from(selectedCameraIds), date })
        }
      />
      {currentProject && (
        <PlanServiceDialog
          open={planCameraIds !== null}
          onClose={() => setPlanCameraIds(null)}
          projectId={currentProject.id}
          initialCameraIds={planCameraIds ?? undefined}
          isPending={planMutation.isPending}
          onConfirm={(cameraIds, fields) => planMutation.mutate({ cameraIds, fields })}
        />
      )}
      <BulkSetNotesDialog
        open={showBulkSetNotes}
        onClose={() => setShowBulkSetNotes(false)}
        title={t('cameras.bulk.setNotesTitle', {
          count: selectedCameraIds.size,
          defaultValue_one: 'Set notes on {{count}} camera',
          defaultValue_other: 'Set notes on {{count}} cameras',
        })}
        description={t('cameras.bulk.setNotesHelp', 'This replaces the notes field on every selected camera with the text below. Leave it empty to clear notes.')}
        isPending={bulkSetNotesMutation.isPending}
        onConfirm={(notes) =>
          bulkSetNotesMutation.mutate({ ids: Array.from(selectedCameraIds), notes })
        }
      />

      <DeleteCamerasModal
        open={showBulkDelete}
        onClose={() => setShowBulkDelete(false)}
        cameraIds={Array.from(selectedCameraIds)}
        onDeleted={clearCameraSelection}
      />

      {/* Add Camera Dialog (project admins) */}
      {canAdminCurrentProject && currentProject && (
        <AddCameraDialog
          open={showAddDialog}
          onClose={() => setShowAddDialog(false)}
          projectId={currentProject.id}
          projectName={currentProject.name}
        />
      )}

      {/* CSV Import Dialog (project admins) */}
      {canAdminCurrentProject && (
        <Dialog open={showImportDialog} onOpenChange={setShowImportDialog}>
          <DialogContent onClose={() => setShowImportDialog(false)} className="max-w-4xl">
            <DialogHeader>
              <DialogTitle>{t('cameras.import.title', 'Import cameras from CSV')}</DialogTitle>
              <DialogDescription>
                {t('cameras.import.description', 'Upload a CSV file to register multiple cameras at once.')}
              </DialogDescription>
            </DialogHeader>

            <div className="space-y-4 pt-1 pb-4">
              {!importResults ? (
                <>
                  {/* The examples are what the import reads, so they are not translated */}
                  {/* eslint-disable i18next/no-literal-string */}
                  <div className="bg-accent/50 p-4 rounded-md space-y-3">
                    <div className="grid grid-cols-[1fr,1.2fr] gap-x-4 items-start">
                      <div>
                        <p className="text-sm font-medium">{t('cameras.import.idsTitle', 'All you need is a list of camera IDs')}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">{t('cameras.import.idsHelp', 'A camera ID must exactly match the identifier the camera sends, usually the IMEI or serial number.')}</p>
                      </div>
                      <pre className="text-[11px] leading-relaxed bg-background p-2 rounded overflow-x-auto">
{`CameraID
860946063660255
860946063660256`}
                      </pre>
                    </div>

                    <div className="border-t border-border/50" />

                    <div className="grid grid-cols-[1fr,1.2fr] gap-x-4 items-start">
                      <div>
                        <p className="text-sm font-medium">{t('cameras.import.optionalTitle', 'Optionally add notes or a SIM expiry')}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          <Trans
                            i18nKey="cameras.import.optionalHelp"
                            defaults="Add <code>Notes</code> or <code>SimExpiryDate</code> columns. SIM expiry dates use <code>YYYY-MM-DD</code>."
                            components={{ code: <code className="bg-background px-1 rounded" /> }}
                          />
                        </p>
                      </div>
                      <pre className="text-[11px] leading-relaxed bg-background p-2 rounded overflow-x-auto">
{`CameraID,Notes,SimExpiryDate
860946063660255,,
860946063660256,Oak tree,2026-12-15`}
                      </pre>
                    </div>

                    <div className="border-t border-border/50" />

                    <div className="grid grid-cols-[1fr,1.2fr] gap-x-4 items-start">
                      <div>
                        <p className="text-sm font-medium">{t('cameras.import.extraTitle', 'Add any extra columns you like')}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">{t('cameras.import.extraHelp', 'Extra columns are stored as custom fields. Not used by the system but searchable.')}</p>
                      </div>
                      <pre className="text-[11px] leading-relaxed bg-background p-2 rounded overflow-x-auto">
{`CameraID,Notes,Habitat,Mounted on
860946063660255,,,
860946063660256,Near stream,Wetland,Pole`}
                      </pre>
                    </div>
                  </div>

                  {/* eslint-enable i18next/no-literal-string */}
                  <div
                    {...getCsvRootProps()}
                    className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${
                      isCsvDragActive
                        ? 'border-primary bg-primary/5'
                        : 'border-border hover:border-primary/50 hover:bg-accent/50'
                    }`}
                  >
                    <input {...getCsvInputProps()} />
                    {csvFile ? (
                      <div className="flex items-center justify-center gap-2">
                        <Upload className="h-5 w-5 text-primary" />
                        <span className="text-sm font-medium">{csvFile.name}</span>
                        <span className="text-xs text-muted-foreground">
                          {t('cameras.import.fileSize', '({{size}} KB)', { size: formatDecimals(csvFile.size / 1024, 1) })}
                        </span>
                      </div>
                    ) : (
                      <div>
                        <Upload className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
                        <p className="text-sm text-muted-foreground">
                          {isCsvDragActive
                            ? t('cameras.import.dropHere', 'Drop CSV file here...')
                            : t('cameras.import.dropOrBrowse', 'Drag and drop a CSV file here, or click to browse')}
                        </p>
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="space-y-4">
                  <div className="flex items-center gap-4 p-4 bg-accent/50 rounded-md">
                    <div className="flex items-center gap-2 text-green-600">
                      <CheckCircle className="h-5 w-5" />
                      <span className="font-medium">{t('cameras.import.successCount', 'Success: {{number}}', { number: importResults.success_count })}</span>
                    </div>
                    {importResults.failed_count > 0 && (
                      <div className="flex items-center gap-2 text-destructive">
                        <XCircle className="h-5 w-5" />
                        <span className="font-medium">{t('cameras.import.failedCount', 'Failed: {{number}}', { number: importResults.failed_count })}</span>
                      </div>
                    )}
                  </div>

                  <div className="max-h-96 overflow-auto border rounded-md">
                    <table className="w-full text-sm">
                      <thead className="sticky top-0 bg-accent border-b">
                        <tr>
                          <th className="text-left py-2 px-3">{t('cameras.import.row', 'Row')}</th>
                          <th className="text-left py-2 px-3">{t('cameras.column.deviceId', 'Camera ID')}</th>
                          <th className="text-left py-2 px-3">{t('cameras.column.status', 'Status')}</th>
                          <th className="text-left py-2 px-3">{t('cameras.import.message', 'Message')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {importResults.results.map((result) => (
                          <tr key={result.row_number} className="border-b hover:bg-accent/50">
                            <td className="py-2 px-3">{result.row_number}</td>
                            <td className="py-2 px-3 font-mono text-xs">{result.device_id}</td>
                            <td className="py-2 px-3">
                              {result.success ? (
                                <span className="inline-flex items-center gap-1 text-green-600">
                                  <CheckCircle className="h-4 w-4" />
                                  {t('cameras.import.rowSuccess', 'Success')}
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1 text-destructive">
                                  <XCircle className="h-4 w-4" />
                                  {t('cameras.import.rowFailed', 'Failed')}
                                </span>
                              )}
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {result.success
                                ? t('cameras.import.cameraId', 'Camera ID: {{id}}', { id: result.camera_id })
                                : result.error}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>

            <DialogFooter>
              <Button variant="outline" onClick={() => setShowImportDialog(false)}>
                {importResults ? t('common.close', 'Close') : t('common.cancel', 'Cancel')}
              </Button>
              {!importResults && (
                <Button onClick={handleImportCSV} disabled={importMutation.isPending || !csvFile}>
                  {importMutation.isPending ? (
                    <>
                      <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                      {t('cameras.import.importing', 'Importing...')}
                    </>
                  ) : (
                    <>
                      <Upload className="h-4 w-4 mr-2" />
                      {t('cameras.import.submit', 'Import')}
                    </>
                  )}
                </Button>
              )}
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
};
