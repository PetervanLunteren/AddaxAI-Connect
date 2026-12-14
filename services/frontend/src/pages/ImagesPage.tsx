/**
 * Images page with grid view and filters
 */
import React, { useState, useMemo, useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { usePersistedFilterParams } from '../lib/use-persisted-filter-params';
import { Calendar, MapPin, Grid3x3, ChevronLeft, ChevronRight, Check, Heart, Flag } from 'lucide-react';
import { Card, CardContent } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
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
import { imagesApi } from '../api/images';
import { camerasApi } from '../api/cameras';
import { sitesApi } from '../api/sites';
import { statisticsApi } from '../api/statistics';
import { ImageDetailModal } from '../components/ImageDetailModal';
import { ImageThumbnailWithBoxes } from '../components/ImageThumbnailWithBoxes';
import { formatDateTime } from '../utils/datetime';
import { normalizeLabel } from '../utils/labels';
import { formatNumber } from '../utils/numbers';
import { getSpeciesColor, getSpeciesTextColor, setSpeciesContext } from '../utils/species-colors';
import { useProject } from '../contexts/ProjectContext';
import { useModalImageNavigation } from '../hooks/useModalImageNavigation';
import { useUnplacedPhotos } from '../hooks/useUnplacedPhotos';
import { NO_SITE } from '../lib/panel-links';
import { cameraFilterOptions, cameraLabel } from '../components/deployments/format';
import type { ImageListItem } from '../api/types';

const FILTER_SCHEMA: FilterSchema = {
  camera_ids: 'string[]',
  // The site slideout's "View images" deep-links here with a single id;
  // rendered as a Sites multiselect so several places can be filtered at once.
  // A deployment card deep-links camera + date range (imagesHref).
  site_id: 'string[]',
  tags: 'string[]',
  image_tags: 'string[]',
  species: 'string[]',
  date_from: 'date',
  date_to: 'date',
  verified: 'string',
  liked: 'string',
  needs_review: 'string',
  validated_by: 'string[]',
  hour_from: 'string',
  hour_to: 'string',
  origin: 'string',
  min_detection_confidence: 'number',
  max_detection_confidence: 'number',
  min_classification_confidence: 'number',
  max_classification_confidence: 'number',
  // Confusion-matrix cell-click filters. Image-level top-1, see images.py.
  human_has: 'string',
  ai_has: 'string',
};

const formatPct = (lo: number, hi: number): string =>
  `${Math.round(lo * 100)}% - ${Math.round(hi * 100)}%`;

// Slider stops sit at min + k * step, so a threshold floor that is not a
// whole percent would put every stop off-grid (e.g. 61.5%, 62.5%, ...).
// Round the floor up so exact values like 75% are always selectable.
const ceilPct = (v: number): number => Math.ceil(v * 100) / 100;

const asStringArray = (v: string | string[] | undefined): string[] =>
  Array.isArray(v) ? v : [];
const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';

export const ImagesPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;
  const [searchParams, setSearchParams] = usePersistedFilterParams('images', FILTER_SCHEMA);
  // The plain setter, for a write that must not become the remembered
  // filters (a link is followed, the user changed nothing).
  const [, setLinkParams] = useSearchParams();
  const [page, setPage] = useState(1);
  // The open image lives in the URL, so the address bar always matches the
  // screen and a link to one image can be shared and refreshed.
  const selectedImageUuid = searchParams.get('image');
  const [pendingFirstImage, setPendingFirstImage] = useState(false);
  const [pendingLastImage, setPendingLastImage] = useState(false);
  const [nextPageFirstUuid, setNextPageFirstUuid] = useState<string | null>(null);
  const [prevPageLastUuid, setPrevPageLastUuid] = useState<string | null>(null);

  // Filter state lives in the URL via FILTER_SCHEMA. The page reads from
  // the search params on every render; writes go through writeFilters.
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const cameraIdValues = asStringArray(parsed.camera_ids);
  const siteIdValues = asStringArray(parsed.site_id);
  const tagValues = asStringArray(parsed.tags);
  const imageTagValues = asStringArray(parsed.image_tags);
  const speciesValues = asStringArray(parsed.species);
  const startDate = asString(parsed.date_from);
  const endDate = asString(parsed.date_to);
  const verified = asString(parsed.verified) as '' | 'true' | 'false';
  const liked = asString(parsed.liked) as '' | 'true' | 'false';
  const needsReview = asString(parsed.needs_review) as '' | 'true' | 'false';
  const validatedByValues = asStringArray(parsed.validated_by);
  const hourFrom = asString(parsed.hour_from);
  const hourTo = asString(parsed.hour_to);
  const origin = asString(parsed.origin) as '' | 'live' | 'bulk';
  const humanHas = asString(parsed.human_has);
  const aiHas = asString(parsed.ai_has);
  const minDetConf = asString(parsed.min_detection_confidence);
  const maxDetConf = asString(parsed.max_detection_confidence);
  const minClsConf = asString(parsed.min_classification_confidence);
  const maxClsConf = asString(parsed.max_classification_confidence);

  const filterValues = useMemo<Record<string, FilterValue>>(
    () => ({
      camera_ids: cameraIdValues.length > 0 ? cameraIdValues : undefined,
      site_id: siteIdValues.length > 0 ? siteIdValues : undefined,
      tags: tagValues.length > 0 ? tagValues : undefined,
      image_tags: imageTagValues.length > 0 ? imageTagValues : undefined,
      species: speciesValues.length > 0 ? speciesValues : undefined,
      date_from: startDate || undefined,
      date_to: endDate || undefined,
      verified: verified || undefined,
      liked: liked || undefined,
      needs_review: needsReview || undefined,
      validated_by: validatedByValues.length > 0 ? validatedByValues : undefined,
      hour_from: hourFrom || undefined,
      hour_to: hourTo || undefined,
      origin: origin || undefined,
      min_detection_confidence: minDetConf || undefined,
      max_detection_confidence: maxDetConf || undefined,
      min_classification_confidence: minClsConf || undefined,
      max_classification_confidence: maxClsConf || undefined,
      human_has: humanHas || undefined,
      ai_has: aiHas || undefined,
    }),
    [cameraIdValues, siteIdValues, tagValues, imageTagValues, speciesValues, startDate, endDate, verified, liked, needsReview, validatedByValues, hourFrom, hourTo, origin, minDetConf, maxDetConf, minClsConf, maxClsConf, humanHas, aiHas],
  );

  // Open or close the image modal. Replace and not push, so stepping through
  // a page of images with the arrow keys does not bury the previous page
  // under two dozen back presses.
  const setSelectedImageUuid = useCallback((uuid: string | null) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (uuid) next.set('image', uuid);
      else next.delete('image');
      return next;
    }, { replace: true });
  }, [setSearchParams]);

  // Write the filter params, keeping the open image. filtersToSearchParams
  // rebuilds the query string from FILTER_SCHEMA alone, so ?image= would be
  // dropped on every filter change without this. Every writer goes through
  // here for that reason. remember=false keeps the write out of the
  // remembered filters.
  const writeFilters = useCallback((values: Record<string, FilterValue>, remember = true) => {
    (remember ? setSearchParams : setLinkParams)((prev) => {
      const next = filtersToSearchParams(values, FILTER_SCHEMA);
      const image = prev.get('image');
      if (image) next.set('image', image);
      return next;
    }, { replace: true });
  }, [setSearchParams, setLinkParams]);

  const onFilterChange = (patch: Record<string, FilterValue>) => {
    writeFilters({ ...filterValues, ...patch });
    setPage(1);
  };
  const onClearAll = () => {
    writeFilters({});
    setPage(1);
  };

  const limit = 24; // Images per page

  // Reset page when project changes
  useEffect(() => {
    setPage(1);
  }, [projectId]);

  // Fetch images with current filters and pagination
  const { data: imagesData, isLoading: imagesLoading } = useQuery({
    queryKey: ['images', projectId, page, filterValues],
    queryFn: () =>
      imagesApi.getAll({
        page,
        limit,
        project_id: projectId,
        camera_id: cameraIdValues.length > 0 ? cameraIdValues.join(',') : undefined,
        site_id: siteIdValues.length > 0 ? siteIdValues.join(',') : undefined,
        tags: tagValues.length > 0 ? tagValues.join(',') : undefined,
        image_tags: imageTagValues.length > 0 ? imageTagValues.join(',') : undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        species: speciesValues.length > 0 ? speciesValues.join(',') : undefined,
        verified: verified || undefined,
        liked: liked || undefined,
        needs_review: needsReview || undefined,
        validated_by: validatedByValues.length > 0 ? validatedByValues.join(',') : undefined,
        hour_from: hourFrom ? Number(hourFrom) : undefined,
        hour_to: hourTo ? Number(hourTo) : undefined,
        origin: origin || undefined,
        min_detection_confidence: minDetConf ? Number(minDetConf) : undefined,
        max_detection_confidence: maxDetConf ? Number(maxDetConf) : undefined,
        min_classification_confidence: minClsConf ? Number(minClsConf) : undefined,
        max_classification_confidence: maxClsConf ? Number(maxClsConf) : undefined,
        human_has: humanHas || undefined,
        ai_has: aiHas || undefined,
      }),
    enabled: projectId !== undefined,
  });

  // Fetch cameras for filter dropdown
  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled: projectId !== undefined,
  });

  // Fetch sites for the Site filter dropdown (and to label the site chip).
  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId!),
    enabled: projectId !== undefined,
  });

  // Fetch site tag options for the filter dropdown. Tags describe the place,
  // so they live on the site; the filter resolves images via their deployment.
  const { data: tagOptions } = useQuery({
    queryKey: ['site-tags', projectId],
    queryFn: () => sitesApi.getTags(projectId!),
    enabled: projectId !== undefined,
  });

  // Image tag options, the project's vocabulary of user-assigned flags
  const { data: imageTagOptions } = useQuery({
    queryKey: ['image-tags', projectId],
    queryFn: () => imagesApi.getTags(projectId),
    enabled: projectId !== undefined,
  });

  // Fetch labels for filter dropdown (species + person/vehicle + empty)
  const { data: rawLabelOptions, isLoading: speciesLoading } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: projectId !== undefined,
  });

  // Fetch the users who verified at least one image, for the validated-by
  // filter dropdown
  const { data: validators } = useQuery({
    queryKey: ['validators', projectId],
    queryFn: () => imagesApi.getValidators(projectId),
    enabled: projectId !== undefined,
  });

  // Pin Empty, Person, Vehicle at the top; rest alphabetical
  const speciesOptions = React.useMemo(() => {
    if (!rawLabelOptions) return [];
    const pinned = ['empty', 'person', 'vehicle'];
    const pinnedOptions = pinned
      .map(v => rawLabelOptions.find(s => s.value === v))
      .filter((s): s is NonNullable<typeof s> => !!s);
    const rest = rawLabelOptions
      .filter(s => !pinned.includes(s.value as string))
      .sort((a, b) => (a.label as string).localeCompare(b.label as string));
    return [...pinnedOptions, ...rest];
  }, [rawLabelOptions]);

  // Migrate legacy deep links (e.g. ?camera_id=5&show_empty=true) into the
  // current FILTER_SCHEMA shape on mount. Strips the legacy keys after
  // applying so the URL stays clean.
  useEffect(() => {
    if (!cameras || !rawLabelOptions) return;
    const cameraIdParam = searchParams.get('camera_id');
    const showEmptyParam = searchParams.get('show_empty');
    if (!cameraIdParam && !showEmptyParam) return;

    const next: Record<string, FilterValue> = { ...filterValues };

    if (cameraIdParam) {
      const ids = cameraIdParam
        .split(',')
        .filter((id) => cameras.some((c) => String(c.id) === id));
      if (ids.length > 0) next.camera_ids = ids;
    }

    // The excessive-images email links here with show_empty=true. Tick every
    // label so the user lands on all images of the camera, not just the
    // empties that triggered the alert. Dedupe: the label list can already
    // carry "empty", and a repeated value desyncs the chip count from the
    // dropdown selection.
    if (showEmptyParam === 'true') {
      next.species = Array.from(
        new Set(rawLabelOptions.map((opt) => String(opt.value))),
      );
    }

    // Following a link never overwrites the remembered filters.
    writeFilters(next, false);
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cameras, rawLabelOptions]);

  // Fetch overview for date bounds
  const { data: overview } = useQuery({
    queryKey: ['statistics', 'overview', projectId],
    queryFn: () => statisticsApi.getOverview(projectId),
    enabled: projectId !== undefined,
  });

  // Photos without a site (a camera without GPS until its site is set):
  // "No site" in the Sites filter, offered while there are any, and kept
  // while chosen so a saved link never holds a choice the list cannot show.
  const unplaced = useUnplacedPhotos(projectId);
  const offerNoSite = !!unplaced || siteIdValues.includes(NO_SITE);

  // Joined, so the options only change when the chosen cameras do.
  const chosenCameraIds = cameraIdValues.join(',');
  const cameraOptions = useMemo(
    () => cameraFilterOptions(cameras ?? [], chosenCameraIds.split(',')),
    [cameras, chosenCameraIds],
  );

  const filterFields = useMemo<FilterFieldDef[]>(
    () => [
      {
        kind: 'multi-select',
        key: 'species',
        label: t('images.filter.labels', 'Labels'),
        options: speciesOptions.map((s) => ({
          label: String(s.label),
          value: String(s.value),
        })),
        placeholder: t('images.filter.allLabels', 'All labels'),
        isLoading: speciesLoading,
        summary: (n) => t('images.filter.labelsCount', {
          count: n,
          defaultValue_one: '{{count}} label',
          defaultValue_other: '{{count}} labels',
        }),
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
          ...(sites ?? []).map((s) => ({ label: s.name, value: String(s.id) })),
          ...(offerNoSite ? [{ label: t('images.filter.noSite', 'No site'), value: NO_SITE }] : []),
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
      },
      {
        kind: 'multi-select',
        key: 'image_tags',
        label: t('images.filter.imageTags', 'Image tags'),
        primary: false,
        options: (imageTagOptions ?? []).map((tag) => ({ label: tag, value: tag })),
        placeholder: t('images.filter.anyTags', 'Any tags'),
        summary: (n) => t('images.filter.imageTagsCount', {
          count: n,
          defaultValue_one: '{{count}} image tag',
          defaultValue_other: '{{count}} image tags',
        }),
      },
      {
        kind: 'multi-select',
        key: 'camera_ids',
        label: t('images.filter.cameras', 'Cameras'),
        primary: false,
        options: cameraOptions,
        placeholder: t('images.filter.allCameras', 'All cameras'),
        summary: (n) => t('images.filter.camerasCount', {
          count: n,
          defaultValue_one: '{{count}} camera',
          defaultValue_other: '{{count}} cameras',
        }),
      },
      {
        kind: 'select',
        key: 'verified',
        label: t('images.filter.verification', 'Verification'),
        primary: false,
        options: [
          { value: 'false', label: t('images.filter.verifiedNo', 'Unverified') },
          { value: 'true', label: t('images.filter.verifiedYes', 'Verified') },
        ],
      },
      {
        kind: 'multi-select',
        key: 'validated_by',
        label: t('images.filter.validatedBy', 'Validated by'),
        primary: false,
        options: (validators ?? []).map((v) => ({ label: v.email, value: String(v.user_id) })),
        placeholder: t('images.filter.anyone', 'Anyone'),
        summary: (n) => t('images.filter.validatorsCount', {
          count: n,
          defaultValue_one: '{{count}} validator',
          defaultValue_other: '{{count}} validators',
        }),
      },
      {
        kind: 'hour-range',
        fromKey: 'hour_from',
        toKey: 'hour_to',
        label: t('images.filter.timeOfDay', 'Time of day'),
        primary: false,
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
      // Source only matters when the project has both kinds of images. Hide it
      // for FTPS-only projects so it is not a dead control. Mirrors the curation
      // page's Source filter.
      ...(overview?.has_bulk_images
        ? [{
            kind: 'select' as const,
            key: 'origin',
            label: t('images.filter.source', 'Source'),
            primary: false,
            options: [
              { value: 'live', label: t('images.filter.sourceLive', 'Live (camera)') },
              { value: 'bulk', label: t('images.filter.sourceBulk', 'Bulk upload') },
            ],
          }]
        : []),
      {
        kind: 'range',
        minKey: 'min_detection_confidence',
        maxKey: 'max_detection_confidence',
        label: t('images.filter.detectionConfidence', 'Detection confidence'),
        // Clamp the floor to the project's detection threshold; below
        // that, detections are hidden from every other view too, so the
        // slider should match.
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
        // Floor at the project-wide default classification threshold,
        // mirroring detection. Per-species overrides aren't useful here
        // because the slider has no species context.
        min: ceilPct(selectedProject?.classification_thresholds?.default ?? 0),
        max: 1,
        step: 0.01,
        format: formatPct,
        chipPrefix: t('images.filter.classificationChip', 'Classification'),
        primary: false,
      },
      // Set by a confusion matrix cell click, so chips only.
      {
        kind: 'chip',
        key: 'human_has',
        chipLabel: (v) => t('images.filter.humanHas', 'People recorded {{species}}', { species: normalizeLabel(v) }),
      },
      {
        kind: 'chip',
        key: 'ai_has',
        chipLabel: (v) => t('images.filter.aiHas', 'AI predicted {{species}}', { species: normalizeLabel(v) }),
      },
    ],
    [cameraOptions, sites, offerNoSite, tagOptions, imageTagOptions, speciesOptions, speciesLoading, validators, overview, selectedProject, t],
  );

  // Set species context using the full species list for consistent colors app-wide
  useMemo(() => {
    if (speciesOptions && speciesOptions.length > 0) {
      const allSpecies = speciesOptions.map(s => s.value as string);
      // Add categories and 'empty' as fallbacks
      allSpecies.push('animal', 'person', 'vehicle', 'empty');
      setSpeciesContext(allSpecies);
    }
  }, [speciesOptions]);

  // Handle cross-page navigation: select first/last image after page loads
  useEffect(() => {
    const items = imagesData?.items ?? [];
    if (items.length > 0) {
      if (pendingFirstImage) {
        setSelectedImageUuid(items[0].uuid);
        setPendingFirstImage(false);
      } else if (pendingLastImage) {
        setSelectedImageUuid(items[items.length - 1].uuid);
        setPendingLastImage(false);
      }
    }
  }, [imagesData, pendingFirstImage, pendingLastImage]);

  // Prefetch adjacent page data when at page boundary (for cross-page image prefetching)
  useEffect(() => {
    if (!selectedImageUuid || !imagesData) return;

    const currentIndex = imagesData.items.findIndex(img => img.uuid === selectedImageUuid);
    if (currentIndex === -1) return;

    const queryParams = {
      limit,
      project_id: projectId,
      camera_id: cameraIdValues.length > 0 ? cameraIdValues.join(',') : undefined,
      site_id: siteIdValues.length > 0 ? siteIdValues.join(',') : undefined,
      tags: tagValues.length > 0 ? tagValues.join(',') : undefined,
      image_tags: imageTagValues.length > 0 ? imageTagValues.join(',') : undefined,
      start_date: startDate || undefined,
      end_date: endDate || undefined,
      species: speciesValues.length > 0 ? speciesValues.join(',') : undefined,
      verified: verified || undefined,
      liked: liked || undefined,
      needs_review: needsReview || undefined,
      validated_by: validatedByValues.length > 0 ? validatedByValues.join(',') : undefined,
      hour_from: hourFrom ? Number(hourFrom) : undefined,
      hour_to: hourTo ? Number(hourTo) : undefined,
      origin: origin || undefined,
      min_detection_confidence: minDetConf ? Number(minDetConf) : undefined,
      max_detection_confidence: maxDetConf ? Number(maxDetConf) : undefined,
      min_classification_confidence: minClsConf ? Number(minClsConf) : undefined,
      max_classification_confidence: maxClsConf ? Number(maxClsConf) : undefined,
      human_has: humanHas || undefined,
      ai_has: aiHas || undefined,
    };

    // On last image of page → prefetch next page's first image UUID
    if (currentIndex === imagesData.items.length - 1 && page < imagesData.pages) {
      queryClient.fetchQuery({
        queryKey: ['images', projectId, page + 1, filterValues],
        queryFn: () => imagesApi.getAll({ ...queryParams, page: page + 1 }),
      }).then(data => {
        if (data?.items[0]) {
          setNextPageFirstUuid(data.items[0].uuid);
        }
      }).catch(() => {}); // Silently fail, it's just prefetching
    } else {
      setNextPageFirstUuid(null);
    }

    // On first image of page → prefetch previous page's last image UUID
    if (currentIndex === 0 && page > 1) {
      queryClient.fetchQuery({
        queryKey: ['images', projectId, page - 1, filterValues],
        queryFn: () => imagesApi.getAll({ ...queryParams, page: page - 1 }),
      }).then(data => {
        if (data?.items.length > 0) {
          setPrevPageLastUuid(data.items[data.items.length - 1].uuid);
        }
      }).catch(() => {});
    } else {
      setPrevPageLastUuid(null);
    }
  }, [selectedImageUuid, imagesData, page, filterValues, queryClient]);

  // Previous/next for the modal. The hook keeps navigation alive when a
  // save drops the open image out of a filtered list, see its docstring.
  const modalNavigation = useModalImageNavigation({
    uuids: (imagesData?.items ?? []).map((img) => img.uuid),
    selectedUuid: selectedImageUuid,
    onSelect: setSelectedImageUuid,
    canGoBeforeFirst: page > 1,
    canGoAfterLast: page < (imagesData?.pages ?? 1),
    onBeforeFirst: () => {
      // Go to previous page, select last image
      setPage(page - 1);
      setPendingLastImage(true);
    },
    onAfterLast: () => {
      // Go to next page, select first image
      setPage(page + 1);
      setPendingFirstImage(true);
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-0">{t('images.title', 'Images')}</h1>
        <p className="text-sm text-gray-600 mt-1">{t('images.description', 'Browse and filter captured wildlife images')}</p>
      </div>
      <FilterBar
        fields={filterFields}
        values={filterValues}
        onChange={onFilterChange}
        onClearAll={onClearAll}
      />

      {/* Image Grid */}
      {imagesLoading ? (
        <div className="flex items-center justify-center py-12">
          <p className="text-muted-foreground">{t('images.loading', 'Loading images...')}</p>
        </div>
      ) : imagesData && imagesData.items.length > 0 ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
            {imagesData.items.map((image: ImageListItem) => (
              <Card
                key={image.uuid}
                className="cursor-pointer hover:shadow-lg transition-shadow relative"
                onClick={() => setSelectedImageUuid(image.uuid)}
              >
                {/* Status badges - horizontally stacked with overlap, verified on the right */}
                <div className="absolute -top-2 -right-2 z-10 flex flex-row-reverse -space-x-1.5 space-x-reverse">
                  {image.is_verified && (
                    <div
                      className="relative z-30 w-6 h-6 rounded-full flex items-center justify-center ring-2 ring-background"
                      style={{ backgroundColor: '#0f6064' }}
                      title={t('images.card.verified', 'Verified')}
                    >
                      <Check className="h-3.5 w-3.5 text-white" strokeWidth={3} />
                    </div>
                  )}
                  {image.is_liked && (
                    <div
                      className="relative z-20 w-6 h-6 rounded-full flex items-center justify-center ring-2 ring-background"
                      style={{ backgroundColor: '#882000' }}
                      title={t('images.card.liked', 'Liked')}
                    >
                      <Heart className="h-3.5 w-3.5 text-white fill-current" strokeWidth={2.5} />
                    </div>
                  )}
                  {image.needs_review && (
                    <div
                      className="relative z-10 w-6 h-6 rounded-full flex items-center justify-center ring-2 ring-background"
                      style={{ backgroundColor: '#71b7ba' }}
                      title={t('images.card.needsReview', 'Needs review')}
                    >
                      <Flag className="h-3.5 w-3.5 text-white fill-current" strokeWidth={2.5} />
                    </div>
                  )}
                </div>
                <div className="relative overflow-hidden rounded-t-lg">
                  {image.thumbnail_url ? (
                    <ImageThumbnailWithBoxes
                      thumbnailUrl={image.thumbnail_url}
                      alt={image.filename}
                      detections={image.detections}
                      imageWidth={image.image_width}
                      imageHeight={image.image_height}
                      className="w-full object-contain rounded-t-lg"
                      fallback={
                        <div className="flex items-center justify-center h-32 bg-muted">
                          <Grid3x3 className="h-12 w-12 text-muted-foreground" />
                        </div>
                      }
                    />
                  ) : (
                    <div className="flex items-center justify-center h-32 bg-muted">
                      <Grid3x3 className="h-12 w-12 text-muted-foreground" />
                    </div>
                  )}
                  {(() => {
                    // For verified images: use observed_species from human observations
                    // For unverified: extract from AI detections
                    let allLabels: string[];

                    if (image.is_verified) {
                      // Verified image: use human observation data
                      allLabels = image.observed_species && image.observed_species.length > 0
                        ? image.observed_species
                        : ['empty'];
                    } else {
                      // Unverified image: use AI detection data
                      const speciesLabels = Array.from(new Set(
                        image.detections.flatMap(detection =>
                          detection.classifications.map(cls => cls.species)
                        )
                      ));

                      // If no species, fall back to detection categories
                      const categoryLabels = speciesLabels.length === 0
                        ? Array.from(new Set(
                            image.detections.map(detection => detection.category)
                          ))
                        : [];

                      // Combine labels: prefer species, fallback to categories, finally "empty"
                      allLabels = speciesLabels.length > 0
                        ? speciesLabels
                        : categoryLabels.length > 0
                          ? categoryLabels
                          : ['empty'];
                    }

                    // Show first 2 labels + count of remaining
                    const visibleLabels = allLabels.slice(0, 2);
                    const remainingCount = allLabels.length - 2;

                    return (
                      <div className="absolute bottom-2 left-2 flex flex-wrap gap-1 justify-start max-w-[calc(100%-1rem)]">
                        {visibleLabels.map((label, idx) => (
                          <span
                            key={`${label}-${idx}`}
                            className="px-2 py-1 rounded-md text-xs font-medium"
                            style={{
                              backgroundColor: getSpeciesColor(label),
                              color: getSpeciesTextColor(label),
                            }}
                          >
                            {normalizeLabel(label)}
                          </span>
                        ))}
                        {remainingCount > 0 && (
                          <span className="bg-gray-600 text-white px-2 py-1 rounded-md text-xs font-medium">
                            {t('images.card.more', '+{{number}} more', { number: remainingCount })}
                          </span>
                        )}
                      </div>
                    );
                  })()}
                </div>
                <CardContent className="p-4">
                  <div className="space-y-2">
                    {/* Site (falls back to the device id when unresolved) */}
                    <div className="flex items-center gap-1 text-xs text-muted-foreground">
                      <MapPin className="h-3 w-3" />
                      <span className="truncate">{image.site_name ?? cameraLabel(image.camera_name)}</span>
                    </div>

                    {/* Timestamp */}
                    <div className="flex items-center gap-1 text-xs text-muted-foreground">
                      <Calendar className="h-3 w-3" />
                      <span>{formatDateTime(image.captured_at)}</span>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          {/* Pagination */}
          <div className="mt-6 flex flex-col items-center gap-3">
            <div className="text-sm text-muted-foreground">
              {t('images.page.showing', {
                count: imagesData.total,
                from: formatNumber((page - 1) * limit + 1),
                to: formatNumber(Math.min(page * limit, imagesData.total)),
                written: formatNumber(imagesData.total),
                defaultValue_one: 'Showing {{from}} - {{to}} of {{written}} image',
                defaultValue_other: 'Showing {{from}} - {{to}} of {{written}} images',
              })}
            </div>
            {imagesData.pages > 1 && (
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
              >
                <ChevronLeft className="h-4 w-4" />
                {t('images.page.previous', 'Previous')}
              </Button>

              <div className="flex items-center gap-1">
                {Array.from({ length: Math.min(5, imagesData.pages) }, (_, i) => {
                  let pageNum: number;
                  if (imagesData.pages <= 5) {
                    pageNum = i + 1;
                  } else if (page <= 3) {
                    pageNum = i + 1;
                  } else if (page >= imagesData.pages - 2) {
                    pageNum = imagesData.pages - 4 + i;
                  } else {
                    pageNum = page - 2 + i;
                  }

                  return (
                    <Button
                      key={pageNum}
                      variant={page === pageNum ? 'default' : 'outline'}
                      size="sm"
                      onClick={() => setPage(pageNum)}
                      className="min-w-[2.5rem]"
                    >
                      {pageNum}
                    </Button>
                  );
                })}
              </div>

              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.min(imagesData.pages, p + 1))}
                disabled={page === imagesData.pages}
              >
                {t('images.page.next', 'Next')}
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
            )}
          </div>
        </>
      ) : (
        <Card>
          <CardContent className="py-12">
            <div className="text-center">
              <Grid3x3 className="mx-auto h-12 w-12 text-muted-foreground mb-4" />
              {(() => {
                const anyActive = Object.values(filterValues).some(
                  (v) => (Array.isArray(v) ? v.length > 0 : Boolean(v)),
                );
                return (
                  <>
                    <p className="text-muted-foreground">
                      {anyActive
                        ? t('images.empty.filtered', 'No images match the current filters.')
                        : t('images.empty.none', 'No images uploaded yet.')}
                    </p>
                    {anyActive && (
                      <Button variant="link" onClick={onClearAll} className="mt-2">
                        {t('images.empty.clearFilters', 'Clear filters')}
                      </Button>
                    )}
                  </>
                );
              })()}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Image Detail Modal. Rendered from the URL alone, so a shared link
          opens the image without waiting for the list behind it. */}
      {selectedImageUuid && (
        <ImageDetailModal
          imageUuid={selectedImageUuid}
          allImageUuids={(imagesData?.items ?? []).map(img => img.uuid)}
          nextPageFirstUuid={nextPageFirstUuid}
          prevPageLastUuid={prevPageLastUuid}
          isOpen={!!selectedImageUuid}
          onClose={() => setSelectedImageUuid(null)}
          onPrevious={modalNavigation.goPrevious}
          onNext={modalNavigation.goNext}
          onOpenImage={setSelectedImageUuid}
          hasPrevious={modalNavigation.hasPrevious}
          hasNext={modalNavigation.hasNext}
        />
      )}
    </div>
  );
};
