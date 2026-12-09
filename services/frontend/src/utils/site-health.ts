/**
 * Site health aggregation for the Sites map.
 *
 * A site has no health of its own; it inherits the health of the cameras
 * currently deployed there. The map colours each site by its worst camera, so
 * a single dead or low camera shows up at a glance. For the status, a working
 * camera counts as better than one with no live signal (see SITE_STATUS_RANK). Cameras link to a site
 * through their current deployment, exposed on the camera as `current_site`.
 * A retired camera keeps its last site but stands there no more, so it does
 * not count: a site with only retired cameras is a site without a camera.
 *
 * Reuses the camera colour thresholds so a site dot and a camera row speak the
 * same colour language.
 */
import type { Camera } from '../api/types';
import {
  getStatusColor,
  getBatteryColor,
  getSignalColor,
  UNKNOWN_COLOR,
  type ColorByMetric,
} from './camera-colors';

// 'none' shows plain place markers (the original sites map). The other modes
// overlay camera health.
export type SiteColorMode = ColorByMetric | 'none';

type LiveStatus = Exclude<Camera['status'], 'retired'>;

export interface SiteHealth {
  status: LiveStatus | null;
  minBattery: number | null;
  minSignal: number | null;
  cameraCount: number;
}

// The status that colours a site: the highest rank among its cameras.
// Inactive (was sending, now silent) is the alarm and always shows. Next a
// working camera, because No live signal is no alarm: a camera added for its
// SD cards never sends, and an old card uploaded for it must not hide that the
// site has a working camera.
const SITE_STATUS_RANK: Record<LiveStatus, number> = {
  inactive: 3,
  active: 2,
  never_reported: 1,
};

/**
 * Group project cameras by their current site and reduce each group to its
 * worst-case health. Cameras with no site and retired cameras are skipped
 * (they are not at a place).
 */
export function buildSiteHealth(cameras: Camera[]): Map<number, SiteHealth> {
  const bySite = new Map<number, SiteHealth>();
  for (const cam of cameras) {
    const siteId = cam.current_site?.id;
    if (siteId == null || cam.status === 'retired') continue;

    const cur =
      bySite.get(siteId) ??
      { status: null, minBattery: null, minSignal: null, cameraCount: 0 };

    cur.cameraCount += 1;
    if (cur.status === null || SITE_STATUS_RANK[cam.status] > SITE_STATUS_RANK[cur.status]) {
      cur.status = cam.status;
    }
    // Min over the cameras that actually report a value, so one silent camera
    // does not mask a real low reading from another.
    if (cam.battery_percentage != null) {
      cur.minBattery = cur.minBattery == null ? cam.battery_percentage : Math.min(cur.minBattery, cam.battery_percentage);
    }
    if (cam.signal_quality != null) {
      cur.minSignal = cur.minSignal == null ? cam.signal_quality : Math.min(cur.minSignal, cam.signal_quality);
    }
    bySite.set(siteId, cur);
  }
  return bySite;
}

/**
 * Colour for a site marker. `none` returns the plain place colour; a health
 * mode returns the worst-camera colour, or unknown grey when the site has no
 * camera, or none reporting that metric.
 */
export function getSiteColor(
  health: SiteHealth | undefined,
  mode: SiteColorMode,
  baseColor: string,
): string {
  if (mode === 'none') return baseColor;
  if (!health) return UNKNOWN_COLOR;
  switch (mode) {
    case 'status':
      return health.status ? getStatusColor(health.status) : UNKNOWN_COLOR;
    case 'battery':
      return getBatteryColor(health.minBattery);
    case 'signal':
      return getSignalColor(health.minSignal);
  }
}
