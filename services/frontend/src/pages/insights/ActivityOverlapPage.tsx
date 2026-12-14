/**
 * Insights -> Activity overlap page.
 *
 * Lets the user pick 1 or 2 species, restricts by date range and camera tags,
 * and renders a circular-KDE overlay with bootstrap-CI Δ readout. Mirrors
 * the AddaxAI WebUI page so the two products feel the same.
 *
 * Filter state lives in the URL via filtersFromSearchParams /
 * filtersToSearchParams. The math (KDE, bootstrap, sun-time transform)
 * runs server-side; this page is purely presentational.
 */
import React, { useEffect, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { parseISO } from 'date-fns';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';
import { Loader2 } from 'lucide-react';

import { useProject } from '../../contexts/ProjectContext';
import { sitesApi } from '../../api/sites';
import { imagesApi } from '../../api/images';
import { statisticsApi } from '../../api/statistics';
import type {
  ActivityOverlapResponse,
  SampleSizeWarning,
  TimeAxis,
} from '../../api/types';
import { InsightsPageLayout } from '../../components/layout/InsightsPageLayout';
import { CardCaption } from '../../components/ui/CardCaption';
import { PlotExplainer, type PlotReference } from '../../components/plots/PlotExplainer';
import {
  ActivityOverlapChart,
  SPECIES_A_COLOR,
  SPECIES_B_COLOR,
} from '../../components/plots/ActivityOverlapChart';
import {
  FilterBar,
  type DisplayControlDef,
  type FilterFieldDef,
  type FilterValue,
} from '../../components/ui/FilterBar';
import { normalizeLabel } from '../../utils/labels';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../../lib/filter-url';

import { LABELS_FIELD, LABELS_SCHEMA, labelSourceParam } from '../../lib/labels-filter';
import { formatDate } from '../../utils/datetime';
import { formatDecimals, formatNumber } from '../../utils/numbers';

const FILTER_SCHEMA: FilterSchema = {
  species_a: 'string',
  species_b: 'string',
  date_from: 'date',
  date_to: 'date',
  tags: 'string[]',
  site_ids: 'string[]',
  time_axis: 'string',
  ...LABELS_SCHEMA,
};

const DIEL_LABEL: Record<string, string> = {
  diurnal: t('activity.diel.diurnal', 'Diurnal'),
  nocturnal: t('activity.diel.nocturnal', 'Nocturnal'),
  crepuscular: t('activity.diel.crepuscular', 'Crepuscular'),
  cathemeral: t('activity.diel.cathemeral', 'Cathemeral'),
};

const SAMPLE_WARNING_LABEL: Record<SampleSizeWarning, string> = {
  low_n_30: t('activity.sample.tooFew', 'Too few detections, interpret with caution'),
  low_n_50: t('activity.sample.small', 'Small sample, using Δ₁'),
  low_n_75: t('activity.sample.unreliable', 'Δ₄ may be unreliable below n=75'),
};

// Citations are not translated
/* eslint-disable i18next/no-literal-string, no-restricted-syntax */
const REFERENCES: PlotReference[] = [
  {
    citation:
      'Vazquez, C., Rowcliffe, J. M., Spoelstra, K., & Jansen, P. A. (2019). Comparing diel ' +
      'activity patterns of wildlife across latitudes and seasons: time transformations using ' +
      'day length. Methods in Ecology and Evolution, 10(12), 2057–2066.',
    url: 'https://besjournals.onlinelibrary.wiley.com/doi/10.1111/2041-210X.13290',
  },
  {
    citation:
      'Bennie, J. J., Duffy, J. P., Inger, R., & Gaston, K. J. (2014). Biogeography of time ' +
      'partitioning in mammals. PNAS, 111(38), 13727–13732.',
    url: 'https://www.pnas.org/doi/10.1073/pnas.1216063110',
  },
];
/* eslint-enable i18next/no-literal-string, no-restricted-syntax */

export const ActivityOverlapPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;

  const [searchParams, setSearchParams] = usePersistedFilterParams('activity-overlap', FILTER_SCHEMA);
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);

  const speciesA = (parsed.species_a as string) || null;
  const speciesB = (parsed.species_b as string) || null;
  const startDate = (parsed.date_from as string) || null;
  const endDate = (parsed.date_to as string) || null;
  const tagValues = Array.isArray(parsed.tags) ? parsed.tags : [];
  const siteIdValues = Array.isArray(parsed.site_ids) ? parsed.site_ids : [];
  const timeAxis = ((parsed.time_axis as string) || 'clock') as TimeAxis;
  const labelSource = labelSourceParam(parsed.labels);

  // Full species list for the A / B dropdowns. Same source the Images
  // page filter uses, so the two screens stay in sync. The dashboard's
  // species-distribution endpoint caps at top 10, which silently hid
  // anything past the 10th most-detected species from this picker.
  const { data: allSpeciesList } = useQuery({
    queryKey: ['species', projectId],
    queryFn: () => imagesApi.getSpecies(projectId),
    enabled: projectId !== undefined,
  });

  // Top-N by count, used only to pick a sensible default for species A
  // on first load (most-detected species is the most useful starting
  // point). Not used to populate the dropdown.
  const { data: topSpeciesList } = useQuery({
    queryKey: ['statistics', 'species', projectId],
    queryFn: () => statisticsApi.getSpeciesDistribution(projectId),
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

  const filterValues = useMemo<Record<string, FilterValue>>(
    () => ({
      species_a: speciesA ?? undefined,
      species_b: speciesB ?? undefined,
      date_from: startDate ?? undefined,
      date_to: endDate ?? undefined,
      tags: tagValues.length > 0 ? tagValues : undefined,
      site_ids: siteIdValues.length > 0 ? siteIdValues : undefined,
      labels: labelSource,
    }),
    [speciesA, speciesB, startDate, endDate, tagValues, siteIdValues, labelSource],
  );

  const writeAll = (next: Record<string, FilterValue | undefined>) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      time_axis: timeAxis === 'clock' ? undefined : timeAxis,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), {
      replace: true,
    });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () =>
    writeAll({
      species_a: undefined,
      species_b: undefined,
      date_from: undefined,
      date_to: undefined,
      tags: undefined,
      site_ids: undefined,
      labels: undefined,
    });
  const onDisplayChange = (key: string, value: string) => writeAll({ [key]: value });

  // Auto-select the most-detected species as A on first load so the page
  // shows a chart instead of an empty state.
  useEffect(() => {
    if (!speciesA && topSpeciesList && topSpeciesList.length > 0) {
      onFilterChange({ species_a: topSpeciesList[0].species });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topSpeciesList, speciesA]);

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

  const speciesOptions = useMemo(
    () =>
      // Empty is an image-level pseudo-label (no detections), an overlap
      // against it is meaningless. Person stays, human-wildlife overlap is
      // a legitimate question.
      (allSpeciesList ?? [])
        .filter((s) => String(s.value) !== 'empty')
        .map((s) => ({
          value: String(s.value),
          label: normalizeLabel(String(s.value)),
        })),
    [allSpeciesList],
  );

  const filterFields = useMemo<FilterFieldDef[]>(
    () => [
      {
        kind: 'select',
        key: 'species_a',
        label: t('activity.filter.speciesA', 'Species A'),
        options: speciesOptions,
        placeholder: t('activity.filter.pickA', 'Pick species A'),
      },
      {
        kind: 'select',
        key: 'species_b',
        label: t('activity.filter.speciesB', 'Species B'),
        options: speciesOptions.filter((o) => o.value !== speciesA),
        placeholder: t('activity.filter.optionalB', 'Optional second species'),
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
        // Species A and B, Sites and Date range fill the four inline cells.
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
    [speciesOptions, speciesA, sites, tagOptions],
  );

  const displayControls = useMemo<DisplayControlDef[]>(
    () => [
      {
        key: 'time_axis',
        label: t('activity.filter.timeAxis', 'Time axis'),
        options: [
          { value: 'clock', label: t('activity.filter.clock', 'Clock') },
          { value: 'sun', label: t('activity.filter.sun', 'Sun') },
        ],
      },
    ],
    [],
  );

  const displayValues = { time_axis: timeAxis };

  const { data, isLoading } = useQuery<ActivityOverlapResponse>({
    queryKey: [
      'statistics',
      'activity-overlap',
      projectId,
      speciesA,
      speciesB,
      startDate,
      endDate,
      siteIdsFromTags,
      timeAxis,
      labelSource ?? 'merged',
    ],
    queryFn: () =>
      statisticsApi.getActivityOverlap(projectId!, {
        species_a: speciesA!,
        species_b: speciesB ?? undefined,
        site_ids: siteIdsFromTags,
        start_date: startDate ?? undefined,
        end_date: endDate ?? undefined,
        time_axis: timeAxis,
        source: labelSource,
      }),
    enabled: projectId !== undefined && !!speciesA,
  });

  const subtitle = speciesA
    ? t('activity.page.subtitle', 'Circular KDE of detection times, von Mises smoothing. Δ ranges 0 (disjoint) to 1 (identical).')
    : t('activity.page.subtitleEmpty', 'Pick a species to compare diel activity patterns');

  return (
    <InsightsPageLayout title={t('activity.page.title', 'Activity overlap')} subtitle={subtitle}>
      <FilterBar
        fields={filterFields}
        values={filterValues}
        onChange={onFilterChange}
        onClearAll={onClearAll}
        displayControls={displayControls}
        displayValues={displayValues}
        onDisplayChange={onDisplayChange}
      />

      {!speciesA ? (
        <div className="rounded-lg border bg-card p-12 text-center text-sm text-muted-foreground">
          {t('activity.page.pick', 'Pick a species above to load the chart.')}
        </div>
      ) : isLoading || !data ? (
        <div className="rounded-lg border bg-card p-4">
          <div className="h-[420px] flex flex-col items-center justify-center gap-4">
            <Loader2 className="h-8 w-8 animate-spin text-primary" />
            <p className="text-sm text-muted-foreground text-center max-w-md">
              {t('activity.page.loading', 'Fitting activity curves and bootstrap overlap CI')}
            </p>
          </div>
        </div>
      ) : (
        <>
          <div className="rounded-lg border bg-card p-4">
            <div className="h-[420px]">
              <ActivityOverlapChart data={data} />
            </div>
            <CardCaption
              className="mt-3"
              parts={[
                t('activity.caption.timezone', 'Timezone {{timezone}}', { timezone: data.project_timezone }),
                t('insights.caption.interval', 'Independence interval {{minutes}} min', {
                  minutes: data.independence_interval_minutes_recorded,
                }),
                data.time_axis === 'sun'
                  ? t('activity.caption.axisSun', 'Axis sun (Vazquez 2019 anchored)')
                  : t('activity.caption.axisClock', 'Axis clock'),
                data.time_axis === 'clock' && data.sun_bands_reference_date
                  && t('activity.caption.sunBands', 'Sun bands drawn for {{date}}', {
                    date: formatDate(parseISO(data.sun_bands_reference_date)),
                  }),
              ]}
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <SpeciesSummaryCard
              label={data.species_a.label}
              n={data.species_a.n}
              dielClass={data.species_a.diel_class}
              warning={data.species_a.sample_size_warning}
              color={SPECIES_A_COLOR}
            />
            {data.species_b && (
              <SpeciesSummaryCard
                label={data.species_b.label}
                n={data.species_b.n}
                dielClass={data.species_b.diel_class}
                warning={data.species_b.sample_size_warning}
                color={SPECIES_B_COLOR}
              />
            )}
          </div>

          {data.overlap && (
            <div className="rounded-lg border bg-card p-4 text-sm">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div>
                  <span className="font-semibold">
                    {t('activity.result.overlap', 'Overlap Δ {{estimator}} = {{value}}', {
                      estimator: data.overlap.delta_estimator === 'delta1' ? '₁' : '₄',
                      value: formatDecimals(data.overlap.delta, 3),
                    })}
                  </span>
                  <span className="text-muted-foreground ml-2">
                    {t('activity.result.interval', {
                      count: data.overlap.bootstrap_reps,
                      low: formatDecimals(data.overlap.ci_low, 3),
                      high: formatDecimals(data.overlap.ci_high, 3),
                      n: data.overlap.min_n,
                      defaultValue_one: '95% CI [{{low}}, {{high}}] from {{count}} bootstrap rep, min n = {{n}}',
                      defaultValue_other: '95% CI [{{low}}, {{high}}] from {{count}} bootstrap reps, min n = {{n}}',
                    })}
                  </span>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      <PlotExplainer
        plotKey="activity-overlap"
        what={
          <p>
            {t('activity.what.curves', 'Each curve is a smoothed picture of when a species is active across the 24-hour day, built from its detection times. When two species are shown, the shaded region between them is the overlap coefficient Δ, which goes from 0 (never active at the same time) to 1 (identical patterns).')}
          </p>
        }
        how={
          <>
            <p>
              {t('activity.how.smoothing', 'The curves smooth the raw detection times with a circular kernel so neighbouring hours contribute to each other. Δ comes with a 95% confidence interval from a small bootstrap. Δ₄ is reported when both species have at least 50 detections, Δ₁ below that.')}
            </p>
            <p>
              {t('activity.how.sun', "Sun mode anchors each detection to its date's sunrise and sunset (Vazquez et al. 2019) so activity collected across seasons shares a common reference frame. It falls back to clock time when no camera location is set.")}
            </p>
            <p>
              {t('activity.how.diel', 'Each species is labelled diurnal, nocturnal, crepuscular, or cathemeral following Bennie et al. 2014: dominant phase when its share of the density is at least 70%, otherwise cathemeral.')}
            </p>
          </>
        }
        references={REFERENCES}
      />
    </InsightsPageLayout>
  );
};

interface SpeciesSummaryCardProps {
  label: string;
  n: number;
  dielClass: string;
  warning: SampleSizeWarning | null;
  color: string;
}

const SpeciesSummaryCard: React.FC<SpeciesSummaryCardProps> = ({
  label,
  n,
  dielClass,
  warning,
  color,
}) => {
  const { t } = useTranslation();
  return (
    <div className="rounded-lg border bg-card p-4 text-sm space-y-1">
      <div className="flex items-center gap-2">
        <span className="inline-block h-3 w-3 rounded-full" style={{ backgroundColor: color }} />
        <span className="font-semibold">{normalizeLabel(label)}</span>
      </div>
      <p className="text-muted-foreground">
        {t('activity.result.species', {
          count: n,
          shown: formatNumber(n),
          diel: DIEL_LABEL[dielClass] ?? dielClass,
          defaultValue_one: 'n = {{shown}} detection, {{diel}}',
          defaultValue_other: 'n = {{shown}} detections, {{diel}}',
        })}
      </p>
      {warning && (
        <p className="text-amber-700 dark:text-amber-400">
          {SAMPLE_WARNING_LABEL[warning]}
        </p>
      )}
    </div>
  );
};
