/**
 * Image management admin page
 *
 * Allows project admins to view all images (including hidden),
 * bulk hide/unhide images from analysis, and permanently delete images.
 */
import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  EyeOff, Eye, Trash2, Loader2, ArrowUp, ArrowDown, ArrowUpDown,
  ChevronLeft, ChevronRight, AlertTriangle, Check, Download,
} from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { Callout } from '../../components/ui/Callout';
import { useToast } from '../../components/ui/Toaster';
import { formatFileSize } from '../../utils/file-size';
import {
  FilterBar,
  type FilterFieldDef,
  type FilterValue,
} from '../../components/ui/FilterBar';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../../lib/filter-url';
import type { AdminImageFilterParams, BulkActionTarget, EmptiedSite } from '../../api/imageAdmin';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import { ConfirmWordField } from '../../components/ui/ConfirmWordField';
import { ChoiceCards } from '../../components/ui/ChoiceCards';
import { ImpactBox } from '../../components/ui/ImpactBox';
import { apiErrorMessage } from '../../api/client';
import { statisticsApi } from '../../api/statistics';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../../components/ui/Dialog';
import {
  Table, TableHeader, TableBody, TableRow, TableHead, TableCell,
} from '../../components/ui/Table';
import { ImageDetailModal } from '../../components/ImageDetailModal';
import { AuthenticatedImage } from '../../components/AuthenticatedImage';
import { useProject } from '../../contexts/ProjectContext';
import { useModalImageNavigation } from '../../hooks/useModalImageNavigation';
import { imageAdminApi } from '../../api/imageAdmin';
import { camerasApi } from '../../api/cameras';
import { sitesApi } from '../../api/sites';
import { imagesApi } from '../../api/images';
import { bulkUploadApi } from '../../api/bulkUpload';
import { formatDateTime } from '../../utils/datetime';
import { useUnplacedPhotos } from '../../hooks/useUnplacedPhotos';
import { NO_SITE } from '../../lib/panel-links';
import { cameraFilterOptions, cameraLabel } from '../../components/deployments/format';
import { formatNumber } from '../../utils/numbers';

type SortColumn = 'filename' | 'camera_name' | 'captured_at';

const FILTER_SCHEMA: FilterSchema = {
  search: 'string',
  camera_id: 'string',
  site_id: 'string[]',
  hidden: 'string',
  verified: 'string',
  species: 'string',
  tags: 'string[]',
  date_from: 'date',
  date_to: 'date',
  liked: 'string',
  needs_review: 'string',
  origin: 'string',
  bulk_upload_job: 'string',
  min_detection_confidence: 'number',
  max_detection_confidence: 'number',
  min_classification_confidence: 'number',
  max_classification_confidence: 'number',
};

const formatPct = (lo: number, hi: number): string =>
  `${Math.round(lo * 100)}% - ${Math.round(hi * 100)}%`;

// Slider stops sit at min + k * step, so a threshold floor that is not a
// whole percent would put every stop off-grid (e.g. 61.5%, 62.5%, ...).
// Round the floor up so exact values like 75% are always selectable.
const ceilPct = (v: number): number => Math.ceil(v * 100) / 100;

const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';
const asStringArray = (v: string | string[] | undefined): string[] =>
  Array.isArray(v) ? v : [];

const SortableHeader: React.FC<{
  label: string;
  column: SortColumn;
  sort: { column: SortColumn; direction: 'asc' | 'desc' };
  onSort: (column: SortColumn) => void;
}> = ({ label, column, sort, onSort }) => {
  const isActive = sort.column === column;
  return (
    <button
      type="button"
      className="flex items-center gap-1 hover:text-foreground transition-colors -my-1"
      onClick={() => onSort(column)}
    >
      {label}
      {isActive ? (
        sort.direction === 'asc'
          ? <ArrowUp className="h-3.5 w-3.5" />
          : <ArrowDown className="h-3.5 w-3.5" />
      ) : (
        <ArrowUpDown className="h-3.5 w-3.5 opacity-30" />
      )}
    </button>
  );
};

export const ManageImagesPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;

  const [page, setPage] = useState(1);
  const [searchParams, setSearchParams] = usePersistedFilterParams('manage-images', FILTER_SCHEMA);
  const parsedFilters = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const search = asString(parsedFilters.search);
  const cameraFilter = asString(parsedFilters.camera_id);
  const siteFilter = asStringArray(parsedFilters.site_id);
  const hiddenFilter = asString(parsedFilters.hidden);
  const verifiedFilter = asString(parsedFilters.verified);
  const speciesFilter = asString(parsedFilters.species);
  const tagValues = asStringArray(parsedFilters.tags);
  const dateFrom = asString(parsedFilters.date_from);
  const dateTo = asString(parsedFilters.date_to);
  const likedFilter = asString(parsedFilters.liked);
  const needsReviewFilter = asString(parsedFilters.needs_review);
  const originFilter = asString(parsedFilters.origin);
  const bulkUploadJob = asString(parsedFilters.bulk_upload_job);
  const minDetConf = asString(parsedFilters.min_detection_confidence);
  const maxDetConf = asString(parsedFilters.max_detection_confidence);
  const minClsConf = asString(parsedFilters.min_classification_confidence);
  const maxClsConf = asString(parsedFilters.max_classification_confidence);
  const [debouncedSearch, setDebouncedSearch] = useState(search);

  const filterValues: Record<string, FilterValue> = {
    search: search || undefined,
    camera_id: cameraFilter || undefined,
    site_id: siteFilter.length > 0 ? siteFilter : undefined,
    hidden: hiddenFilter || undefined,
    verified: verifiedFilter || undefined,
    species: speciesFilter || undefined,
    tags: tagValues.length > 0 ? tagValues : undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    liked: likedFilter || undefined,
    needs_review: needsReviewFilter || undefined,
    origin: originFilter || undefined,
    bulk_upload_job: bulkUploadJob || undefined,
    min_detection_confidence: minDetConf || undefined,
    max_detection_confidence: maxDetConf || undefined,
    min_classification_confidence: minClsConf || undefined,
    max_classification_confidence: maxClsConf || undefined,
  };

  // Filter params in the AdminImageFilterParams shape, ready to send
  // to either the list endpoint or the filter-based bulk actions.
  const filterParams: AdminImageFilterParams = useMemo(() => ({
    camera_id: cameraFilter ? parseInt(cameraFilter) : undefined,
    site_id: siteFilter.length > 0 ? siteFilter.join(',') : undefined,
    start_date: dateFrom || undefined,
    end_date: dateTo || undefined,
    species: speciesFilter || undefined,
    verified: verifiedFilter || undefined,
    hidden: hiddenFilter || undefined,
    search: debouncedSearch || undefined,
    tags: tagValues.length > 0 ? tagValues.join(',') : undefined,
    liked: likedFilter || undefined,
    needs_review: needsReviewFilter || undefined,
    origin: originFilter || undefined,
    bulk_upload_job: bulkUploadJob || undefined,
    min_detection_confidence: minDetConf ? Number(minDetConf) : undefined,
    max_detection_confidence: maxDetConf ? Number(maxDetConf) : undefined,
    min_classification_confidence: minClsConf ? Number(minClsConf) : undefined,
    max_classification_confidence: maxClsConf ? Number(maxClsConf) : undefined,
  }), [cameraFilter, siteFilter, dateFrom, dateTo, speciesFilter, verifiedFilter, hiddenFilter, debouncedSearch, tagValues, likedFilter, needsReviewFilter, originFilter, bulkUploadJob, minDetConf, maxDetConf, minClsConf, maxClsConf]);

  const onFilterChange = (patch: Record<string, FilterValue>) => {
    const next = { ...filterValues, ...patch };
    setSearchParams(filtersToSearchParams(next, FILTER_SCHEMA), { replace: true });
    setPage(1);
  };
  const onClearAll = () => {
    setSearchParams(new URLSearchParams(), { replace: true });
    setPage(1);
  };

  const [sort, setSort] = useState<{ column: SortColumn; direction: 'asc' | 'desc' }>({
    column: 'captured_at',
    direction: 'desc',
  });
  const [selectedUuids, setSelectedUuids] = useState<Set<string>>(new Set());
  // Promoted from per-page selection to "every image matching the
  // current filters". When true `selectedUuids` is ignored and bulk
  // actions send the filter set instead.
  const [selectAllMatching, setSelectAllMatching] = useState(false);
  const [modalImageUuid, setModalImageUuid] = useState<string | null>(null);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState('');
  // Sites the last delete left empty; non-empty opens the delete-site offer.
  const [emptiedSites, setEmptiedSites] = useState<EmptiedSite[]>([]);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  // A zip the server has a ticket for, waiting for the user to confirm.
  const [readyDownload, setReadyDownload] = useState<
    { url: string; count: number; estimatedBytes: number | null } | null
  >(null);

  const limit = 50;


  // Debounce search input
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(timer);
  }, [search]);

  // Reset page on filter changes
  useEffect(() => {
    setPage(1);
  }, [
    debouncedSearch, cameraFilter, hiddenFilter, verifiedFilter, speciesFilter,
    tagValues.join(','), dateFrom, dateTo, likedFilter, needsReviewFilter,
    minDetConf, maxDetConf, minClsConf, maxClsConf, sort,
  ]);

  // Drop the all-matching mode whenever the filter set or project
  // changes, so the user doesn't unintentionally delete across a
  // different selection than the one they confirmed.
  useEffect(() => {
    setSelectAllMatching(false);
  }, [
    projectId, debouncedSearch, cameraFilter, hiddenFilter, verifiedFilter,
    speciesFilter, tagValues.join(','), dateFrom, dateTo, likedFilter,
    needsReviewFilter, minDetConf, maxDetConf, minClsConf, maxClsConf,
  ]);

  // Reset selection on project change
  useEffect(() => {
    setSelectedUuids(new Set());
    setPage(1);
  }, [projectId]);

  // Sort column mapping for backend
  const sortByMap: Record<SortColumn, string> = {
    filename: 'filename',
    camera_name: 'camera_name',
    captured_at: 'captured_at',
  };

  // Fetch images
  const { data: imagesData, isLoading } = useQuery({
    queryKey: ['admin-images', projectId, page, filterParams, sort],
    queryFn: () =>
      imageAdminApi.getAll({
        project_id: projectId!,
        page,
        limit,
        sort_by: sortByMap[sort.column],
        sort_dir: sort.direction,
        ...filterParams,
      }),
    enabled: projectId !== undefined,
  });

  // Fetch cameras for filter
  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled: projectId !== undefined,
  });

  // Fetch sites for the Site filter
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId!),
    enabled: projectId !== undefined,
  });

  // Photos without a site: "No site" in the Sites filter, offered while
  // there are any and kept while chosen, as on the Images page. A link from
  // a camera's "photos have no site yet" line lands here with it set.
  const unplaced = useUnplacedPhotos(projectId);
  const offerNoSite = !!unplaced || siteFilter.includes(NO_SITE);

  // Fetch species for filter
  const { data: speciesOptions } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: projectId !== undefined,
  });

  // Fetch site tag options. Tags describe the place, so they live on the site;
  // the filter resolves images via their deployment.
  const { data: tagOptions } = useQuery({
    queryKey: ['site-tags', projectId],
    queryFn: () => sitesApi.getTags(projectId!),
    enabled: projectId !== undefined,
  });

  // Overview drives date-range bounds
  const { data: overview } = useQuery({
    queryKey: ['statistics', 'overview', projectId],
    queryFn: () => statisticsApi.getOverview(projectId),
    enabled: projectId !== undefined,
  });

  // When scoped to one bulk upload (the "Review in curation" link), look up the
  // job so its filter chip can name the folder you uploaded rather than the
  // generic word "Bulk upload" (which would collide with the Source filter).
  const { data: bulkJob } = useQuery({
    queryKey: ['bulk-upload-job', projectId, bulkUploadJob],
    queryFn: () => bulkUploadApi.get(projectId!, bulkUploadJob),
    enabled: projectId !== undefined && !!bulkUploadJob,
  });

  // Every bulk action reports its failure, or the page looks like nothing
  // happened. The delete confirm dialog stays open on purpose so a retry
  // keeps the selection and the typed confirmation.
  const hideMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.bulkHide(projectId!, target),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      queryClient.invalidateQueries({ queryKey: ['images'] });
      queryClient.invalidateQueries({ queryKey: ['statistics'] });
      setSelectedUuids(new Set());
      setSelectAllMatching(false);
      setSuccessMessage(t('curation.hide.done', {
        count: result.success_count, written: formatNumber(result.success_count),
        defaultValue_one: '{{written}} image hidden from analysis',
        defaultValue_other: '{{written}} images hidden from analysis',
      }));
      setTimeout(() => setSuccessMessage(null), 3000);
    },
    onError: (error) => toast.error(t('curation.hide.failed', 'Could not hide the images. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  const unhideMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.bulkUnhide(projectId!, target),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      queryClient.invalidateQueries({ queryKey: ['images'] });
      queryClient.invalidateQueries({ queryKey: ['statistics'] });
      setSelectedUuids(new Set());
      setSelectAllMatching(false);
      setSuccessMessage(t('curation.restore.done', {
        count: result.success_count, written: formatNumber(result.success_count),
        defaultValue_one: '{{written}} image restored to analysis',
        defaultValue_other: '{{written}} images restored to analysis',
      }));
      setTimeout(() => setSuccessMessage(null), 3000);
    },
    onError: (error) => toast.error(t('curation.restore.failed', 'Could not restore the images. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  // Keep in sync with BULK_DELETE_MAX_IMAGES in the API. Each request
  // deletes at most this many images so it finishes inside the proxy
  // timeout; the loop below repeats until everything is gone.
  const BULK_DELETE_BATCH = 500;
  const [deleteProgress, setDeleteProgress] = useState<number | null>(null);
  // 'photos' replaces the photo files with the privacy placeholder and keeps
  // the records, 'all' deletes the images and their records. Photos only is
  // the default because a wrong photos-only delete can be followed by the
  // full one, while a wrong full delete cannot be undone.
  const [deleteMode, setDeleteMode] = useState<'all' | 'photos'>('photos');
  const keepRecords = deleteMode === 'photos';
  // One way out of the dialog, so every close (cancel, X, backdrop, done)
  // forgets the typed word and the chosen mode alike.
  const closeDeleteDialog = () => {
    setShowDeleteConfirm(false);
    setDeleteConfirmText('');
    setDeleteMode('photos');
  };

  const deleteMutation = useMutation({
    mutationFn: async (target: BulkActionTarget) => {
      let total = 0;
      const emptied = new Map<number, EmptiedSite>();
      const collect = (result: { success_count: number; emptied_sites?: EmptiedSite[] }) => {
        total += result.success_count;
        (result.emptied_sites ?? []).forEach((s) => emptied.set(s.id, s));
        setDeleteProgress(total);
      };
      if (target.image_uuids) {
        for (let i = 0; i < target.image_uuids.length; i += BULK_DELETE_BATCH) {
          collect(await imageAdminApi.bulkDelete(projectId!, {
            image_uuids: target.image_uuids.slice(i, i + BULK_DELETE_BATCH),
          }, keepRecords));
        }
      } else {
        // Filters target. Deleted (or already replaced) images stop matching
        // the filters, so the same request repeats until a response comes
        // back under the cap.
        for (;;) {
          const result = await imageAdminApi.bulkDelete(projectId!, target, keepRecords);
          collect(result);
          if (result.success_count < BULK_DELETE_BATCH) break;
        }
      }
      return { total, emptied: Array.from(emptied.values()) };
    },
    onSuccess: ({ total, emptied }) => {
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      queryClient.invalidateQueries({ queryKey: ['images'] });
      queryClient.invalidateQueries({ queryKey: ['statistics'] });
      setSelectedUuids(new Set());
      setSelectAllMatching(false);
      closeDeleteDialog();
      setDeleteProgress(null);
      setSuccessMessage(
        keepRecords
          ? t('curation.delete.photosDone', {
              count: total, written: formatNumber(total),
              defaultValue_one: '{{written}} photo removed, record kept',
              defaultValue_other: '{{written}} photos removed, records kept',
            })
          : t('curation.delete.allDone', {
              count: total, written: formatNumber(total),
              defaultValue_one: '{{written}} image permanently deleted',
              defaultValue_other: '{{written}} images permanently deleted',
            }),
      );
      setTimeout(() => setSuccessMessage(null), 3000);
      setEmptiedSites(emptied);
    },
    onError: (error) => {
      // Earlier batches may have deleted already, refresh what the user sees.
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      setDeleteProgress(null);
      toast.error(t('curation.delete.failed', 'Could not delete the images. {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // The offer that follows a delete which left sites without cameras or
  // images. Explicit confirmation, never automatic, because sites carry
  // names, tags and rule references. Each site is tried on its own, so one
  // failure keeps only that site in the dialog for a retry.
  const deleteEmptiedSitesMutation = useMutation({
    mutationFn: async (sites: EmptiedSite[]) => {
      const results = await Promise.allSettled(
        sites.map((site) => sitesApi.remove(projectId!, site.id)),
      );
      const deleted = sites.filter((_, i) => results[i].status === 'fulfilled');
      const failed = sites.filter((_, i) => results[i].status === 'rejected');
      return { deleted, failed };
    },
    onSuccess: ({ deleted, failed }) => {
      queryClient.invalidateQueries({ queryKey: ['sites'] });
      queryClient.invalidateQueries({ queryKey: ['site-tags'] });
      setEmptiedSites(failed);
      if (deleted.length > 0) {
        toast.success(t('curation.emptied.deleted', {
          count: deleted.length,
          defaultValue_one: 'Empty site deleted',
          defaultValue_other: '{{count}} empty sites deleted',
        }));
        // A deleted site must not linger in the site filter as a bare id.
        const deletedIds = new Set(deleted.map((s) => String(s.id)));
        const remaining = siteFilter.filter((id) => !deletedIds.has(id));
        if (remaining.length !== siteFilter.length) {
          onFilterChange({ site_id: remaining.length > 0 ? remaining : undefined });
        }
      }
      if (failed.length > 0) {
        toast.error(failed.length === 1
          ? t('curation.emptied.oneFailed', 'Could not delete "{{name}}"', { name: failed[0].name })
          : t('curation.emptied.someFailed', {
              count: failed.length,
              defaultValue_one: 'Could not delete {{count}} site',
              defaultValue_other: 'Could not delete {{count}} sites',
            }));
      }
    },
    onError: (error) => {
      toast.error(t('curation.emptied.failed', 'Could not delete the site, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const downloadMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.downloadTicket(projectId!, target),
    // Ask first: how many photos and about how large. The download then
    // starts in the user's own click on Download, startReadyDownload.
    onSuccess: (ready) => setReadyDownload(ready),
    onError: (error) => toast.error(t('curation.download.failed', 'Could not download the images. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  // Runs inside the click on Download, so Chrome counts it as the user's own
  // download. A download a page starts by itself after a request, Chrome can
  // hold behind an icon in the address bar. `download` keeps this page in
  // place also when the server answers with an error.
  const startReadyDownload = () => {
    if (!readyDownload) return;
    const a = document.createElement('a');
    a.href = readyDownload.url;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
    const { count } = readyDownload;
    toast.success(t('curation.download.started', {
      count, written: formatNumber(count),
      defaultValue_one: 'Download started, {{written}} photo',
      defaultValue_other: 'Download started, {{written}} photos',
    }));
    setReadyDownload(null);
  };

  const isMutating =
    hideMutation.isPending
    || unhideMutation.isPending
    || deleteMutation.isPending
    || downloadMutation.isPending;

  // Build the target a bulk action should send, branching on whether
  // the user promoted to "all matching" or stuck with the per-page set.
  const buildBulkTarget = useCallback((): BulkActionTarget => {
    if (selectAllMatching) {
      return { filters: filterParams };
    }
    return { image_uuids: Array.from(selectedUuids) };
  }, [selectAllMatching, filterParams, selectedUuids]);

  // Selection helpers
  const currentPageUuids = useMemo(
    () => imagesData?.items.map((img) => img.uuid) ?? [],
    [imagesData],
  );

  const allOnPageSelected = currentPageUuids.length > 0 && currentPageUuids.every((uuid) => selectedUuids.has(uuid));
  const someOnPageSelected = currentPageUuids.some((uuid) => selectedUuids.has(uuid));

  const toggleSelectAll = () => {
    // Toggling the page-header checkbox while in all-matching mode
    // drops the all-matching state entirely. Easiest mental model.
    if (selectAllMatching) {
      setSelectAllMatching(false);
      setSelectedUuids(new Set());
      return;
    }
    setSelectedUuids((prev) => {
      const next = new Set(prev);
      if (allOnPageSelected) {
        currentPageUuids.forEach((uuid) => next.delete(uuid));
      } else {
        currentPageUuids.forEach((uuid) => next.add(uuid));
      }
      return next;
    });
  };

  const toggleSelect = (uuid: string) => {
    // Once the user touches an individual checkbox, they're back in
    // per-page mode and the all-matching banner state goes away.
    if (selectAllMatching) {
      setSelectAllMatching(false);
      setSelectedUuids(new Set([uuid]));
      return;
    }
    setSelectedUuids((prev) => {
      const next = new Set(prev);
      if (next.has(uuid)) {
        next.delete(uuid);
      } else {
        next.add(uuid);
      }
      return next;
    });
  };

  const handleSort = (column: SortColumn) => {
    setSort((prev) => ({
      column,
      direction: prev.column === column && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  };

  const totalPages = imagesData?.pages ?? 1;
  const effectiveSelectionCount = selectAllMatching
    ? (imagesData?.total ?? 0)
    : selectedUuids.size;

  // Image navigation within modal. The hook keeps navigation alive when
  // the open image drops out of the refetched list, see its docstring.
  const modalNavigation = useModalImageNavigation({
    uuids: currentPageUuids,
    selectedUuid: modalImageUuid,
    onSelect: setModalImageUuid,
  });

  // Inline: Search, then the same three as the Images page in the same
  // order, so the two image pages read alike. Everything else is in More.
  const filterFields: FilterFieldDef[] = [
    {
      kind: 'search',
      key: 'search',
      label: t('common.search', 'Search'),
      placeholder: t('curation.filter.searchFilename', 'Search filename'),
    },
    {
      kind: 'select',
      key: 'species',
      // "Labels", not "Species": the list includes Empty, Person, and
      // Vehicle, same as the images page
      label: t('images.filter.labels', 'Labels'),
      options: (speciesOptions ?? []).map((s) => ({
        value: String(s.value),
        label: String(s.label),
      })),
    },
    {
      kind: 'date-range',
      fromKey: 'date_from',
      toKey: 'date_to',
      label: t('images.filter.dateRange', 'Date range'),
      minDate: overview?.first_image_date,
      maxDate: overview?.last_image_date,
    },
    {
      kind: 'multi-select',
      key: 'site_id',
      label: t('images.filter.sites', 'Sites'),
      options: [
        ...(sites ?? []).map((s) => ({ value: String(s.id), label: s.name })),
        ...(offerNoSite ? [{ value: NO_SITE, label: t('images.filter.noSite', 'No site') }] : []),
      ],
      placeholder: t('images.filter.allSites', 'All sites'),
      summary: (n) => t('images.filter.sitesCount', {
          count: n,
          defaultValue_one: '{{count}} site',
          defaultValue_other: '{{count}} sites',
        }),
    },
    {
      kind: 'multi-select',
      key: 'tags',
      label: t('images.filter.siteTags', 'Site tags'),
      options: (tagOptions ?? []).map((tag) => ({ label: tag, value: tag })),
      placeholder: t('images.filter.anyTags', 'Any tags'),
      summary: (n) => t('images.filter.siteTagsCount', {
          count: n,
          defaultValue_one: '{{count}} tag',
          defaultValue_other: '{{count}} tags',
        }),
      primary: false,
    },
    {
      kind: 'select',
      key: 'camera_id',
      label: t('curation.filter.camera', 'Camera'),
      options: cameraFilterOptions(cameras ?? [], [cameraFilter]),
      primary: false,
    },
    {
      kind: 'select',
      key: 'hidden',
      label: t('curation.filter.visibility', 'Visibility'),
      primary: false,
      options: [
        { value: 'false', label: t('curation.filter.visible', 'Visible') },
        { value: 'true', label: t('curation.filter.hidden', 'Hidden') },
      ],
    },
    {
      kind: 'select',
      key: 'verified',
      label: t('images.filter.verification', 'Verification'),
      primary: false,
      options: [
        { value: 'true', label: t('images.filter.verifiedYes', 'Verified') },
        { value: 'false', label: t('images.filter.verifiedNo', 'Unverified') },
      ],
    },
    {
      kind: 'select',
      key: 'liked',
      label: t('images.filter.liked', 'Liked'),
      primary: false,
      options: [
        { value: 'true', label: t('images.filter.likedYes', 'Liked') },
        { value: 'false', label: t('images.filter.likedNo', 'Not liked') },
      ],
    },
    {
      kind: 'select',
      key: 'needs_review',
      label: t('images.filter.review', 'Review'),
      primary: false,
      options: [
        { value: 'true', label: t('images.filter.reviewYes', 'Needs review') },
        { value: 'false', label: t('images.filter.reviewNo', 'No review needed') },
      ],
    },
    {
      kind: 'select',
      key: 'origin',
      label: t('images.filter.source', 'Source'),
      primary: false,
      options: [
        { value: 'live', label: t('images.filter.sourceLive', 'Live (camera)') },
        { value: 'bulk', label: t('images.filter.sourceBulk', 'Bulk upload') },
      ],
    },
    {
      kind: 'range',
      minKey: 'min_detection_confidence',
      maxKey: 'max_detection_confidence',
      label: t('images.filter.detectionConfidence', 'Detection confidence'),
      min: ceilPct(selectedProject?.detection_threshold ?? 0),
      max: 1,
      step: 0.01,
      format: formatPct,
      chipPrefix: t('images.filter.detectionChip', 'Detection'),
      primary: false,
    },
    {
      kind: 'range',
      minKey: 'min_classification_confidence',
      maxKey: 'max_classification_confidence',
      label: t('images.filter.classificationConfidence', 'Classification confidence'),
      min: ceilPct(selectedProject?.classification_thresholds?.default ?? 0),
      max: 1,
      step: 0.01,
      format: formatPct,
      chipPrefix: t('images.filter.classificationChip', 'Classification'),
      primary: false,
    },
    // Scoped to one bulk upload (set by the "Review in curation" link). Only
    // present when active, so it shows as a normal filter chip (cleared by its
    // cross or "Clear all") instead of a bespoke banner. The chip names the
    // uploaded folder so it reads as one specific import, not the whole "Bulk
    // upload" category (which is the Source filter). Falls back while loading.
    ...(bulkUploadJob
      ? [{
          kind: 'select' as const,
          key: 'bulk_upload_job',
          label: t('curation.filter.bulkUpload', 'Bulk upload'),
          primary: false,
          options: [{
            value: bulkUploadJob,
            label: bulkJob?.original_filename || t('curation.filter.oneBulkUpload', 'One bulk upload'),
          }],
        }]
      : []),
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold">{t('curation.title', 'Curation')}</h1>
        <p className="text-muted-foreground mt-1">
          {t('curation.description', 'Hide, download, or delete images in this project')}
        </p>
      </div>

      {/* Success message */}
      {successMessage && (
        <Callout variant="success">{successMessage}</Callout>
      )}


      <FilterBar
        fields={filterFields}
        values={filterValues}
        onChange={onFilterChange}
        onClearAll={onClearAll}
      />

      {/* Promotion banner. Shows up when the user has ticked every
          image on the page and there's more on other pages. Clicking
          promotes from "this page" to "all images matching filters". */}
      {!selectAllMatching
        && allOnPageSelected
        && (imagesData?.total ?? 0) > currentPageUuids.length && (
        <div className="flex items-center justify-between gap-3 p-3 bg-secondary/50 border rounded-md">
          <span className="text-sm">
            {t('curation.selection.page', 'All {{number}} on this page are selected.', { number: currentPageUuids.length })}
          </span>
          <Button
            variant="link"
            size="sm"
            onClick={() => {
              setSelectAllMatching(true);
              setSelectedUuids(new Set());
            }}
          >
            {t('curation.selection.selectMatching', 'Select all {{number}} matching the filters', { number: formatNumber(imagesData?.total ?? 0) })}
          </Button>
        </div>
      )}

      {/* Bulk action bar */}
      {(selectAllMatching || selectedUuids.size > 0) && (
        <div className="flex items-center gap-3 p-3 bg-muted rounded-md flex-wrap">
          <span className="text-sm font-medium">
            {selectAllMatching
              ? t('curation.selection.matching', {
                  count: imagesData?.total ?? 0, written: formatNumber(imagesData?.total ?? 0),
                  defaultValue_one: 'All {{written}} matching image selected',
                  defaultValue_other: 'All {{written}} matching images selected',
                })
              : t('curation.selection.selected', {
                  count: selectedUuids.size, written: formatNumber(selectedUuids.size),
                  defaultValue_one: '{{written}} image selected',
                  defaultValue_other: '{{written}} images selected',
                })}
          </span>
          {selectAllMatching && (
            <button
              type="button"
              onClick={() => setSelectAllMatching(false)}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              {t('common.clear', 'Clear')}
            </button>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={() => hideMutation.mutate(buildBulkTarget())}
            disabled={isMutating}
          >
            {hideMutation.isPending ? (
              <Loader2 className="h-4 w-4 mr-1 animate-spin" />
            ) : (
              <EyeOff className="h-4 w-4 mr-1" />
            )}
            {t('curation.hide.button', 'Hide from analysis')}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => unhideMutation.mutate(buildBulkTarget())}
            disabled={isMutating}
          >
            {unhideMutation.isPending ? (
              <Loader2 className="h-4 w-4 mr-1 animate-spin" />
            ) : (
              <Eye className="h-4 w-4 mr-1" />
            )}
            {t('curation.restore.button', 'Show in analysis')}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => downloadMutation.mutate(buildBulkTarget())}
            disabled={isMutating}
            title={t('curation.download.hint', 'Download a zip of the selected photos, up to 20,000 at a time, in a folder per site. They carry the same privacy blur as everywhere else in the app.')}
          >
            {downloadMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 mr-1 animate-spin" />
                {t('curation.download.preparing', 'Preparing...')}
              </>
            ) : (
              <>
                <Download className="h-4 w-4 mr-1" />
                {t('curation.download.button', 'Download zip')}
              </>
            )}
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => setShowDeleteConfirm(true)}
            disabled={isMutating}
          >
            <Trash2 className="h-4 w-4 mr-1" />
            {t('curation.delete.button', 'Delete permanently')}
          </Button>
        </div>
      )}

      {/* Table */}
      {isLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </div>
      ) : !imagesData?.items.length ? (
        <div className="text-center py-12 text-muted-foreground">
          {t('curation.empty', 'No images found')}
        </div>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-10">
                <input
                  type="checkbox"
                  checked={selectAllMatching || allOnPageSelected}
                  ref={(el) => {
                    if (el) el.indeterminate = !selectAllMatching && someOnPageSelected && !allOnPageSelected;
                  }}
                  onChange={toggleSelectAll}
                  className="w-4 h-4 rounded accent-primary cursor-pointer"
                />
              </TableHead>
              <TableHead className="w-16">{t('curation.column.thumbnail', 'Thumb')}</TableHead>
              <TableHead>
                <SortableHeader label={t('curation.column.filename', 'Filename')} column="filename" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead>{t('curation.column.site', 'Site')}</TableHead>
              <TableHead>
                <SortableHeader label={t('curation.column.camera', 'Camera')} column="camera_name" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead>
                <SortableHeader label={t('curation.column.date', 'Date')} column="captured_at" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead className="w-12 text-center">{t('curation.column.verified', 'Verified')}</TableHead>
              <TableHead className="w-12 text-center">{t('curation.column.hidden', 'Hidden')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {imagesData.items.map((image) => (
              <TableRow
                key={image.uuid}
                className={`cursor-pointer ${image.is_hidden ? 'opacity-50 bg-muted/50' : ''}`}
                onClick={(e) => {
                  // Don't open modal if clicking checkbox
                  if ((e.target as HTMLElement).closest('input[type="checkbox"]')) return; // eslint-disable-line i18next/no-literal-string
                  setModalImageUuid(image.uuid);
                }}
              >
                <TableCell onClick={(e) => e.stopPropagation()}>
                  <input
                    type="checkbox"
                    checked={selectAllMatching || selectedUuids.has(image.uuid)}
                    onChange={() => toggleSelect(image.uuid)}
                    className="w-4 h-4 rounded accent-primary cursor-pointer"
                  />
                </TableCell>
                <TableCell>
                  {image.thumbnail_url ? (
                    <AuthenticatedImage
                      src={image.thumbnail_url}
                      alt=""
                      className="h-10 w-14 object-cover rounded"
                      fallback={<div className="h-10 w-14 bg-muted rounded" />}
                    />
                  ) : (
                    <div className="h-10 w-14 bg-muted rounded" />
                  )}
                </TableCell>
                <TableCell className="font-mono text-xs max-w-[200px] truncate">
                  {image.filename}
                </TableCell>
                <TableCell className="text-sm">{image.site_name ?? '—'}</TableCell>
                <TableCell className="text-sm">{cameraLabel(image.camera_name)}</TableCell>
                <TableCell className="text-sm whitespace-nowrap">
                  {formatDateTime(image.captured_at)}
                </TableCell>
                <TableCell className="text-center">
                  {image.is_verified && (
                    <Check className="h-4 w-4 inline-block" style={{ color: '#0f6064' }} />
                  )}
                </TableCell>
                <TableCell className="text-center">
                  {image.is_hidden && (
                    <EyeOff className="h-4 w-4 inline-block" style={{ color: '#0f6064' }} />
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      {/* Pagination */}
      {imagesData && imagesData.pages > 1 && (
        <div className="flex items-center justify-between">
          <p className="text-sm text-muted-foreground">
            {t('curation.page.showing', {
              count: imagesData.total,
              from: formatNumber((page - 1) * limit + 1),
              to: formatNumber(Math.min(page * limit, imagesData.total)),
              written: formatNumber(imagesData.total),
              defaultValue_one: 'Showing {{from}}-{{to}} of {{written}} image',
              defaultValue_other: 'Showing {{from}}-{{to}} of {{written}} images',
            })}
          </p>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1}
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="text-sm">
              {t('curation.page.number', 'Page {{page}} of {{total}}', { page: formatNumber(page), total: formatNumber(totalPages) })}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={page >= totalPages}
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </div>
      )}

      {/* Image detail modal */}
      {modalImageUuid && (
        <ImageDetailModal
          imageUuid={modalImageUuid}
          allImageUuids={currentPageUuids}
          isOpen={!!modalImageUuid}
          onClose={() => setModalImageUuid(null)}
          onPrevious={modalNavigation.goPrevious}
          onNext={modalNavigation.goNext}
          onOpenImage={setModalImageUuid}
          hasPrevious={modalNavigation.hasPrevious}
          hasNext={modalNavigation.hasNext}
        />
      )}

      {/* Delete confirmation dialog */}
      <Dialog open={showDeleteConfirm} onOpenChange={(open) => {
        if (deleteMutation.isPending) return;
        if (open) setShowDeleteConfirm(true); else closeDeleteDialog();
      }}>
        <DialogContent onClose={() => {
          if (!deleteMutation.isPending) closeDeleteDialog();
        }}>
          <DialogHeader>
            <div className="flex items-center gap-2 text-destructive">
              <AlertTriangle className="h-5 w-5" />
              <DialogTitle>{t('curation.delete.title', 'Delete images permanently')}</DialogTitle>
            </div>
            <DialogDescription>
              {t('curation.delete.warning', {
                count: effectiveSelectionCount, written: formatNumber(effectiveSelectionCount),
                defaultValue_one: 'This action cannot be undone. It applies to {{written}} image.',
                defaultValue_other: 'This action cannot be undone. It applies to {{written}} images.',
              })}
            </DialogDescription>
          </DialogHeader>

          {/* What goes. Photos only keeps the rows, so counts, alerts and
              camera status stay as they are; the photo becomes a placeholder
              that says what it showed. */}
          <ChoiceCards
            name="delete-mode"
            ariaLabel={t('curation.delete.what', 'What to delete')}
            value={deleteMode}
            onChange={setDeleteMode}
            disabled={deleteMutation.isPending}
            options={[
              {
                value: 'photos',
                title: t('curation.delete.photosTitle', 'Delete photos, keep records'),
                detail: t('curation.delete.photosDetail', 'Each photo becomes a placeholder that says what it showed. Detections, observations and counts stay.'),
              },
              {
                value: 'all',
                title: t('curation.delete.allTitle', 'Delete photos and records'),
                detail: t('curation.delete.allDetail', 'The images disappear from everywhere, including counts and statistics.'),
              },
            ]}
          />

          <ImpactBox
            sections={[
              {
                heading: t('curation.delete.impactHeading', 'This will delete'),
                bullets: keepRecords
                  ? [t('curation.delete.impactPhotos', {
                      count: effectiveSelectionCount, written: formatNumber(effectiveSelectionCount),
                      defaultValue_one: 'the photo and thumbnail files of {{written}} image',
                      defaultValue_other: 'the photo and thumbnail files of {{written}} images',
                    })]
                  : [
                      t('curation.delete.impactImages', {
                        count: effectiveSelectionCount, written: formatNumber(effectiveSelectionCount),
                        defaultValue_one: '{{written}} image and its files',
                        defaultValue_other: '{{written}} images and their files',
                      }),
                      t('curation.delete.impactDetections', 'all associated detections and classifications'),
                      t('curation.delete.impactObservations', 'all human observations'),
                      t('curation.delete.impactFiles', 'all crop and thumbnail files'),
                    ],
              },
            ]}
          />

          <ConfirmWordField
            word="DELETE"
            value={deleteConfirmText}
            onChange={setDeleteConfirmText}
            disabled={deleteMutation.isPending}
          />

          <DialogFooter className="mt-4">
            <Button
              variant="outline"
              onClick={closeDeleteDialog}
              disabled={deleteMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              disabled={deleteConfirmText !== 'DELETE' || deleteMutation.isPending}
              onClick={() => deleteMutation.mutate(buildBulkTarget())}
            >
              {deleteMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {deleteProgress !== null && effectiveSelectionCount > BULK_DELETE_BATCH
                    ? t('curation.delete.progress', 'Deleting {{done}} of {{total}}', {
                        done: formatNumber(deleteProgress),
                        total: formatNumber(effectiveSelectionCount),
                      })
                    : t('curation.delete.deleting', 'Deleting...')}
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4 mr-2" />
                  {keepRecords
                    ? t('curation.delete.confirmPhotos', {
                        count: effectiveSelectionCount, written: formatNumber(effectiveSelectionCount),
                        defaultValue_one: 'Delete {{written}} photo, keep record',
                        defaultValue_other: 'Delete {{written}} photos, keep records',
                      })
                    : t('curation.delete.confirmAll', {
                        count: effectiveSelectionCount, written: formatNumber(effectiveSelectionCount),
                        defaultValue_one: 'Delete {{written}} image',
                        defaultValue_other: 'Delete {{written}} images',
                      })}
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={readyDownload !== null}
        onClose={() => setReadyDownload(null)}
        onConfirm={startReadyDownload}
        title={t('curation.download.title', {
          count: readyDownload?.count ?? 0, written: formatNumber(readyDownload?.count ?? 0),
          defaultValue_one: 'Download {{written}} photo?',
          defaultValue_other: 'Download {{written}} photos?',
        })}
        body={readyDownload && (
          <>
            {readyDownload.estimatedBytes !== null
              ? t('curation.download.size', 'The zip will be about {{size}}, with a folder per site.', { size: formatFileSize(readyDownload.estimatedBytes) })
              : t('curation.download.sizeUnknown', 'The zip has a folder per site.')}
            {/* Only for a zip that takes a while. Without an estimate, say it anyway. */}
            {(readyDownload.estimatedBytes === null || readyDownload.estimatedBytes >= 1024 ** 3) && (
              <> {t('curation.download.large', 'A large zip can take a long time. Keep the browser open until it is done; if the connection drops, the download starts over.')}</>
            )}
          </>
        )}
        confirmLabel={t('curation.download.confirm', 'Download')}
      />

      {/* Offer to delete sites the delete just emptied */}
      <ConfirmDialog
        open={emptiedSites.length > 0}
        onClose={() => {
          if (!deleteEmptiedSitesMutation.isPending) setEmptiedSites([]);
        }}
        onConfirm={() => deleteEmptiedSitesMutation.mutate(emptiedSites)}
        title={t('curation.emptied.title', {
          count: emptiedSites.length,
          defaultValue_one: 'Site is now empty',
          defaultValue_other: 'Sites are now empty',
        })}
        body={
          t('curation.emptied.body', {
            count: emptiedSites.length,
            names: emptiedSites.map((s) => `"${s.name}"`).join(', '),
            defaultValue_one: '{{names}} has no cameras and no images left. Delete the site too? If a camera sends from that spot again, a new site is made.',
            defaultValue_other: '{{names}} have no cameras and no images left. Delete them too? If a camera sends from those spots again, new sites are made.',
          })
        }
        confirmLabel={t('curation.emptied.confirm', {
          count: emptiedSites.length,
          defaultValue_one: 'Delete site',
          defaultValue_other: 'Delete {{count}} sites',
        })}
        cancelLabel={t('curation.emptied.keep', 'Keep')}
        variant="destructive"
        focusCancel
        isPending={deleteEmptiedSitesMutation.isPending}
      />
    </div>
  );
};
