/**
 * Trend: the detection rate over time, with its uncertainty.
 *
 * The site is the sampling unit. Each site gets its own rate, and a line is
 * the mean of those rates per week or month with a 95% confidence band. The
 * maths runs server-side (utils/rate_trend.py in the API) and this page is
 * purely presentational. The desktop AddaxAI has the same page with the same
 * statistic, keep the two in step.
 *
 * Lines chooses what a line is: every species in the filter summed, one line
 * per species in one chart, or one chart per species. The last one gives each
 * species its own y-axis, for a rare species next to a common one. It sits in
 * the filter bar, Period under Display.
 */
import React, { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { t } from 'i18next';
import { Trans, useTranslation } from 'react-i18next';

import { useProject } from '../../contexts/ProjectContext';
import { sitesApi } from '../../api/sites';
import { imagesApi } from '../../api/images';
import { statisticsApi } from '../../api/statistics';
import type { RateTrendResponse, TrendPeriodSize } from '../../api/types';
import { PageHeader } from '../../components/layout/PageHeader';
import { PlotExplainer, type PlotReference } from '../../components/plots/PlotExplainer';
import { RateTrendChart, seriesLabel, trendEmptyText } from '../../components/plots/RateTrendChart';
import { noSiteSentence, useNoSiteText } from '../../components/sites/NoSiteNote';
import { Callout } from '../../components/ui/Callout';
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
import { LABELS_FIELD, LABELS_SCHEMA, labelSourceLabel, labelSourceParam } from '../../lib/labels-filter';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';
import { normalizeLabel } from '../../utils/labels';

const FILTER_SCHEMA: FilterSchema = {
  species: 'string[]',
  date_from: 'date',
  date_to: 'date',
  tags: 'string[]',
  site_ids: 'string[]',
  ...LABELS_SCHEMA,
  lines: 'string',
  period: 'string',
};

// Summed is the default: the empty value of the field, so it stays out of the
// URL and off the chip row, and Clear all returns to it.
const LINES_DEFAULT_LABEL = t('trend.lines.summed', 'Summed');
const LINES_OPTIONS = [
  { value: 'species', label: t('trend.lines.species', 'Per species') },
  { value: 'charts', label: t('trend.lines.charts', 'One chart per species') },
];
type Lines = 'summed' | 'species' | 'charts';

const PERIOD_OPTIONS = [
  { value: 'week', label: t('trend.period.week', 'Weekly') },
  { value: 'month', label: t('trend.period.month', 'Monthly') },
];

// More lines than this cannot be told apart. The server refuses them too
// (MAX_SPECIES_LINES in utils/rate_trend.py).
const MAX_SPECIES_LINES = 4;

// Citations are not translated
/* eslint-disable i18next/no-literal-string, no-restricted-syntax */
const REFERENCES: PlotReference[] = [
  {
    citation:
      'Rovero, F., & Marshall, A. R. (2009). Camera trapping photographic rate as an index ' +
      'of density in forest ungulates. Journal of Applied Ecology, 46(5), 1011-1017.',
    url: 'https://doi.org/10.1111/j.1365-2664.2009.01705.x',
  },
  {
    citation:
      'Sweetapple, P., & Hickling, G. (2024). Animal pests: camera trap catch indices for ' +
      'deer and goats, version 1.0 (DOCCM-7605340). Department of Conservation, New Zealand.',
    url: 'https://www.doc.govt.nz/globalassets/documents/science-and-technical/inventory-monitoring/camera-trap-catch-indices-for-deer-goats.pdf',
  },
];
/* eslint-enable i18next/no-literal-string, no-restricted-syntax */

const MESSAGE_BOX = 'rounded-lg border bg-card p-12 text-center text-sm text-muted-foreground'; // eslint-disable-line no-restricted-syntax -- class names

export const TrendPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;

  const [searchParams, setSearchParams] = usePersistedFilterParams('trend', FILTER_SCHEMA);
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);

  const speciesValues = Array.isArray(parsed.species) ? parsed.species : [];
  const startDate = (parsed.date_from as string) || null;
  const endDate = (parsed.date_to as string) || null;
  const tagValues = Array.isArray(parsed.tags) ? parsed.tags : [];
  const siteIdValues = Array.isArray(parsed.site_ids) ? parsed.site_ids : [];
  const labelSource = labelSourceParam(parsed.labels);
  const lines: Lines = parsed.lines === 'species' || parsed.lines === 'charts' ? parsed.lines : 'summed';
  // Until the user picks one, the server chooses week or month from the span
  // of the data.
  const pickedPeriod: TrendPeriodSize | undefined =
    parsed.period === 'week' || parsed.period === 'month' ? parsed.period : undefined;

  // Every label, people and vehicles included: whether visitors change what
  // the animals do is a question this page is for.
  const { data: allSpeciesList } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: projectId !== undefined,
  });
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

  const speciesOptions = useMemo(
    () =>
      (allSpeciesList ?? [])
        .filter((s) => String(s.value).toLowerCase() !== 'empty')
        .map((s) => ({ value: String(s.value), label: normalizeLabel(String(s.value)) })),
    [allSpeciesList],
  );

  const filterValues = useMemo<Record<string, FilterValue>>(
    () => ({
      species: speciesValues.length > 0 ? speciesValues : undefined,
      date_from: startDate ?? undefined,
      date_to: endDate ?? undefined,
      tags: tagValues.length > 0 ? tagValues : undefined,
      site_ids: siteIdValues.length > 0 ? siteIdValues : undefined,
      labels: labelSource,
      lines: lines === 'summed' ? undefined : lines,
    }),
    [speciesValues, startDate, endDate, tagValues, siteIdValues, labelSource, lines],
  );

  const writeAll = (next: Record<string, FilterValue | undefined>) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      period: pickedPeriod,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), { replace: true });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () =>
    writeAll({
      species: undefined,
      date_from: undefined,
      date_to: undefined,
      tags: undefined,
      site_ids: undefined,
      labels: undefined,
      lines: undefined,
    });
  const onDisplayChange = (key: string, value: string) => writeAll({ [key]: value });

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

  const filterFields = useMemo<FilterFieldDef[]>(
    () => [
      {
        kind: 'multi-select',
        key: 'species',
        label: t('insights.filter.species', 'Species'),
        options: speciesOptions,
        placeholder: t('insights.filter.allSpecies', 'All species'),
        summary: (n) => t('insights.filter.speciesCount', {
          count: n,
          defaultValue_one: '{{count}} species',
          defaultValue_other: '{{count}} species',
        }),
      },
      // What a line is. Not a filter, but the main choice of the page, so it
      // sits in the bar like Metric on the Map. Site tags make room in More.
      {
        kind: 'select',
        key: 'lines',
        label: t('trend.lines.label', 'Lines'),
        placeholder: LINES_DEFAULT_LABEL,
        options: LINES_OPTIONS,
      },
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
        primary: false,
      },
      {
        kind: 'date-range',
        fromKey: 'date_from',
        toKey: 'date_to',
        label: t('images.filter.dateRange', 'Date range'),
      },
      LABELS_FIELD,
    ],
    [speciesOptions, sites, tagOptions],
  );

  const displayControls = useMemo<DisplayControlDef[]>(
    () => [{ key: 'period', label: t('trend.period.label', 'Period'), options: PERIOD_OPTIONS }],
    [],
  );

  // A line per species needs a short list of them. With none or too many
  // the page says so instead of drawing a part of the selection.
  const perSpecies = lines !== 'summed';
  const canDraw = !perSpecies || (speciesValues.length >= 1 && speciesValues.length <= MAX_SPECIES_LINES);

  const { data, isLoading } = useQuery<RateTrendResponse>({
    queryKey: [
      'statistics',
      'rate-trend',
      projectId,
      speciesValues.join(','),
      startDate,
      endDate,
      siteIdsFromTags,
      labelSource ?? 'merged',
      pickedPeriod ?? 'auto',
      perSpecies,
    ],
    queryFn: () =>
      statisticsApi.getRateTrend(projectId!, {
        species: speciesValues.length > 0 ? speciesValues.join(',') : undefined,
        start_date: startDate ?? undefined,
        end_date: endDate ?? undefined,
        site_ids: siteIdsFromTags,
        source: labelSource,
        granularity: pickedPeriod,
        per_species: perSpecies,
      }),
    enabled: projectId !== undefined && canDraw,
  });

  const periodSize: TrendPeriodSize = pickedPeriod ?? data?.granularity ?? 'week';
  const displayValues = { period: periodSize };

  // Photos without a site are not in this rate: a rate needs a site.
  const noSite = useNoSiteText(
    projectId,
    noSiteSentence.inRates,
    siteIdsFromTags !== undefined,
  );

  const emptyText = data ? trendEmptyText(data.series[0]?.periods ?? [], periodSize) : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('trend.page.title', 'Trend')}
        caption={t('trend.page.subtitle', 'Detection rate over time, with its uncertainty')}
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

      {!canDraw ? (
        <Callout variant="info">
          {t('trend.page.pick', 'Pick one to four species to draw a line for each, or set Lines to Summed.')}
        </Callout>
      ) : isLoading || !data ? (
        <div className={MESSAGE_BOX}>{t('trend.page.loading', 'Working out the rate of every site')}</div>
      ) : emptyText ? (
        <div className={MESSAGE_BOX}>{emptyText}</div>
      ) : (
        <div className="rounded-lg border bg-card p-4">
          {lines === 'charts' && data.series.length > 1 ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-6 gap-y-4">
              {data.series.map((s, i) => (
                <RateTrendChart
                  key={s.species}
                  series={[s]}
                  periodSize={periodSize}
                  colorOffset={i}
                  title={seriesLabel(s)}
                  className="h-64"
                />
              ))}
            </div>
          ) : (
            <RateTrendChart series={data.series} periodSize={periodSize} />
          )}

          <CardCaption
            className="mt-3"
            parts={[
              labelSourceLabel(labelSource),
              data.metadata.independence_interval_minutes > 0
                ? t('insights.caption.interval', 'Independence interval {{minutes}} min', {
                    minutes: data.metadata.independence_interval_minutes,
                  })
                : t('insights.caption.noInterval', 'No independence interval, every image counts as its own event'),
              noSite,
            ]}
          />
        </div>
      )}

      <PlotExplainer
        plotKey="trend"
        what={
          <>
            <p>
              {t('trend.what.rate', 'Each site gets its own detection rate. A line is the average of those site rates per week or month, and the band around it shows how sure that average is. With more sites, or sites that agree, the band is narrower. Hover a point for its dates, its 95% confidence interval and the number of sites behind it.')}
            </p>
            <p>
              <Trans
                i18nKey="trend.what.lines"
                defaults="Lines chooses what a line is. <em>Summed</em> draws one line for every species in the filter together. <em>Per species</em> draws a line for each of up to four species. <em>One chart per species</em> gives each its own chart and scale, for a rare species next to a common one."
                components={{ em: <em /> }}
              />
            </p>
            <p>
              {t('trend.what.index', 'The rate is an index of how often animals pass the cameras, not a count of them. It can track density closely (Rovero & Marshall 2009), but it also rises and falls with how active animals are, for example between seasons.')}
            </p>
          </>
        }
        how={
          <>
            <p>
              {t('trend.how.rate', 'Per site, rate = detections / trap nights × 100. A detection counts individuals, the largest group seen in each independent event. A trap night is one day a camera stood at the site, so two cameras at one site are two trap nights a day. A site with trap nights and no detections is a rate of zero. Sites in a merged group count as one site.')}
            </p>
            <p>
              {t('trend.how.interval', "Then the mean and standard deviation across the n sites, and the 95% confidence interval = mean ± t × SD / √n, with t from Student's distribution for n − 1 degrees of freedom, the method of New Zealand's camera trap catch index (Sweetapple & Hickling 2024). The lower bound stops at zero. With few sites the interval is wide and rough, so read the number of sites next to it.")}
            </p>
            <p>
              {t('trend.how.periods', 'A site counts in a week or month when it was active on at least 80% of its days, so a camera that started or stopped partway does not distort the period. A period without such a site is a gap, not a zero, and so is a week or month the date range cuts short. Photos without a site are left out.')}
            </p>
            <p>
              {t('trend.how.dashboard', 'The average of the site rates differs from the single rate on the dashboard when sites ran for different lengths of time. Here every site weighs the same.')}
            </p>
          </>
        }
        references={REFERENCES}
      />
    </div>
  );
};
