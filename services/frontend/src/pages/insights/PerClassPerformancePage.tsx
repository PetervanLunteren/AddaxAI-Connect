/**
 * Insights -> Performance page.
 *
 * Per-class precision, recall, F1, plus macro and weighted averages.
 * Mirrors the Confusion matrix treatment: shared FilterBar, URL-synced
 * top-N + filters, "Other" folding for the long tail, and the diverging
 * F1 palette from AddaxAI WebUI.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { t } from 'i18next';
import { Trans, useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router-dom';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';
import { Loader2, Target } from 'lucide-react';

import {
  performanceApi,
  type PerformanceData,
  type PerformanceSiteRow,
} from '../../api/performance';
import { SortableHeader, type SortState } from '../../components/ui/SortableHeader';
import { sitesApi } from '../../api/sites';
import { statisticsApi } from '../../api/statistics';
import { Card, CardContent } from '../../components/ui/Card';
import {
  FilterBar,
  type DisplayControlDef,
  type FilterFieldDef,
  type FilterValue,
} from '../../components/ui/FilterBar';
import { InsightsPageLayout } from '../../components/layout/InsightsPageLayout';
import { PerformanceSummaryCards } from '../../components/performance/PerformanceSummaryCards';
import { CardCaption } from '../../components/ui/CardCaption';
import { PlotExplainer } from '../../components/plots/PlotExplainer';
import { normalizeLabel, DETECTOR_CATEGORIES } from '../../utils/labels';
import {
  computeDetailedMetrics,
  f1DivergingColor,
  filterPerformanceClasses,
  formatPercent,
  isShownClass,
  labelFilterOptions,
  performanceImagesUrl,
} from '../../utils/performance-metrics';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../../lib/filter-url';
import { formatNumber } from '../../utils/numbers';

const OTHER_LABEL = 'other';

const classCount = (count: number): string =>
  t('performance.filter.classes', {
    count,
    defaultValue_one: '{{count}} class',
    defaultValue_other: '{{count}} classes',
  });

const TOP_N_VALUES: { value: string; label: string }[] = [
  { value: '10', label: classCount(10) },
  { value: '20', label: classCount(20) },
  { value: '50', label: classCount(50) },
  { value: 'all', label: t('performance.filter.allClasses', 'All classes') },
];

const FILTER_SCHEMA: FilterSchema = {
  date_from: 'date',
  date_to: 'date',
  tags: 'string[]',
  site_ids: 'string[]',
  // Same mental model as the Labels filter on the Images page: empty means
  // all, a selection narrows every number on the page to those classes.
  species: 'string[]',
  top_n: 'string',
};

const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';
const asStringArray = (v: string | string[] | undefined): string[] =>
  Array.isArray(v) ? v : [];

interface ClassRow {
  className: string;
  displayName: string;
  support: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  isDetectorCategory: boolean;
  isOther: boolean;
}

function f1FromPrecisionRecall(p: number | null, r: number | null): number | null {
  if (p === null || r === null) return null;
  if (p + r <= 0) return null;
  return (2 * p * r) / (p + r);
}

function metricsForClass(data: PerformanceData, idx: number): {
  support: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
} {
  const tp = data.matrix[idx][idx];
  const support = data.matrix_row_totals[idx];
  const colTotal = data.matrix_col_totals[idx];
  const precision = colTotal > 0 ? tp / colTotal : null;
  const recall = support > 0 ? tp / support : null;
  return { support, precision, recall, f1: f1FromPrecisionRecall(precision, recall) };
}

/**
 * Build the rows we'll render. Top-N keeps the biggest classes; the rest
 * fold into a single "Other" row whose precision / recall / F1 treat the
 * folded group as one virtual class. Detector categories (empty, person,
 * vehicle) are kept in the table but flagged so they can be styled muted
 * and dropped from averages.
 */
function buildRows(data: PerformanceData, topN: number | null): ClassRow[] {
  const order = data.matrix_classes
    .map((cls, idx) => {
      const m = metricsForClass(data, idx);
      return {
        idx,
        cls,
        support: m.support,
        colTotal: data.matrix_col_totals[idx],
        freq: m.support + data.matrix_col_totals[idx],
      };
    })
    .filter((row) => (row.support > 0 || row.colTotal > 0) && isShownClass(data, row.cls))
    .sort((a, b) => {
      if (b.support !== a.support) return b.support - a.support;
      return a.cls.localeCompare(b.cls);
    });

  const keep = topN === null ? order : order.slice(0, topN);
  const fold = topN === null ? [] : order.slice(topN);

  const rows: ClassRow[] = keep.map(({ cls, idx }) => {
    const m = metricsForClass(data, idx);
    return {
      className: cls,
      displayName: normalizeLabel(cls),
      support: m.support,
      precision: m.precision,
      recall: m.recall,
      f1: m.f1,
      isDetectorCategory: DETECTOR_CATEGORIES.has(cls),
      isOther: false,
    };
  });

  if (fold.length > 0) {
    const foldedIndices = new Set(fold.map((r) => r.idx));
    let tpOther = 0;
    let fnOther = 0;
    let fpOther = 0;
    let supportOther = 0;
    for (const { idx: r } of fold) {
      supportOther += data.matrix_row_totals[r];
      for (let c = 0; c < data.matrix_classes.length; c++) {
        const val = data.matrix[r][c];
        if (foldedIndices.has(c)) {
          tpOther += val;
        } else {
          fnOther += val;
        }
      }
    }
    for (let r = 0; r < data.matrix_classes.length; r++) {
      if (foldedIndices.has(r)) continue;
      for (const { idx: c } of fold) {
        fpOther += data.matrix[r][c];
      }
    }
    const precisionOther =
      tpOther + fpOther > 0 ? tpOther / (tpOther + fpOther) : null;
    const recallOther =
      tpOther + fnOther > 0 ? tpOther / (tpOther + fnOther) : null;
    rows.push({
      className: OTHER_LABEL,
      displayName: t('performance.other', 'Other'),
      support: supportOther,
      precision: precisionOther,
      recall: recallOther,
      f1: f1FromPrecisionRecall(precisionOther, recallOther),
      isDetectorCategory: false,
      isOther: true,
    });
  }

  return rows;
}

function fmtMetric(v: number | null): string {
  return v === null ? '–' : formatPercent(v);
}

const MetricsTable: React.FC<{
  data: PerformanceData;
  rows: ClassRow[];
  projectId: number;
  scope: ImagesScope;
}> = ({ data, rows, projectId, scope }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();

  // The same averages as the summary cards: every shown classifier class,
  // also the ones folded into "Other".
  const m = useMemo(() => computeDetailedMetrics(data), [data]);

  const handleRowClick = (row: ClassRow) => {
    if (row.isOther || row.isDetectorCategory) return;
    navigate(performanceImagesUrl(projectId, scope, { species: row.className }));
  };

  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('performance.table.none', 'Not enough data yet.')}</p>;
  }

  return (
    <div className="block max-w-full max-h-[60vh] overflow-auto border border-input rounded-md">
      <table className="text-sm w-full">
        <thead className="sticky top-0 bg-background border-b">
          <tr>
            <th className="text-left py-2 pl-4 pr-6 font-medium">{t('performance.table.class', 'Class')}</th>
            <th className="text-right py-2 px-6 font-medium">{t('performance.table.support', 'Support')}</th>
            <th className="text-right py-2 px-6 font-medium">{t('performance.table.precision', 'Precision')}</th>
            <th className="text-right py-2 px-6 font-medium">{t('performance.table.recall', 'Recall')}</th>
            {/* eslint-disable-next-line i18next/no-literal-string -- the name of a statistic */}
            <th className="text-right py-2 pl-6 pr-4 font-medium">F1</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const muted = row.isDetectorCategory || row.isOther;
            const clickable = !muted;
            const rowTitle = row.isDetectorCategory
              ? t('performance.table.detectorHint', 'Detector category, not a classifier class. Excluded from macro / weighted averages.')
              : row.isOther
                ? t('performance.table.otherHint', 'Bucket of classes outside the Show-top limit. The averages count each of these classes on its own.')
                : undefined;
            return (
              <tr
                key={row.className}
                onClick={clickable ? () => handleRowClick(row) : undefined}
                title={rowTitle ?? t('performance.table.open', 'Click to open verified images of {{name}}', { name: row.displayName })}
                className={`border-b border-border/50 ${
                  clickable ? 'cursor-pointer hover:bg-muted/30' : ''
                } ${muted ? 'italic text-muted-foreground' : ''}`}
                style={row.isOther ? { borderStyle: 'dashed' } : undefined}
              >
                <td
                  className="py-1.5 pl-4 pr-6 overflow-hidden text-ellipsis whitespace-nowrap"
                  style={{ maxWidth: '14rem' }}
                >
                  {row.displayName}
                </td>
                <td className="py-1.5 px-6 text-right tabular-nums">
                  {formatNumber(row.support)}
                </td>
                <td className="py-1.5 px-6 text-right tabular-nums">{fmtMetric(row.precision)}</td>
                <td className="py-1.5 px-6 text-right tabular-nums">{fmtMetric(row.recall)}</td>
                <td
                  className="py-1.5 pl-6 pr-4 text-right tabular-nums"
                  style={f1DivergingColor(row.f1)}
                >
                  {fmtMetric(row.f1)}
                </td>
              </tr>
            );
          })}
        </tbody>
        <tfoot className="border-t-2">
          <SummaryRow label={t('performance.table.macro', 'Macro avg')} p={m.macroP} r={m.macroR} f1={m.macroF1} />
          <SummaryRow label={t('performance.table.weighted', 'Weighted avg')} p={m.weightedP} r={m.weightedR} f1={m.weightedF1} />
        </tfoot>
      </table>
    </div>
  );
};

const SummaryRow: React.FC<{
  label: string;
  p: number | null;
  r: number | null;
  f1: number | null;
}> = ({ label, p, r, f1 }) => (
  <tr>
    <td className="py-1.5 pl-4 pr-6 font-medium whitespace-nowrap">{label}</td>
    <td />
    <td className="py-1.5 px-6 text-right tabular-nums font-medium">{fmtMetric(p)}</td>
    <td className="py-1.5 px-6 text-right tabular-nums font-medium">{fmtMetric(r)}</td>
    <td
      className="py-1.5 pl-6 pr-4 text-right tabular-nums font-medium"
      style={f1DivergingColor(f1)}
    >
      {fmtMetric(f1)}
    </td>
  </tr>
);

type SiteColumn = 'site' | 'verified' | 'subjects' | 'accuracy' | 'empty';

/** The page filters a click carries into the Images page. */
type ImagesScope = Parameters<typeof performanceImagesUrl>[1];

const SiteTable: React.FC<{
  rows: PerformanceSiteRow[];
  projectId: number;
  scope: ImagesScope;
}> = ({ rows, projectId, scope }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  // Biggest support first by default, so a 2-image site never tops the
  // accuracy ranking by accident.
  const [sort, setSort] = useState<SortState<SiteColumn>>({
    column: 'verified',
    direction: 'desc',
  });

  // A new column starts A to Z for the name, highest first for numbers;
  // a second click flips it.
  const onSort = (column: SiteColumn) =>
    setSort((prev) => ({
      column,
      direction:
        prev.column === column
          ? prev.direction === 'asc' ? 'desc' : 'asc'
          : column === 'site' ? 'asc' : 'desc',
    }));

  const sorted = useMemo(() => {
    const value = (r: PerformanceSiteRow): string | number => {
      switch (sort.column) {
        case 'site':
          return r.site_name.toLowerCase();
        case 'subjects':
          return r.subjects;
        case 'accuracy':
          return r.accuracy;
        case 'empty':
          return r.empty_rate;
        default:
          return r.verified_images;
      }
    };
    const dir = sort.direction === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const va = value(a);
      const vb = value(b);
      if (va < vb) return -dir;
      if (va > vb) return dir;
      return 0;
    });
  }, [rows, sort]);

  const handleRowClick = (row: PerformanceSiteRow) => {
    if (row.site_id === null) return;
    navigate(performanceImagesUrl(projectId, scope, { site_id: String(row.site_id) }));
  };

  return (
    <div className="block max-w-full max-h-[60vh] overflow-auto border border-input rounded-md">
      <table className="text-sm w-full">
        <thead className="sticky top-0 bg-background border-b">
          <tr>
            <th className="text-left py-2 pl-4 pr-6 font-medium">
              <SortableHeader label={t('performance.table.site', 'Site')} column="site" sort={sort} onSort={onSort} />
            </th>
            <th className="text-right py-2 px-6 font-medium">
              <SortableHeader label={t('performance.verifiedImages', 'Verified images')} column="verified" align="right" sort={sort} onSort={onSort} />
            </th>
            <th className="text-right py-2 px-6 font-medium">
              <SortableHeader label={t('performance.table.subjects', 'Subjects')} column="subjects" align="right" sort={sort} onSort={onSort} />
            </th>
            <th className="text-right py-2 px-6 font-medium">
              <SortableHeader label={t('performance.subjectsMatched', 'Subjects matched')} column="accuracy" align="right" sort={sort} onSort={onSort} />
            </th>
            <th className="text-right py-2 pl-6 pr-4 font-medium">
              <SortableHeader label={t('performance.table.emptyRate', 'Empty rate')} column="empty" align="right" sort={sort} onSort={onSort} />
            </th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const clickable = row.site_id !== null;
            return (
              <tr
                key={`${row.site_id}-${row.site_name}`}
                onClick={clickable ? () => handleRowClick(row) : undefined}
                title={
                  clickable
                    ? t('performance.table.open', 'Click to open verified images of {{name}}', { name: row.site_name })
                    : t('performance.table.noSite', 'Images whose place could not be resolved')
                }
                className={`border-b border-border/50 ${
                  clickable
                    ? 'cursor-pointer hover:bg-muted/30'
                    : 'italic text-muted-foreground'
                }`}
              >
                <td
                  className="py-1.5 pl-4 pr-6 overflow-hidden text-ellipsis whitespace-nowrap"
                  style={{ maxWidth: '14rem' }}
                >
                  {row.site_name}
                </td>
                <td className="py-1.5 px-6 text-right tabular-nums">
                  {formatNumber(row.verified_images)}
                </td>
                <td className="py-1.5 px-6 text-right tabular-nums">
                  {formatNumber(row.subjects)}
                </td>
                <td
                  className="py-1.5 px-6 text-right tabular-nums"
                  style={f1DivergingColor(row.accuracy)}
                >
                  {fmtMetric(row.accuracy)}
                </td>
                <td className="py-1.5 pl-6 pr-4 text-right tabular-nums">
                  {fmtMetric(row.empty_rate)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

export const PerClassPerformancePage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = parseInt(projectId || '0', 10);

  const [searchParams, setSearchParams] = usePersistedFilterParams('per-class-performance', FILTER_SCHEMA);
  const parsed = filtersFromSearchParams(searchParams, FILTER_SCHEMA);
  const siteIdValues = asStringArray(parsed.site_ids);
  const tagValues = asStringArray(parsed.tags);
  const labelValues = asStringArray(parsed.species);
  const startDate = asString(parsed.date_from);
  const endDate = asString(parsed.date_to);
  const topNRaw = asString(parsed.top_n);
  const topN: number | null = (() => {
    if (topNRaw === 'all') return null;
    if (topNRaw === '10' || topNRaw === '20' || topNRaw === '50') return Number(topNRaw);
    return 20;
  })();
  const topNValue: string =
    topNRaw === '10' || topNRaw === '20' || topNRaw === '50' || topNRaw === 'all'
      ? topNRaw
      : '20';

  const filterValues: Record<string, FilterValue> = {
    site_ids: siteIdValues.length > 0 ? siteIdValues : undefined,
    tags: tagValues.length > 0 ? tagValues : undefined,
    species: labelValues.length > 0 ? labelValues : undefined,
    date_from: startDate || undefined,
    date_to: endDate || undefined,
  };

  const writeAll = (next: Record<string, FilterValue | undefined>) => {
    const merged: Record<string, FilterValue | undefined> = {
      ...filterValues,
      top_n: topNValue === '20' ? undefined : topNValue,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), { replace: true });
  };
  const onFilterChange = (patch: Record<string, FilterValue>) => writeAll(patch);
  const onClearAll = () =>
    writeAll({
      site_ids: undefined,
      tags: undefined,
      species: undefined,
      date_from: undefined,
      date_to: undefined,
    });
  const onDisplayChange = (key: string, value: string) => writeAll({ [key]: value });

  const { data: sites } = useQuery({
    queryKey: ['sites', projectIdNum],
    queryFn: () => sitesApi.list(projectIdNum),
    enabled: !!projectIdNum,
  });
  const { data: tagOptions } = useQuery({
    queryKey: ['site-tags', projectIdNum],
    queryFn: () => sitesApi.getTags(projectIdNum),
    enabled: !!projectIdNum,
  });
  const { data: overview } = useQuery({
    queryKey: ['statistics', 'overview', projectIdNum],
    queryFn: () => statisticsApi.getOverview(projectIdNum),
    enabled: !!projectIdNum,
  });

  const siteIdsParam = useMemo(() => {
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

  const { data, isLoading, error } = useQuery({
    queryKey: ['performance', projectIdNum, siteIdsParam, startDate, endDate],
    throwOnError: false, // shows its own error
    queryFn: () =>
      performanceApi.get(projectIdNum, {
        site_ids: siteIdsParam,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      }),
    enabled: !!projectIdNum,
  });

  const filterFields = useMemo<FilterFieldDef[]>(
    () => [
      {
        kind: 'multi-select',
        key: 'species',
        label: t('images.filter.labels', 'Labels'),
        options: labelFilterOptions(data, labelValues),
        placeholder: t('images.filter.allLabels', 'All labels'),
        summary: (n) => t('images.filter.labelsCount', {
          count: n,
          defaultValue_one: '{{count}} label',
          defaultValue_other: '{{count}} labels',
        }),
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
      },
      {
        kind: 'date-range',
        fromKey: 'date_from',
        toKey: 'date_to',
        label: t('images.filter.dateRange', 'Date range'),
        minDate: overview?.first_image_date,
        maxDate: overview?.last_image_date,
      },
    ],
    [sites, tagOptions, overview, data, labelValues],
  );

  const displayControls = useMemo<DisplayControlDef[]>(
    () => [{ key: 'top_n', label: t('insights.filter.showTop', 'Show top'), options: TOP_N_VALUES }],
    [],
  );
  const displayValues: Record<string, string> = { top_n: topNValue };

  const imagesScope: ImagesScope = {
    siteIds: siteIdsParam,
    dateFrom: startDate || undefined,
    dateTo: endDate || undefined,
  };

  // The Labels narrowing happens client-side on the loaded data, so
  // toggling a class is instant and needs no refetch. The by-site table is
  // server-computed and stays project-wide.
  const effectiveData = useMemo(
    () => (data ? filterPerformanceClasses(data, labelValues) : undefined),
    [data, labelValues],
  );

  const rows = useMemo<ClassRow[] | null>(() => {
    if (!effectiveData) return null;
    return buildRows(effectiveData, topN);
  }, [effectiveData, topN]);

  const totalClasses = effectiveData?.matrix_classes.filter((_, i) => {
    if (!effectiveData) return false;
    return (effectiveData.matrix_row_totals[i] > 0 || effectiveData.matrix_col_totals[i] > 0)
      && isShownClass(effectiveData, effectiveData.matrix_classes[i]);
  }).length ?? 0;
  const foldedCount = topN === null ? 0 : Math.max(0, totalClasses - topN);
  const shownClasses = (rows ?? []).filter((r) => !r.isOther).length;

  return (
    <InsightsPageLayout
      title={t('performance.page.title', 'Performance')}
      subtitle={t('performance.page.subtitle', 'Per-class precision, recall, and F1 across the subjects in verified images')}
    >
      <FilterBar
        fields={filterFields}
        values={filterValues}
        onChange={onFilterChange}
        onClearAll={onClearAll}
        displayControls={displayControls}
        displayValues={displayValues}
        onDisplayChange={onDisplayChange}
      />

      {isLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      ) : error || !data ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12">
            <Target className="h-12 w-12 text-muted-foreground mb-4" />
            <p className="text-muted-foreground text-sm">{t('performance.page.failed', 'Unable to load performance data')}</p>
          </CardContent>
        </Card>
      ) : !effectiveData || effectiveData.total_verified_images === 0 || rows === null || rows.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12">
            <Target className="h-12 w-12 text-muted-foreground mb-4" />
            <p className="text-muted-foreground text-sm">{t('performance.page.none', 'No verified images match the filters')}</p>
            <p className="text-muted-foreground text-xs mt-1">
              {t('performance.page.noneHint', 'Verify some images on the Images page or widen the filters above.')}
            </p>
          </CardContent>
        </Card>
      ) : (
        <>
          <PerformanceSummaryCards data={effectiveData} />
          <div className="rounded-lg border bg-card p-4 space-y-3">
            <MetricsTable data={effectiveData} rows={rows} projectId={projectIdNum} scope={imagesScope} />
            <CardCaption
              parts={[
                effectiveData.total_verified_images === 1
                  ? t('performance.caption.basedOnOneImage', {
                      count: effectiveData.matrix_subjects,
                      subjects: formatNumber(effectiveData.matrix_subjects),
                      defaultValue_one: 'Based on {{subjects}} subject in 1 verified image',
                      defaultValue_other: 'Based on {{subjects}} subjects in 1 verified image',
                    })
                  : t('performance.caption.basedOn', {
                      count: effectiveData.matrix_subjects,
                      subjects: formatNumber(effectiveData.matrix_subjects),
                      images: formatNumber(effectiveData.total_verified_images),
                      defaultValue_one: 'Based on {{subjects}} subject in {{images}} verified images',
                      defaultValue_other: 'Based on {{subjects}} subjects in {{images}} verified images',
                    }),
                t('performance.caption.shown', {
                  count: shownClasses,
                  defaultValue_one: '{{count}} class shown',
                  defaultValue_other: '{{count}} classes shown',
                }),
                foldedCount > 0 && t('performance.caption.folded', {
                  count: foldedCount,
                  defaultValue_one: '{{count}} folded into "other"',
                  defaultValue_other: '{{count}} folded into "other"',
                }),
                t('performance.caption.open', 'Click a class to open the underlying images'),
              ]}
            />
          </div>

        </>
      )}

      {/* The Labels filter never applies here, so the card stays even when
          it narrows the rest of the page to nothing. */}
      {data && data.by_site.length > 0 && (
        <div className="rounded-lg border bg-card p-4 space-y-3">
          <div>
            <h3 className="text-sm font-medium">{t('performance.sites.title', 'Performance by site')}</h3>
            <p className="text-xs text-muted-foreground mt-0.5">
              {t('performance.sites.help', 'Subjects matched is the share of subjects where the AI agreed with the validator. Empty rate is the share of verified images where the validator recorded nothing.')}
            </p>
          </div>
          <SiteTable rows={data.by_site} projectId={projectIdNum} scope={imagesScope} />
          <CardCaption
            parts={[
              t('performance.sites.few', 'Judge sites with few verified images carefully, a handful of images makes any rate jump around'),
              t('performance.sites.open', 'Click a site to open its verified images'),
            ]}
          />
        </div>
      )}

      <PlotExplainer
        plotKey="per-class-performance"
        what={
          <p>
            {t('performance.what.classes', 'One row per class. Support counts the verified subjects a person recorded as this class. Precision is the share of subjects predicted as this class that really were this class. Recall is the share of subjects of this class that the AI caught. F1 combines precision and recall into a single balanced score. Counting subjects rather than whole images means an image with a person next to a car is right on both, not wrong on one.')}
          </p>
        }
        how={
          <p>
            <Trans
              i18nKey="performance.how.scores"
              defaults="The F1 cell uses a diverging palette from red (low) through mid teal to dark teal (high) so strong and weak classes are easy to spot. Click any row to open the underlying verified images. Detector categories (<em>empty</em>, <em>person</em>, <em>vehicle</em>) render in italics and are excluded from the macro / weighted averages because they are not classifier predictions. The <em>other</em> bucket is not averaged either, but each class inside it is. The Labels filter picks the classes to show. A selected class keeps all its misses and false alarms, so its scores do not change. Deselect the labels on both sides of a known mismatch, like hand-typed species the AI cannot know, to keep those subjects out of the scores. The by-site table always covers all labels."
              components={{ em: <em /> }}
            />
          </p>
        }
      />
    </InsightsPageLayout>
  );
};
