/**
 * Image management admin page
 *
 * Allows project admins to view all images (including hidden),
 * bulk hide/unhide images from analysis, and permanently delete images.
 */
import React, { useState, useEffect, useMemo, useCallback } from 'react';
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
  const queryClient = useQueryClient();
  const toast = useToast();

  // Every bulk action reports its failure, or the page looks like nothing
  // happened. The delete confirm dialog stays open on purpose so a retry
  // keeps the selection and the typed confirmation.
  const reportActionError = (verb: string) => (error: any) => {
    toast.error(`Could not ${verb} the images. ${error.response?.data?.detail || error.message}`);
  };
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

  // Mutations
  const hideMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.bulkHide(projectId!, target),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      queryClient.invalidateQueries({ queryKey: ['images'] });
      queryClient.invalidateQueries({ queryKey: ['statistics'] });
      setSelectedUuids(new Set());
      setSelectAllMatching(false);
      setSuccessMessage(`${result.success_count} image(s) hidden from analysis`);
      setTimeout(() => setSuccessMessage(null), 3000);
    },
    onError: reportActionError('hide'),
  });

  const unhideMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.bulkUnhide(projectId!, target),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      queryClient.invalidateQueries({ queryKey: ['images'] });
      queryClient.invalidateQueries({ queryKey: ['statistics'] });
      setSelectedUuids(new Set());
      setSelectAllMatching(false);
      setSuccessMessage(`${result.success_count} image(s) restored to analysis`);
      setTimeout(() => setSuccessMessage(null), 3000);
    },
    onError: reportActionError('restore'),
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
          ? `${total} photo(s) removed, records kept`
          : `${total} image(s) permanently deleted`,
      );
      setTimeout(() => setSuccessMessage(null), 3000);
      setEmptiedSites(emptied);
    },
    onError: (error: any) => {
      // Earlier batches may have deleted already, refresh what the user sees.
      queryClient.invalidateQueries({ queryKey: ['admin-images'] });
      setDeleteProgress(null);
      reportActionError('delete')(error);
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
        toast.success(deleted.length === 1 ? 'Empty site deleted' : `${deleted.length} empty sites deleted`);
        // A deleted site must not linger in the site filter as a bare id.
        const deletedIds = new Set(deleted.map((s) => String(s.id)));
        const remaining = siteFilter.filter((id) => !deletedIds.has(id));
        if (remaining.length !== siteFilter.length) {
          onFilterChange({ site_id: remaining.length > 0 ? remaining : undefined });
        }
      }
      if (failed.length > 0) {
        toast.error(failed.length === 1
          ? `Could not delete "${failed[0].name}"`
          : `Could not delete ${failed.length} sites`);
      }
    },
    onError: (error: any) => {
      toast.error(`Could not delete the site (${error.response?.data?.detail || error.message})`);
    },
  });

  const downloadMutation = useMutation({
    mutationFn: (target: BulkActionTarget) => imageAdminApi.downloadTicket(projectId!, target),
    // Ask first: how many photos and about how large. The download then
    // starts in the user's own click on Download, startReadyDownload.
    onSuccess: (ready) => setReadyDownload(ready),
    onError: reportActionError('download'),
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
    toast.success(`Download started, ${formatNumber(count)} photo${count === 1 ? '' : 's'}`);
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
      label: 'Search',
      placeholder: 'Search filename',
    },
    {
      kind: 'select',
      key: 'species',
      // "Labels", not "Species": the list includes Empty, Person, and
      // Vehicle, same as the images page
      label: 'Labels',
      options: (speciesOptions ?? []).map((s) => ({
        value: String(s.value),
        label: String(s.label),
      })),
    },
    {
      kind: 'date-range',
      fromKey: 'date_from',
      toKey: 'date_to',
      label: 'Date range',
      minDate: overview?.first_image_date,
      maxDate: overview?.last_image_date,
    },
    {
      kind: 'multi-select',
      key: 'site_id',
      label: 'Sites',
      options: [
        ...(sites ?? []).map((s) => ({ value: String(s.id), label: s.name })),
        ...(offerNoSite ? [{ value: NO_SITE, label: 'No site' }] : []),
      ],
      placeholder: 'All sites',
      summary: (n) => `${n} sites`,
    },
    {
      kind: 'multi-select',
      key: 'tags',
      label: 'Site tags',
      options: (tagOptions ?? []).map((t) => ({ label: t, value: t })),
      placeholder: 'Any tags',
      summary: (n) => `${n} tags`,
      primary: false,
    },
    {
      kind: 'select',
      key: 'camera_id',
      label: 'Camera',
      options: cameraFilterOptions(cameras ?? [], [cameraFilter]),
      primary: false,
    },
    {
      kind: 'select',
      key: 'hidden',
      label: 'Visibility',
      primary: false,
      options: [
        { value: 'false', label: 'Visible' },
        { value: 'true', label: 'Hidden' },
      ],
    },
    {
      kind: 'select',
      key: 'verified',
      label: 'Verification',
      primary: false,
      options: [
        { value: 'true', label: 'Verified' },
        { value: 'false', label: 'Unverified' },
      ],
    },
    {
      kind: 'select',
      key: 'liked',
      label: 'Liked',
      primary: false,
      options: [
        { value: 'true', label: 'Liked' },
        { value: 'false', label: 'Not liked' },
      ],
    },
    {
      kind: 'select',
      key: 'needs_review',
      label: 'Review',
      primary: false,
      options: [
        { value: 'true', label: 'Needs review' },
        { value: 'false', label: 'No review needed' },
      ],
    },
    {
      kind: 'select',
      key: 'origin',
      label: 'Source',
      primary: false,
      options: [
        { value: 'live', label: 'Live (camera)' },
        { value: 'bulk', label: 'Bulk upload' },
      ],
    },
    {
      kind: 'range',
      minKey: 'min_detection_confidence',
      maxKey: 'max_detection_confidence',
      label: 'Detection confidence',
      min: ceilPct(selectedProject?.detection_threshold ?? 0),
      max: 1,
      step: 0.01,
      format: formatPct,
      chipPrefix: 'Detection',
      primary: false,
    },
    {
      kind: 'range',
      minKey: 'min_classification_confidence',
      maxKey: 'max_classification_confidence',
      label: 'Classification confidence',
      min: ceilPct(selectedProject?.classification_thresholds?.default ?? 0),
      max: 1,
      step: 0.01,
      format: formatPct,
      chipPrefix: 'Classification',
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
          label: 'Bulk upload',
          primary: false,
          options: [{
            value: bulkUploadJob,
            label: bulkJob?.original_filename || 'One bulk upload',
          }],
        }]
      : []),
  ];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold">Curation</h1>
        <p className="text-muted-foreground mt-1">
          Hide, download, or delete images in this project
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
            All {currentPageUuids.length} on this page are selected.
          </span>
          <Button
            variant="link"
            size="sm"
            onClick={() => {
              setSelectAllMatching(true);
              setSelectedUuids(new Set());
            }}
          >
            Select all {imagesData?.total} matching the filters
          </Button>
        </div>
      )}

      {/* Bulk action bar */}
      {(selectAllMatching || selectedUuids.size > 0) && (
        <div className="flex items-center gap-3 p-3 bg-muted rounded-md flex-wrap">
          <span className="text-sm font-medium">
            {selectAllMatching
              ? `All ${imagesData?.total ?? 0} matching image(s) selected`
              : `${selectedUuids.size} image(s) selected`}
          </span>
          {selectAllMatching && (
            <button
              type="button"
              onClick={() => setSelectAllMatching(false)}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              Clear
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
            Hide from analysis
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
            Show in analysis
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => downloadMutation.mutate(buildBulkTarget())}
            disabled={isMutating}
            title="Download a zip of the selected photos, up to 20,000 at a time, in a folder per site. They carry the same privacy blur as everywhere else in the app."
          >
            {downloadMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 mr-1 animate-spin" />
                Preparing...
              </>
            ) : (
              <>
                <Download className="h-4 w-4 mr-1" />
                Download zip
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
            Delete permanently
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
          No images found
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
              <TableHead className="w-16">Thumb</TableHead>
              <TableHead>
                <SortableHeader label="Filename" column="filename" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead>Site</TableHead>
              <TableHead>
                <SortableHeader label="Camera" column="camera_name" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead>
                <SortableHeader label="Date" column="captured_at" sort={sort} onSort={handleSort} />
              </TableHead>
              <TableHead className="w-12 text-center">Verified</TableHead>
              <TableHead className="w-12 text-center">Hidden</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {imagesData.items.map((image) => (
              <TableRow
                key={image.uuid}
                className={`cursor-pointer ${image.is_hidden ? 'opacity-50 bg-muted/50' : ''}`}
                onClick={(e) => {
                  // Don't open modal if clicking checkbox
                  if ((e.target as HTMLElement).closest('input[type="checkbox"]')) return;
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
            Showing {(page - 1) * limit + 1}-{Math.min(page * limit, imagesData.total)} of {imagesData.total} images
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
              Page {page} of {totalPages}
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
              <DialogTitle>Delete images permanently</DialogTitle>
            </div>
            <DialogDescription>
              This action cannot be undone. It applies to {effectiveSelectionCount} image(s).
            </DialogDescription>
          </DialogHeader>

          {/* What goes. Photos only keeps the rows, so counts, alerts and
              camera status stay as they are; the photo becomes a placeholder
              that says what it showed. */}
          <ChoiceCards
            name="delete-mode"
            ariaLabel="What to delete"
            value={deleteMode}
            onChange={setDeleteMode}
            disabled={deleteMutation.isPending}
            options={[
              {
                value: 'photos',
                title: 'Delete photos, keep records',
                detail: 'Each photo becomes a placeholder that says what it showed. Detections, observations and counts stay.',
              },
              {
                value: 'all',
                title: 'Delete photos and records',
                detail: 'The images disappear from everywhere, including counts and statistics.',
              },
            ]}
          />

          <ImpactBox
            sections={[
              {
                heading: 'This will delete',
                bullets: keepRecords
                  ? [`the photo and thumbnail files of ${effectiveSelectionCount} image(s)`]
                  : [
                      `${effectiveSelectionCount} image(s) and their files`,
                      'all associated detections and classifications',
                      'all human observations',
                      'all crop and thumbnail files',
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
              Cancel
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
                    ? `Deleting ${deleteProgress} of ${effectiveSelectionCount}`
                    : 'Deleting...'}
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4 mr-2" />
                  {keepRecords
                    ? `Delete ${effectiveSelectionCount} photo(s), keep records`
                    : `Delete ${effectiveSelectionCount} image(s)`}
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
        title={readyDownload?.count === 1 ? 'Download 1 photo?' : `Download ${formatNumber(readyDownload?.count ?? 0)} photos?`}
        body={readyDownload && (
          <>
            {readyDownload.estimatedBytes !== null
              ? `The zip will be about ${formatFileSize(readyDownload.estimatedBytes)}, with a folder per site.`
              : 'The zip has a folder per site.'}
            {/* Only for a zip that takes a while. Without an estimate, say it anyway. */}
            {(readyDownload.estimatedBytes === null || readyDownload.estimatedBytes >= 1024 ** 3)
              && ' A large zip can take a long time. Keep the browser open until it is done; if the connection drops, the download starts over.'}
          </>
        )}
        confirmLabel="Download"
      />

      {/* Offer to delete sites the delete just emptied */}
      <ConfirmDialog
        open={emptiedSites.length > 0}
        onClose={() => {
          if (!deleteEmptiedSitesMutation.isPending) setEmptiedSites([]);
        }}
        onConfirm={() => deleteEmptiedSitesMutation.mutate(emptiedSites)}
        title={emptiedSites.length === 1 ? 'Site is now empty' : 'Sites are now empty'}
        body={
          <>
            {emptiedSites.length === 1
              ? `"${emptiedSites[0].name}" has no cameras and no images left. Delete the site too? If a camera sends from that spot again, a new site is made.`
              : `${emptiedSites.map((s) => `"${s.name}"`).join(', ')} have no cameras and no images left. Delete them too? If a camera sends from those spots again, new sites are made.`}
          </>
        }
        confirmLabel={emptiedSites.length === 1 ? 'Delete site' : `Delete ${emptiedSites.length} sites`}
        cancelLabel="Keep"
        variant="destructive"
        focusCancel
        isPending={deleteEmptiedSitesMutation.isPending}
      />
    </div>
  );
};
