/**
 * Insights -> Confusion matrix page.
 *
 * Pairs the subjects a validator recorded on a verified image with the
 * subjects the AI predicted on the same image, one cell per subject. So an
 * image holding a person next to a car adds two agreements, where an
 * image-level top-1 comparison would have turned one of them into a false
 * error. Diagonal = agreements, off-diagonal = real mistakes. Click any
 * non-zero cell to open the images behind it in the Images tab.
 */
import React, { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { t } from 'i18next';
import { Trans, useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router-dom';
import { usePersistedFilterParams } from '../../lib/use-persisted-filter-params';
import { Loader2, Target } from 'lucide-react';

import { performanceApi, type PerformanceData } from '../../api/performance';
import { sitesApi } from '../../api/sites';
import { statisticsApi } from '../../api/statistics';
import { Card, CardContent } from '../../components/ui/Card';
import {
  FilterBar,
  type DisplayControlDef,
  type FilterFieldDef,
  type FilterValue,
} from '../../components/ui/FilterBar';
import { PageHeader } from '../../components/layout/PageHeader';
import { PerformanceSummaryCards } from '../../components/performance/PerformanceSummaryCards';
import { CardCaption } from '../../components/ui/CardCaption';
import { PlotExplainer } from '../../components/plots/PlotExplainer';
import { normalizeLabel } from '../../utils/labels';
import {
  filterPerformanceClasses,
  gradientStyle,
  labelFilterOptions,
  performanceImagesUrl,
} from '../../utils/performance-metrics';
import {
  filtersFromSearchParams,
  filtersToSearchParams,
  type FilterSchema,
} from '../../lib/filter-url';
import { formatNumber } from '../../utils/numbers';
import { formatLocale } from '../../utils/locale';

const OTHER_LABEL = 'other';

/** The name a class is shown with. The folded rest is not a label. */
const shownName = (cls: string): string =>
  cls === OTHER_LABEL ? t('performance.other', 'Other') : normalizeLabel(cls);

type MatrixMode = 'counts' | 'recall' | 'precision';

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

const MODE_VALUES: { value: MatrixMode; label: string }[] = [
  { value: 'counts', label: t('confusionMatrix.mode.counts', 'Counts') },
  { value: 'recall', label: t('confusionMatrix.mode.recall', 'Recall (row %)') },
  { value: 'precision', label: t('confusionMatrix.mode.precision', 'Precision (column %)') },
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
  mode: 'string',
};

const PCT = new Intl.NumberFormat(formatLocale(), {
  style: 'percent',
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

function formatPct(value: number): string {
  const s = PCT.format(value);
  // A full 100 without decimals. The separator depends on the language.
  return s === PCT.format(1) ? s.replace(/[.,]0/, '') : s;
}

const asString = (v: string | string[] | undefined): string =>
  typeof v === 'string' ? v : '';
const asStringArray = (v: string | string[] | undefined): string[] =>
  Array.isArray(v) ? v : [];

interface FoldedMatrix {
  classes: string[];
  matrix: number[][];
  rowTotals: number[];
  colTotals: number[];
}

/**
 * Order classes by total appearances (row + col), keep the top N, and fold
 * the rest into a single "other" row + column so the totals stay
 * consistent. When `topN` is null, returns the full matrix in the original
 * order.
 */
function buildFoldedMatrix(data: PerformanceData, topN: number | null): FoldedMatrix {
  const { matrix_classes, matrix, matrix_row_totals, matrix_col_totals } = data;
  const order = matrix_classes
    .map((cls, idx) => ({
      cls,
      idx,
      freq: matrix_row_totals[idx] + matrix_col_totals[idx],
    }))
    .sort((a, b) => {
      if (b.freq !== a.freq) return b.freq - a.freq;
      return a.cls.localeCompare(b.cls);
    });

  if (topN === null || topN >= order.length) {
    return {
      classes: order.map((o) => o.cls),
      matrix: order.map(({ idx: r }) => order.map(({ idx: c }) => matrix[r][c])),
      rowTotals: order.map(({ idx: r }) => matrix_row_totals[r]),
      colTotals: order.map(({ idx: c }) => matrix_col_totals[c]),
    };
  }

  const topIndices = order.slice(0, topN).map((o) => o.idx);
  const otherIndices = order.slice(topN).map((o) => o.idx);
  const topClasses = order.slice(0, topN).map((o) => o.cls);

  // top × top quadrant
  const folded: number[][] = topIndices.map((r) =>
    topIndices.map((c) => matrix[r][c]),
  );
  // last column: each top row's spillover into "other"
  for (let i = 0; i < topIndices.length; i++) {
    const r = topIndices[i];
    let spill = 0;
    for (const c of otherIndices) spill += matrix[r][c];
    folded[i].push(spill);
  }
  // last row: each top col's incoming from "other"
  const otherRow: number[] = [];
  for (const c of topIndices) {
    let spill = 0;
    for (const r of otherIndices) spill += matrix[r][c];
    otherRow.push(spill);
  }
  // bottom-right cell: other-to-other
  let otherToOther = 0;
  for (const r of otherIndices) {
    for (const c of otherIndices) otherToOther += matrix[r][c];
  }
  otherRow.push(otherToOther);
  folded.push(otherRow);

  const rowTotals = folded.map((row) => row.reduce((s, v) => s + v, 0));
  const colTotals = folded[0].map((_, j) => folded.reduce((s, row) => s + row[j], 0));

  return {
    classes: [...topClasses, OTHER_LABEL],
    matrix: folded,
    rowTotals,
    colTotals,
  };
}

const Matrix: React.FC<{
  folded: FoldedMatrix;
  projectId: number;
  mode: MatrixMode;
  scope: Parameters<typeof performanceImagesUrl>[1];
}> = ({ folded, projectId, mode, scope }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const rowMaxes = folded.matrix.map((row) =>
    row.reduce((m, n) => (n > m ? n : m), 0),
  );

  const handleCellClick = (gtClass: string, predClass: string) => {
    if (gtClass === OTHER_LABEL || predClass === OTHER_LABEL) return;
    // Opens the images behind the cell. The cell counts subjects, so one
    // image can account for more than one of them and the list can be
    // shorter than the number in the cell.
    navigate(performanceImagesUrl(projectId, scope, { human_has: gtClass, ai_has: predClass }));
  };

  if (folded.classes.length === 0) return null;

  const FIRST_COL_WIDTH = 7; // rem
  const CELL_SIZE = '2.25rem';
  const HEADER_HEIGHT = '9rem';
  const LABEL_MAX_LENGTH = '8.25rem';

  return (
    <div className="block max-w-full max-h-[70vh] overflow-auto border border-input rounded-md">
      <table className="text-xs border-collapse" style={{ tableLayout: 'fixed' }}>
        <thead>
          <tr>
            {/* Corner cell, sticky on both axes so the axis labels stay
                visible while scrolling. z-20 beats the row and column
                headers (z-10) but stays below the mobile top bar (z-30),
                per the overlay ladder in FRONTEND_CONVENTIONS.md. */}
            <th
              className="sticky bg-background z-20 border-b border-r"
              style={{
                left: '0rem',
                top: '0rem',
                height: HEADER_HEIGHT,
                width: `${FIRST_COL_WIDTH}rem`,
              }}
            >
              <div className="flex h-full flex-col items-end justify-between p-2 font-medium text-muted-foreground">
                <span>{t('confusionMatrix.predicted', 'Predicted')} &rarr;</span>
                <span className="self-start">{t('confusionMatrix.true', 'True')} &darr;</span>
              </div>
            </th>
            {folded.classes.map((cls) => (
              <th
                key={cls}
                className="sticky bg-background z-10 align-bottom border-b font-medium p-0"
                style={{
                  top: '0rem',
                  height: HEADER_HEIGHT,
                  width: CELL_SIZE,
                  minWidth: CELL_SIZE,
                  maxWidth: CELL_SIZE,
                }}
              >
                <div
                  className="overflow-hidden text-ellipsis whitespace-nowrap mx-auto"
                  style={{
                    writingMode: 'vertical-rl',
                    transform: 'rotate(180deg)',
                    maxHeight: LABEL_MAX_LENGTH,
                    paddingTop: '0.25rem',
                    paddingBottom: '0.25rem',
                    color: cls === OTHER_LABEL ? 'var(--muted-foreground, #6b7280)' : undefined,
                    fontStyle: cls === OTHER_LABEL ? 'italic' : undefined,
                  }}
                  title={shownName(cls)}
                >
                  {shownName(cls)}
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {folded.classes.map((cls, r) => (
            <tr key={cls} style={{ height: CELL_SIZE }}>
              <th
                className="sticky bg-background z-10 px-2 text-left font-medium border-r overflow-hidden text-ellipsis whitespace-nowrap"
                style={{
                  left: '0rem',
                  width: `${FIRST_COL_WIDTH}rem`,
                  maxWidth: `${FIRST_COL_WIDTH}rem`,
                  height: CELL_SIZE,
                  color: cls === OTHER_LABEL ? 'var(--muted-foreground, #6b7280)' : undefined,
                  fontStyle: cls === OTHER_LABEL ? 'italic' : undefined,
                }}
                title={shownName(cls)}
              >
                {shownName(cls)}
              </th>
              {folded.classes.map((predCls, c) => {
                const count = folded.matrix[r][c];
                const rowTotal = folded.rowTotals[r];
                const colTotal = folded.colTotals[c];
                const isZero = count === 0;
                const clickable =
                  !isZero && cls !== OTHER_LABEL && predCls !== OTHER_LABEL;

                // Mode-specific cell value and intensity. counts uses the
                // row-normalised count for intensity; recall uses the row
                // ratio (which is itself the intensity); precision uses the
                // column ratio.
                let ratio = 0;
                if (mode === 'recall' && rowTotal > 0) ratio = count / rowTotal;
                else if (mode === 'precision' && colTotal > 0) ratio = count / colTotal;
                const intensity =
                  mode === 'counts'
                    ? rowMaxes[r] > 0 ? count / rowMaxes[r] : 0
                    : ratio;
                const cellValue =
                  isZero
                    ? ''
                    : mode === 'counts'
                      ? formatNumber(count)
                      : formatPct(ratio);
                const tooltipValue =
                  mode === 'counts'
                    ? t('confusionMatrix.cell.subjects', {
                        count,
                        defaultValue_one: '{{count}} subject',
                        defaultValue_other: '{{count}} subjects',
                      })
                    : mode === 'recall'
                      ? t('confusionMatrix.cell.ofRow', '{{subjects}} ({{pct}} of row)', { subjects: count, pct: formatPct(ratio) })
                      : t('confusionMatrix.cell.ofColumn', '{{subjects}} ({{pct}} of column)', { subjects: count, pct: formatPct(ratio) });
                return (
                  <td
                    key={predCls}
                    className={`text-center tabular-nums border border-border/30 ${
                      clickable ? 'cursor-pointer hover:brightness-110' : ''
                    }`}
                    style={{
                      width: CELL_SIZE,
                      minWidth: CELL_SIZE,
                      maxWidth: CELL_SIZE,
                      height: CELL_SIZE,
                      ...gradientStyle(intensity),
                    }}
                    onClick={clickable ? () => handleCellClick(cls, predCls) : undefined}
                    title={
                      isZero
                        ? undefined
                        : `${shownName(cls)} → ${shownName(predCls)}, ${tooltipValue}${
                            clickable ? `. ${t('confusionMatrix.cell.open', 'Click to open the images in the Images tab.')}` : ''
                          }`
                    }
                  >
                    {cellValue}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

export const ConfusionMatrixPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = parseInt(projectId || '0', 10);

  const [searchParams, setSearchParams] = usePersistedFilterParams('confusion-matrix', FILTER_SCHEMA);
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
  const modeRaw = asString(parsed.mode);
  const mode: MatrixMode =
    modeRaw === 'recall' || modeRaw === 'precision' ? modeRaw : 'counts';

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
      mode: mode === 'counts' ? undefined : mode,
      ...next,
    };
    setSearchParams(filtersToSearchParams(merged, FILTER_SCHEMA), {
      replace: true,
    });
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

  // Union of cameras directly selected and cameras whose tags match.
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
    () => [
      {
        key: 'mode',
        label: t('confusionMatrix.mode.label', 'Cell values'),
        options: MODE_VALUES,
      },
      {
        key: 'top_n',
        label: t('insights.filter.showTop', 'Show top'),
        options: TOP_N_VALUES,
      },
    ],
    [],
  );

  const displayValues: Record<string, string> = { top_n: topNValue, mode };

  // The Labels narrowing happens client-side on the loaded data, so
  // toggling a class is instant and needs no refetch.
  const effectiveData = useMemo(
    () => (data ? filterPerformanceClasses(data, labelValues) : undefined),
    [data, labelValues],
  );

  const folded = useMemo<FoldedMatrix | null>(() => {
    if (!effectiveData) return null;
    return buildFoldedMatrix(effectiveData, topN);
  }, [effectiveData, topN]);

  // Project name (referenced for the empty state header copy and the
  // subtitle to keep matching the rest of the Insights pages).
  const subtitle = t('confusionMatrix.subtitle', 'What people recorded against what the AI predicted, subject by subject');

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('confusionMatrix.title', 'Confusion matrix')}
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
      ) : !effectiveData || effectiveData.total_verified_images === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12">
            <Target className="h-12 w-12 text-muted-foreground mb-4" />
            <p className="text-muted-foreground text-sm">{t('performance.page.none', 'No verified images match the filters')}</p>
            <p className="text-muted-foreground text-xs mt-1">
              {t('performance.page.noneHint', 'Verify some images on the Images page or widen the filters above.')}
            </p>
          </CardContent>
        </Card>
      ) : folded === null ? null : (
        <>
          <PerformanceSummaryCards data={effectiveData} />
          <div className="rounded-lg border bg-card p-4 space-y-3">
            <Matrix
              folded={folded}
              projectId={projectIdNum}
              mode={mode}
              scope={{ siteIds: siteIdsParam, dateFrom: startDate || undefined, dateTo: endDate || undefined }}
            />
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
                  count: folded.classes.length,
                  defaultValue_one: '{{count}} class shown',
                  defaultValue_other: '{{count}} classes shown',
                }),
                topN !== null && data.matrix_classes.length > topN
                  && t('performance.caption.folded', {
                      count: data.matrix_classes.length - topN,
                      defaultValue_one: '{{count}} folded into "other"',
                      defaultValue_other: '{{count}} folded into "other"',
                  }),
                t('confusionMatrix.open', 'Click any non-zero cell to open the images behind it'),
              ]}
            />
          </div>
        </>
      )}

      <PlotExplainer
        plotKey="confusion-matrix"
        what={
          <p>
            <Trans
              i18nKey="confusionMatrix.explainer.what"
              defaults="Every subject in a verified image contributes one cell. The row is what a person recorded, the column is what the AI predicted for that same subject. An image with a person next to a car holds two subjects, so it adds two cells and both can be right. The diagonal is agreements. Off the diagonal the AI named the wrong class. The <em>empty</em> column means the AI found nothing where a person recorded something, and the <em>empty</em> row means the AI found something nobody recorded."
              components={{ em: <em /> }}
            />
          </p>
        }
        how={
          <p>
            <Trans
              i18nKey="confusionMatrix.explainer.how"
              defaults="Cell colour scales per row from pale teal (low) to dark teal (high), so the dominant prediction for each true class stands out. Click any non-zero cell to open the images behind it. One image can hold several subjects, so that list can be shorter than the number in the cell. Cells involving <em>empty</em>, <em>person</em>, or <em>vehicle</em> reflect detection errors rather than classification errors. When the class list is truncated, the smaller classes fold into an <em>other</em> row and column so the totals still add up."
              components={{ em: <em /> }}
            />
          </p>
        }
      />
    </div>
  );
};
