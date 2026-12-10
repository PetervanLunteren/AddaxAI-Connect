/**
 * The Trend chart: one line per series with its 95% confidence band.
 *
 * Render-only: the page owns the filters, the card around the chart and the
 * PlotExplainer.
 * Each series is three datasets, the two edges of its band and its line.
 * The upper edge fills down to the lower one, and a gap (no site ran long
 * enough) is a null, which breaks the line and the band alike.
 */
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
import { normalizeLabel } from '../../utils/labels';
import { SERIES_COLORS } from '../../utils/series-colors';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend, Filler);

const RATE_UNIT = 'per 100 trap-nights';
// Two decimals, like the dashboard trend card and the map: a rare species
// sits well below 1 and would read as 0.0 with one.
const formatRate = (value: number) => value.toFixed(2);
// 0.18 as a hex alpha, the wash every pale fill in the app uses.
const BAND_ALPHA = '2e';
// The line and the two band edges of a series, in the order they are drawn.
const DATASETS_PER_SERIES = 3;
const LINE_AT = 2;

/** The name of a line: its species, or what the summed line adds up. */
export const seriesLabel = (series: RateTrendSeries): string =>
  series.species === null ? 'Mean rate' : normalizeLabel(series.species);

/**
 * Why there is no chart to draw, or null when there is one. Effort is the
 * same for every series, so one series answers for all.
 */
export function trendEmptyText(periods: RateTrendPeriod[], periodSize: TrendPeriodSize): string | null {
  if (periods.length === 0) return 'No site with camera effort in this selection.';
  if (periods.length === 1) {
    return `This date range is a single ${periodSize}, too short to draw a trend.`;
  }
  if (periods.every((p) => p.mean === null)) {
    return `No site was active for 80% of any ${periodSize} in this selection.`;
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
            return `${formatDate(p.start)} to ${formatDate(p.end)}`;
          },
          label: (item) => {
            const p = periodOf(item.datasetIndex, item.dataIndex);
            return `${item.dataset.label} ${formatRate(p.mean ?? 0)} ${RATE_UNIT}`;
          },
          afterLabel: (item) => {
            const p = periodOf(item.datasetIndex, item.dataIndex);
            const sites = `${p.n_sites} ${p.n_sites === 1 ? 'site' : 'sites'}`;
            if (p.ci_low === null || p.ci_high === null) return sites;
            return `95% interval ${formatRate(p.ci_low)} to ${formatRate(p.ci_high)}, ${sites}`;
          },
        },
      },
    },
    scales: {
      y: {
        beginAtZero: true,
        title: { display: true, text: `Detections ${RATE_UNIT}` },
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
