/**
 * Camera Health History Chart
 *
 * Shows historical health metrics (battery, signal, SD, images) as line charts.
 * Includes metric selector and time range selector (7/30/90 days or custom).
 */
import React, { useState, useMemo } from 'react';
import { t } from 'i18next';
import { useQuery } from '@tanstack/react-query';
import { format, subDays } from 'date-fns';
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
  ChartOptions,
} from 'chart.js';
import type { ChartData } from 'chart.js';
import annotationPlugin from 'chartjs-plugin-annotation';
import { Select, SelectItem } from './ui/Select';
import { DateRangePicker } from './ui/DateRangePicker';
import { camerasApi } from '../api/cameras';
import type { HealthReportPoint } from '../api/types';
import { getSignalLabel } from '../utils/camera-colors';
import { formatDate, formatDateShort, localToday } from '../utils/datetime';
import { ALERT_COLOR, AXIS_COLOR, ORANGE, PRIMARY, PRIMARY_LIGHT, withAlpha } from '../lib/colors';

// Register Chart.js components
ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend, Filler, annotationPlugin);

// Walk every date between `from` and `to` inclusive in UTC and emit the
// "YYYY-MM-DD" key. Used to dense-fill the chart so days without a daily
// report still render an x-axis tick (with no point or line, since the
// tooltip and dataset null entries make the gap visible).
function denseDateRange(from: string, to: string): string[] {
  const out: string[] = [];
  const cursor = new Date(from);
  const end = new Date(to);
  while (cursor.getTime() <= end.getTime()) {
    out.push(cursor.toISOString().slice(0, 10));
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return out;
}

// The name of a band is getSignalLabel of its lowest value.
const SIGNAL_QUALITY_BANDS = [
  { yMin: 20, yMax: 31, color: withAlpha(PRIMARY, 0.1) },
  { yMin: 15, yMax: 20, color: withAlpha(PRIMARY_LIGHT, 0.1) },
  { yMin: 10, yMax: 15, color: withAlpha(ORANGE, 0.1) },
  { yMin: 2, yMax: 10, color: withAlpha(ALERT_COLOR, 0.1) },
  { yMin: 0, yMax: 2, color: withAlpha(ALERT_COLOR, 0.2) },
] as const;

interface CameraHealthHistoryChartProps {
  cameraId: number;
}

type TimeRange = '7' | '30' | '90' | 'custom';
type Metric = 'battery' | 'signal' | 'sd' | 'total' | 'sent';

const METRIC_CONFIG: Record<Metric, {
  label: string;
  field: keyof HealthReportPoint;
  color: string;
  unit: string;
  min?: number;
  max?: number;
}> = {
  battery: {
    label: t('cameras.column.battery', 'Battery'),
    field: 'battery_percent',
    color: PRIMARY,
    unit: '%',
    min: 0,
    max: 100,
  },
  signal: {
    label: t('cameras.filter.signalQuality', 'Signal quality'),
    field: 'signal_quality',
    color: ORANGE,
    unit: ' CSQ',
    min: 0,
    max: 31,
  },
  sd: {
    label: t('cameras.column.sdUsed', 'SD used'),
    field: 'sd_utilization_percent',
    color: PRIMARY_LIGHT,
    unit: '%',
    min: 0,
    max: 100,
  },
  total: {
    label: t('camera.panel.totalImages', 'Total images'),
    field: 'total_images',
    color: AXIS_COLOR,
    unit: '',
    min: 0,
  },
  sent: {
    label: t('camera.history.imagesSent', 'Images sent'),
    field: 'sent_images',
    color: ALERT_COLOR,
    unit: '',
    min: 0,
  },
};

export const CameraHealthHistoryChart: React.FC<CameraHealthHistoryChartProps> = ({ cameraId }) => {
  const [timeRange, setTimeRange] = useState<TimeRange>('30');
  const [selectedMetric, setSelectedMetric] = useState<Metric>('battery');
  const [customStartDate, setCustomStartDate] = useState<string>('');
  const [customEndDate, setCustomEndDate] = useState<string>('');

  // Build query filters. A custom range without an end date runs to today,
  // which is what the API does when end_date is left out (a running date
  // preset like "This month" sets only the start).
  const filters = useMemo(() => {
    if (timeRange === 'custom' && customStartDate) {
      return { start_date: customStartDate, end_date: customEndDate || undefined };
    }
    return { days: parseInt(timeRange) };
  }, [timeRange, customStartDate, customEndDate]);

  // Fetch health history
  const { data, isLoading, error } = useQuery({
    queryKey: ['camera-health-history', cameraId, filters],
    throwOnError: false, // shows its own error
    queryFn: () => camerasApi.getHealthHistory(cameraId, filters),
    enabled: timeRange !== 'custom' || !!customStartDate,
  });

  const config = METRIC_CONFIG[selectedMetric];

  // Build a dense date list across the active range and merge observed
  // reports onto it. Days with no report carry a null value, which makes
  // chart.js break the line and skip the marker at that x position. The
  // axis tick still renders, so missing days remain visible.
  const dense = useMemo(() => {
    let fromDate: string;
    let toDate: string;
    if (timeRange === 'custom') {
      if (!customStartDate) return [];
      fromDate = customStartDate;
      toDate = customEndDate || localToday();
    } else {
      const days = parseInt(timeRange, 10);
      toDate = localToday();
      fromDate = format(subDays(new Date(), days), 'yyyy-MM-dd');
    }

    const observed = new Map<string, HealthReportPoint>();
    data?.reports?.forEach((r) => observed.set(r.date, r));

    return denseDateRange(fromDate, toDate).map((date) => ({
      date,
      report: observed.get(date) ?? null,
    }));
  }, [data, timeRange, customStartDate, customEndDate]);

  // Prepare chart data
  const chartData: ChartData<'line'> = useMemo(() => {
    if (dense.length === 0) {
      return { labels: [], datasets: [] };
    }

    return {
      labels: dense.map((d) => formatDateShort(d.date)),
      datasets: [
        {
          label: config.label,
          data: dense.map((d) =>
            d.report ? (d.report[config.field] as number | null) : null,
          ),
          borderColor: config.color,
          backgroundColor: `${config.color}33`,
          tension: 0.3,
          fill: true,
          pointRadius: dense.length < 30 ? 3 : 0,
          pointHoverRadius: 5,
          spanGaps: false,
        },
      ],
    };
  }, [dense, config]);

  const signalAnnotations = selectedMetric === 'signal'
    ? Object.fromEntries(
        SIGNAL_QUALITY_BANDS.map((band) => [
          `signal-${band.yMin}`,
          {
            type: 'box' as const,
            yMin: band.yMin,
            yMax: band.yMax,
            backgroundColor: band.color,
            borderWidth: 0,
            label: {
              display: true,
              content: getSignalLabel(band.yMin),
              position: { x: 'end' as const, y: 'center' as const },
              color: AXIS_COLOR,
              font: { size: 10 },
              padding: 2,
            },
          },
        ])
      )
    : {};

  const chartOptions: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    // Index-mode hover so the tooltip fires on the nearest x value rather
    // than only when the cursor is on top of an actual point. Without this,
    // null-valued days have no marker and hovering them does nothing.
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: (context) => {
            const value = context.raw as number | null;
            if (value === null) return t('camera.history.noData', 'No data');
            return t('camera.history.tooltip', '{{metric}}: {{value}}{{unit}}', {
              metric: config.label,
              value,
              unit: config.unit,
            });
          },
        },
      },
      annotation: {
        annotations: signalAnnotations,
      },
    },
    scales: {
      y: {
        beginAtZero: config.min === 0,
        min: config.min,
        max: config.max,
        ticks: { precision: 0 },
        grid: { display: false },
      },
      x: {
        grid: { display: false },
      },
    },
  };

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3">
        <Select
          value={selectedMetric}
          onValueChange={(v) => setSelectedMetric(v as Metric)}
          className="h-9 text-sm"
        >
          <SelectItem value="battery">{t('cameras.column.battery', 'Battery')}</SelectItem>
          <SelectItem value="signal">{t('cameras.column.signal', 'Signal')}</SelectItem>
          <SelectItem value="sd">{t('cameras.column.sdUsed', 'SD used')}</SelectItem>
          <SelectItem value="total">{t('camera.panel.totalImages', 'Total images')}</SelectItem>
          <SelectItem value="sent">{t('camera.history.imagesSent', 'Images sent')}</SelectItem>
        </Select>

        <Select
          value={timeRange}
          onValueChange={(v) => setTimeRange(v as TimeRange)}
          className="h-9 text-sm"
        >
          {[7, 30, 90].map((days) => (
            <SelectItem key={days} value={String(days)}>
              {t('camera.history.days', {
                count: days,
                defaultValue_one: '{{count}} day',
                defaultValue_other: '{{count}} days',
              })}
            </SelectItem>
          ))}
          <SelectItem value="custom">{t('camera.history.custom', 'Custom')}</SelectItem>
        </Select>

        {timeRange === 'custom' && (
          <div className="w-64">
            <DateRangePicker
              from={customStartDate || null}
              to={customEndDate || null}
              onChange={({ from, to }) => {
                setCustomStartDate(from ?? '');
                setCustomEndDate(to ?? '');
              }}
            />
          </div>
        )}
      </div>

      {/* Chart */}
      <div className="h-64">
        {isLoading ? (
          <div className="flex items-center justify-center h-full">
            <p className="text-muted-foreground">{t('common.loadingDots', 'Loading...')}</p>
          </div>
        ) : error ? (
          <div className="flex items-center justify-center h-full">
            <p className="text-destructive">{t('camera.history.failed', 'Failed to load health history')}</p>
          </div>
        ) : data?.reports && data.reports.length > 0 ? (
          <Line data={chartData} options={chartOptions} />
        ) : (
          <div className="flex items-center justify-center h-full">
            <p className="text-muted-foreground">{t('camera.history.empty', 'No health data available for this period')}</p>
          </div>
        )}
      </div>

      {/* Summary stats */}
      {data?.reports && data.reports.length > 0 && dense.length > 0 && (
        <p className="text-sm text-muted-foreground">
          {t('camera.history.summary', '{{reports}} across {{days}}, from {{from}} to {{to}}', {
            reports: t('camera.history.summaryReports', {
              count: data.reports.length,
              defaultValue_one: '{{count}} report',
              defaultValue_other: '{{count}} reports',
            }),
            days: t('camera.history.summaryDays', {
              count: dense.length,
              defaultValue_one: '{{count}} day',
              defaultValue_other: '{{count}} days',
            }),
            from: formatDate(dense[0].date),
            to: formatDate(dense[dense.length - 1].date),
          })}
        </p>
      )}
    </div>
  );
};
