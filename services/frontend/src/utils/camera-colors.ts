/**
 * Camera health color utilities for consistent styling across the cameras
 * table, the camera status badge, and the sites map (which colours each site
 * by the worst camera there).
 */
import { t } from 'i18next';
import { ALERT_COLOR, PRIMARY, PRIMARY_LIGHT } from '../lib/colors';

// Status colors. Red is the shared alert red (lib/colors.ts),
// bright enough to read on satellite imagery too; the old dark red sank.
export const STATUS_COLORS = {
  active: PRIMARY,
  inactive: ALERT_COLOR,
  never_reported: PRIMARY_LIGHT,
  // Grey on purpose, a retired camera is neither good nor bad news.
  retired: '#9ca3af',
} as const;

// The one place for the status names. No live signal covers a camera that
// has yet to send its first photo and one that never will, such as a camera
// whose SD cards are uploaded.
export const STATUS_LABELS = {
  active: t('cameraStatus.active', 'Active'),
  inactive: t('cameraStatus.inactive', 'Inactive'),
  never_reported: t('cameraStatus.noSignal', 'No live signal'),
  retired: t('cameraStatus.retired', 'Retired'),
} as const;

// Unknown/null value color
export const UNKNOWN_COLOR = '#9ca3af';

export type ColorByMetric = 'status' | 'battery' | 'signal';

/**
 * Get color for camera status
 */
export function getStatusColor(status: string): string {
  return STATUS_COLORS[status as keyof typeof STATUS_COLORS] || UNKNOWN_COLOR;
}

// The server's limits (LOW_BATTERY_PERCENT and SD_NEARLY_FULL_PERCENT in
// shared/camera_status.py). Kept here for the colour scales only: the sites
// map colours a site by its lowest battery, a number, not a camera. Every
// warning and filter reads the camera flags instead.
const LOW_BATTERY_PERCENT = 30;
const SD_NEARLY_FULL_PERCENT = 80;

/**
 * Get color for battery percentage
 * >70% = good, 30-70% = medium, <30% = low
 */
export function getBatteryColor(percentage: number | null): string {
  if (percentage === null) return UNKNOWN_COLOR;
  if (percentage > 70) return PRIMARY;
  if (percentage >= LOW_BATTERY_PERCENT) return PRIMARY_LIGHT;
  return ALERT_COLOR;
}

/** SD card use: under 50% good, up to 80% medium, over 80% bad. */
export function getSdColor(percentage: number | null): string {
  if (percentage === null) return UNKNOWN_COLOR;
  if (percentage < 50) return PRIMARY;
  if (percentage <= SD_NEARLY_FULL_PERCENT) return PRIMARY_LIGHT;
  return ALERT_COLOR;
}

/** How long ago a camera-clock time was: a day good, a week medium,
 *  older bad. */
export function getTimestampColor(timestamp: string | null): string {
  if (!timestamp) return UNKNOWN_COLOR;
  const days = Math.floor((Date.now() - new Date(timestamp).getTime()) / 86400000);
  if (days <= 1) return PRIMARY;
  if (days <= 7) return PRIMARY_LIGHT;
  return ALERT_COLOR;
}

/**
 * Get color for signal quality (CSQ value)
 * >=15 = good, 10-15 = medium, <10 = poor
 */
export function getSignalColor(csq: number | null): string {
  if (csq === null) return UNKNOWN_COLOR;
  if (csq >= 15) return PRIMARY;
  if (csq >= 10) return PRIMARY_LIGHT;
  return ALERT_COLOR;
}

/**
 * Human label for a raw cellular signal quality value (CSQ, 0-31).
 * The number alone means nothing to a user, so map it to words.
 */
export function getSignalLabel(csq: number | null): string {
  if (csq === null) return t('common.notAvailable', 'N/A');
  if (csq >= 20) return t('signal.excellent', 'Excellent');
  if (csq >= 15) return t('signal.good', 'Good');
  if (csq >= 10) return t('signal.fair', 'Fair');
  if (csq >= 2) return t('signal.poor', 'Poor');
  return t('signal.none', 'No signal');
}

/**
 * Legend items for each color-by metric, on the sites map
 */
export interface LegendItem {
  color: string;
  label: string;
}

export function getLegendItems(colorBy: ColorByMetric): LegendItem[] {
  switch (colorBy) {
    case 'status':
      return [
        { color: STATUS_COLORS.active, label: STATUS_LABELS.active },
        { color: STATUS_COLORS.inactive, label: STATUS_LABELS.inactive },
        { color: STATUS_COLORS.never_reported, label: STATUS_LABELS.never_reported },
        // A site, not a camera: grey is a site where no camera stands now.
        { color: UNKNOWN_COLOR, label: t('healthLegend.noCamera', 'No camera') },
      ];
    case 'battery':
      return [
        { color: PRIMARY, label: t('healthLegend.batteryGood', 'Good (>70%)') },
        { color: PRIMARY_LIGHT, label: t('healthLegend.batteryMedium', 'Medium (30-70%)') },
        { color: ALERT_COLOR, label: t('healthLegend.batteryLow', 'Low (<30%)') },
        { color: UNKNOWN_COLOR, label: t('common.unknown', 'Unknown') },
      ];
    case 'signal':
      return [
        { color: PRIMARY, label: t('healthLegend.signalGood', 'Good (\u226515)') },
        { color: PRIMARY_LIGHT, label: t('healthLegend.signalMedium', 'Medium (10-15)') },
        { color: ALERT_COLOR, label: t('healthLegend.signalPoor', 'Poor (<10)') },
        { color: UNKNOWN_COLOR, label: t('common.unknown', 'Unknown') },
      ];
  }
}
