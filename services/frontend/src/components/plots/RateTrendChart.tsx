/**
 * The Trend chart: one line per series with its 95% confidence band.
 *
 * Render-only: the page owns the filters, the card around the chart and the
 * PlotExplainer.
 * Each series is three datasets, the two edges of its band and its line.
 * The upper edge fills down to the lower one, and a gap (no site ran long
 * enough) is a null, which breaks the line and the band alike.
 */
import { t } from 'i18next';
import React from 'react';
import { Line } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import type { ChartData, ChartOptions } from 'chart.js';
import type { RateTrendPeriod, RateTrendSeries, TrendPeriodSize } from '../../api/types';
import { formatDate, formatDateShort, formatMonth } from '../../utils/datetime';
import { formatDecimals } from '../../utils/numbers';
import { normalizeLabel } from '../../utils/labels';
import { SERIES_COLORS } from '../../utils/series-colors';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend, Filler);

// Two decimals, like the dashboard trend card and the map: a rare species
// sits well below 1 and would read as 0.0 with one.
const formatRate = (value: number) => formatDecimals(value, 2);
// 0.18 as a hex alpha, the wash every pale fill in the app uses.
const BAND_ALPHA = '2e';
// The line and the two band edges of a series, in the order they are drawn.
const DATASETS_PER_SERIES = 3;
const LINE_AT = 2;

/** The name of a line: its species, or what the summed line adds up. */
export const seriesLabel = (series: RateTrendSeries): string =>
  series.species === null ? t('trend.meanRate', 'Mean rate') : normalizeLabel(series.species);

/**
 * Why there is no chart to draw, or null when there is one. Effort is the
 * same for every series, so one series answers for all.
 */
export function trendEmptyText(periods: RateTrendPeriod[], periodSize: TrendPeriodSize): string | null {
  if (periods.length === 0) return t('trend.noEffort', 'No site with camera effort in this selection.');
  if (periods.length === 1) {
    return periodSize === 'week'
      ? t('trend.oneWeek', 'This date range is a single week, too short to draw a trend.')
      : t('trend.oneMonth', 'This date range is a single month, too short to draw a trend.');
  }
  if (periods.every((p) => p.mean === null)) {
    return periodSize === 'week'
      ? t('trend.noFullWeek', 'No site was active for 80% of any week in this selection.')
      : t('trend.noFullMonth', 'No site was active for 80% of any month in this selection.');
  }
  return null;
}

interface Props {
  series: RateTrendSeries[];
  periodSize: TrendPeriodSize;
  /** Position of the first series in the selection, so a species keeps its
   *  colour when it is drawn in a chart of its own. */
  colorOffset?: number;
  /** Shown above the chart, for a chart of one species. */
  title?: string;
  className?: string;
}

export const RateTrendChart: React.FC<Props> = ({
  series,
  periodSize,
  colorOffset = 0,
  title,
  className = 'h-[26rem]',
}) => {
  const periods = series[0].periods;

  // A week is named by its first day. Without a year while every week is in
  // one year, with it once the range crosses a year.
  const oneYear = periods[0].start.slice(0, 4) === periods[periods.length - 1].start.slice(0, 4);
  const weekLabel = oneYear ? formatDateShort : formatDate;

  const data: ChartData<'line'> = {
    labels: periods.map((p) => (periodSize === 'month' ? formatMonth(p.start) : weekLabel(p.start))),
    datasets: series.flatMap((s, i) => {
      const color = SERIES_COLORS[(colorOffset + i) % SERIES_COLORS.length];
      const edge = {
        borderWidth: 0,
        pointRadius: 0,
        pointHoverRadius: 0,
        tension: 0.3,
      };
      return [
        { ...edge, label: '', data: s.periods.map((p) => p.ci_low), fill: false },
        {
          ...edge,
          label: '',
          data: s.periods.map((p) => p.ci_high),
          backgroundColor: `${color}${BAND_ALPHA}`,
          fill: '-1',
        },
        {
          label: seriesLabel(s),
          data: s.periods.map((p) => p.mean),
          borderColor: color,
          backgroundColor: color,
          borderWidth: 2,
          tension: 0.3,
          fill: false,
          pointRadius: periods.length > 60 ? 0 : 3,
          pointHoverRadius: 5,
        },
      ];
    }),
  };

  const isLine = (datasetIndex: number) => datasetIndex % DATASETS_PER_SERIES === LINE_AT;
  const periodOf = (datasetIndex: number, index: number) =>
    series[Math.floor(datasetIndex / DATASETS_PER_SERIES)].periods[index];

  const options: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: {
        // A species line says which species it is, also when it is alone.
        // The summed line has no name to give.
        display: series.some((s) => s.species !== null),
        position: 'top',
        align: 'end',
        labels: {
          filter: (item) => isLine(item.datasetIndex ?? 0),
          usePointStyle: true,
          pointStyle: 'circle',
          boxWidth: 6,
          boxHeight: 6,
          padding: 12,
          font: { size: 11 },
        },
      },
      tooltip: {
        filter: (item) => isLine(item.datasetIndex) && item.parsed.y !== null,
        callbacks: {
          title: (items) => {
            if (items.length === 0) return '';
            const p = periods[items[0].dataIndex];
            return t('common.dateRange', '{{from}} to {{to}}', { from: formatDate(p.start), to: formatDate(p.end) });
          },
          label: (item) => {
            const p = periodOf(item.datasetIndex, item.dataIndex);
            return t('trend.rate', '{{name}} {{rate}} per 100 trap nights', {
              name: item.dataset.label,
              rate: formatRate(p.mean ?? 0),
            });
          },
          afterLabel: (item) => {
            const p = periodOf(item.datasetIndex, item.dataIndex);
            const sites = t('trend.sites', { count: p.n_sites, defaultValue_one: '{{count}} site', defaultValue_other: '{{count}} sites' });
            if (p.ci_low === null || p.ci_high === null) return sites;
            const interval = t('trend.interval', '95% interval {{low}} to {{high}}', { low: formatRate(p.ci_low), high: formatRate(p.ci_high) });
            return `${interval}, ${sites}`;
          },
        },
      },
    },
    scales: {
      y: {
        beginAtZero: true,
        title: { display: true, text: t('trend.axis', 'Detections per 100 trap nights') },
      },
      x: { grid: { display: false } },
    },
  };

  return (
    <div>
      {title && <h3 className="mb-3 font-semibold">{title}</h3>}
      <div className={className}>
        <Line data={data} options={options} />
      </div>
    </div>
  );
};
