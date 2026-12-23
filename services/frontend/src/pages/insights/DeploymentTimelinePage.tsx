/**
 * Insights -> Deployment timeline page.
 *
 * Connect-native rebuild: outer bars are configured deployment windows,
 * solid inner segments are days when the camera delivered at least one
 * image (gap-split when silent for three or more days). Heatmap mode
 * swaps the inner bar for a per-day intensity grid. Per-row status dot
 * matches the Cameras page rule (CameraHealthReport, seven-day cutoff).
 */
import React, { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';

import { useProject } from '../../contexts/ProjectContext';
import { sitesApi } from '../../api/sites';
import { statisticsApi } from '../../api/statistics';
import type { TimelineResponse, TimelineSite } from '../../api/types';
import { PageHeader } from '../../components/layout/PageHeader';
import {
  DeploymentTimelineChart,
  HEATMAP_BINS,
} from '../../components/plots/DeploymentTimelineChart';
import { PlotExplainer } from '../../components/plots/PlotExplainer';
import { noSiteSentence, useNoSiteText } from '../../components/sites/NoSiteNote';
import { CardCaption } from '../../components/ui/CardCaption';
import {
  FilterBar,
  type DisplayControlDef,
  type FilterFieldDef,
  type FilterValue,
} from '../../components/ui/FilterBar';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../../lib/filter-url';
import { formatNumber } from '../../utils/numbers';

type ViewMode = 'bars' | 'heatmap';
type SortBy = 'name' | 'last_image' | 'trap_nights';

const FILTER_SCHEMA: FilterSchema = {
  date_from: 'date',
  date_to: 'date',
  tags: 'string[]',
  site_ids: 'string[]',
  density: 'string',
  view_mode: 'string',
  sort_by: 'string',
};

export const DeploymentTimelinePage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;

  const [searchParams, setSearchParams] = usePersistedFilterParams('deployment-timeline', FILTER_SCHEMA);
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);

  const startDate = (parsed.date_from as string) || null;
  const endDate = (parsed.date_to as string) || null;
  const tagValues = Array.isArray(parsed.tags) ? parsed.tags : [];
  const siteIdValues = Array.isArray(parsed.site_ids) ? parsed.site_ids : [];
  const density = ((parsed.density as string) === 'compact' ? 'compact' : 'normal') as
    | 'normal'
    | 'compact';
  const viewMode: ViewMode = (parsed.view_mode as string) === 'heatmap' ? 'heatmap' : 'bars';
  const sortBy: SortBy = (() => {
    const v = parsed.sort_by as string;
    if (v === 'last_image' || v === 'trap_nights') return v;
    return 'name';
  })();

  const { data: sites } = useQuery({
    queryKey: ['sites', projectId],
    queryFn: () => sitesApi.list(projectId!),
    enabled: projectId !== undefined,
  });
  const { data: tagOptions } = useQuery({
    queryKey: ['site-tags', projectId],
    queryFn: () => sitesApi.getTags(projectId!),
    enabled: projectId !== undefined,
  });

  const filterValues = useMemo<Record<string, FilterValue>>(
    () => ({
      date_from: startDate ?? undefined,
      date_to: endDate ?? undefined,
      tags: tagValues.length > 0 ? tagValues : undefined,
      site_ids: siteIdValues.length > 0 ? siteIdValues : undefined,
    }),
    [startDate, endDate, tagValues, siteIdValues],
  );

  const writeAll = (
    next: Record<string, FilterValue | undefined>,
  ) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      density: density === 'normal' ? undefined : density,
      view_mode: viewMode === 'bars' ? undefined : viewMode,
      sort_by: sortBy === 'name' ? undefined : sortBy,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), {
      replace: true,
    });
  };

  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () => {
    // Keep display controls; only wipe the four data filters.
    writeAll({
      date_from: undefined,
      date_to: undefined,
      tags: undefined,
      site_ids: undefined,
    });
  };
  const onDisplayChange = (key: string, value: string) => writeAll({ [key]: value });

  const filterFields = useMemo<FilterFieldDef[]>(
    () => [
      {
        kind: 'multi-select',
        key: 'site_ids',
        label: t('images.filter.sites', 'Sites'),
        options: (sites ?? []).map((s) => ({ label: s.name, value: String(s.id) })),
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
        kind: 'date-range',
        fromKey: 'date_from',
        toKey: 'date_to',
        label: t('images.filter.dateRange', 'Date range'),
      },
    ],
    [sites, tagOptions],
  );

  const displayControls = useMemo<DisplayControlDef[]>(
    () => [
      {
        key: 'view_mode',
        label: t('insights.filter.viewMode', 'View mode'),
        options: [
          { value: 'bars', label: t('timeline.display.bars', 'Bars') },
          { value: 'heatmap', label: t('timeline.display.heatmap', 'Heatmap') },
        ],
      },
      {
        key: 'sort_by',
        label: t('timeline.display.sortRows', 'Sort rows'),
        options: [
          { value: 'name', label: t('timeline.display.siteName', 'Site name') },
          { value: 'last_image', label: t('timeline.display.lastImage', 'Last image') },
          { value: 'trap_nights', label: t('timeline.display.daysWithImages', 'Days with images') },
        ],
      },
      {
        key: 'density',
        label: t('timeline.display.density', 'Row density'),
        options: [
          { value: 'normal', label: t('timeline.display.normal', 'Normal') },
          { value: 'compact', label: t('timeline.display.compact', 'Compact') },
        ],
      },
    ],
    [],
  );

  const displayValues: Record<string, string> = {
    view_mode: viewMode,
    sort_by: sortBy,
    density: density,
  };

  const siteIdsFromTags = useMemo(() => {
    if (tagValues.length === 0 && siteIdValues.length === 0) return undefined;
    const ids = new Set<string>(siteIdValues);
    if (tagValues.length > 0 && sites) {
      const tagSet = new Set(tagValues);
      for (const s of sites) {
        if (s.tags?.some((tag) => tagSet.has(tag))) ids.add(String(s.id));
      }
    }
    return ids.size === 0 ? '0' : Array.from(ids).join(',');
  }, [tagValues, siteIdValues, sites]);
  const noSite = useNoSiteText(projectId, noSiteSentence.onTimeline, siteIdsFromTags !== undefined);

  const { data, isLoading } = useQuery<TimelineResponse>({
    queryKey: ['statistics', 'timeline', projectId, startDate, endDate, siteIdsFromTags, viewMode === 'heatmap'],
    queryFn: () =>
      statisticsApi.getTimeline(projectId!, {
        site_ids: siteIdsFromTags,
        start_date: startDate ?? undefined,
        end_date: endDate ?? undefined,
        // The cells are only drawn in heatmap mode. viewMode is in the key
        // above so switching to it refetches with them.
        include_heatmap: viewMode === 'heatmap',
      }),
    enabled: projectId !== undefined,
  });

  const orderedData = useMemo<TimelineResponse | undefined>(() => {
    if (!data) return undefined;
    const trapNightsBySite = new Map<string, number>();
    for (const site of data.sites) {
      const total = site.intervals.reduce((s, iv) => s + iv.trap_nights, 0);
      trapNightsBySite.set(site.site_id ?? '', total);
    }

    const compare = (a: TimelineSite, b: TimelineSite): number => {
      if (sortBy === 'last_image') {
        const av = a.last_image_day ?? '';
        const bv = b.last_image_day ?? '';
        if (av === bv) return a.site_name.localeCompare(b.site_name);
        return bv.localeCompare(av);
      }
      if (sortBy === 'trap_nights') {
        const av = trapNightsBySite.get(a.site_id ?? '') ?? 0;
        const bv = trapNightsBySite.get(b.site_id ?? '') ?? 0;
        if (av === bv) return a.site_name.localeCompare(b.site_name);
        return bv - av;
      }
      return a.site_name.localeCompare(b.site_name);
    };

    const sorted = [...data.sites].sort(compare);
    return { ...data, sites: sorted };
  }, [data, sortBy]);

  const subtitle = t('timeline.page.subtitle', 'Per-site activity over time, with a strip showing how many sites delivered images each day');

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('timeline.page.title', 'Timeline')}
        caption={subtitle}
      />
      <FilterBar
        fields={filterFields}
        values={filterValues}
        onChange={onFilterChange}
        onClearAll={onClearAll}
        displayControls={displayControls}
        displayValues={displayValues}
        onDisplayChange={onDisplayChange}
      />

      {!projectId || isLoading || !orderedData ? (
        <div className="rounded-lg border bg-card p-12 text-center text-sm text-muted-foreground">
          {t('common.loadingDots', 'Loading...')}
        </div>
      ) : orderedData.sites.length === 0 ? (
        <div className="rounded-lg border bg-card p-4">
          <p className="p-8 text-center text-sm text-muted-foreground">
            {t('timeline.page.none', 'No site activity matches the current filters.')}
          </p>
          {/* A project whose cameras all lack GPS lands here: say why. */}
          <CardCaption className="mt-3" parts={[noSite]} />
        </div>
      ) : (
        <div className="rounded-lg border bg-card p-4 relative">
          {viewMode === 'heatmap' && (
            <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>{t('timeline.page.imagesPerDay', 'Images per day')}</span>
              {HEATMAP_BINS.map((bin) => (
                <span key={bin.min} className="inline-flex items-center gap-1">
                  <span
                    className="inline-block w-4 h-3 rounded-sm border border-black/10"
                    style={{ backgroundColor: bin.fill }}
                    aria-hidden="true"
                  />
                  <span>{bin.label}</span>
                </span>
              ))}
            </div>
          )}
          <DeploymentTimelineChart
            data={orderedData}
            density={density}
            viewMode={viewMode}
            onZoom={(from, to) => writeAll({ date_from: from, date_to: to })}
          />
          <CardCaption
            className="mt-3"
            parts={[
              t('timeline.caption.sites', {
                count: orderedData.metrics.site_count,
                defaultValue_one: '{{count}} site',
                defaultValue_other: '{{count}} sites',
              }),
              t('timeline.caption.days', {
                count: orderedData.metrics.total_trap_nights,
                shown: formatNumber(orderedData.metrics.total_trap_nights),
                defaultValue_one: '{{shown}} day with images',
                defaultValue_other: '{{shown}} days with images',
              }),
              t('timeline.caption.busiestDay', {
                count: orderedData.metrics.max_concurrent_cameras,
                defaultValue_one: 'busiest day {{count}} site',
                defaultValue_other: 'busiest day {{count}} sites',
              }),
              t('timeline.caption.zoom', 'Drag to zoom in'),
              noSite,
            ]}
          />
        </div>
      )}

      <PlotExplainer
        plotKey="deployment-timeline"
        what={
          <p>
            {t('timeline.what.rows', 'One row per site. A day shows fill when a camera at the site gave any sign of life that day, either an image or a daily health report. A day with neither shows as a gap. The strip below counts how many sites gave a sign of life on each day. Heatmap mode replaces the bars with one cell per day, coloured by how many images arrived that day.')}
          </p>
        }
        how={
          <p>
            {t('timeline.how.days', 'A day is filled when a camera at the site sent at least one image or one daily check-in that day. A day with neither leaves a gap, so visible gaps mean the site went silent. The status dot follows the Cameras-page rule (active if a camera at the site checked in within the last week). Faint ticks mark the day a new deployment started. In heatmap mode, day cells switch to weekly cells once the visible range goes past a year.')}
          </p>
        }
      />
    </div>
  );
};
