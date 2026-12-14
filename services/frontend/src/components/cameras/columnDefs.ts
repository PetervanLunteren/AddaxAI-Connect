/**
 * Column definitions for the cameras table.
 *
 * Single source of truth for which columns the table can render, in what
 * order, and which are visible by default. Both the ColumnPicker and the
 * page render off this list. The picker only toggles visibility; reorder
 * is intentionally out of scope for v1.
 *
 * Visibility persists per browser via localStorage, handled by the shared
 * column-prefs helper (lib/columnPrefs.ts).
 */
import { t } from 'i18next';
import { makeColumnPrefs } from '../../lib/columnPrefs';

export type ColumnId =
  | 'device_id'
  | 'tags'
  | 'status'
  | 'battery'
  | 'signal'
  | 'sd_used'
  | 'temperature'
  | 'last_image'
  | 'last_report'
  | 'site'
  | 'location'
  | 'notes'
  | 'sim_expiry'
  | 'last_maintenance'
  | 'rejected'
  | 'unplaced';

// The key carries a version. A saved list from an older release lacks any
// column added since, and load() cannot tell "new column" from "hidden on
// purpose", so bumping the key resets everyone once and the new default
// shows. v2: 'rejected' added, August 2026. 'rejected' went off by default
// in November 2026 without a bump on purpose: saved lists keep it, new ones
// do not. To do is the warning now, the column is detail.
// 'unplaced' came in November 2026 off by default, also without a bump.
export const cameraColumnPrefs = makeColumnPrefs<ColumnId>('cameras-visible-columns-v2', [
  { id: 'device_id', label: t('cameras.column.deviceId', 'Camera ID'), defaultVisible: true, sortable: true },
  { id: 'tags', label: t('cameras.column.tags', 'Tags'), defaultVisible: false, sortable: true },
  { id: 'status', label: t('cameras.column.status', 'Status'), defaultVisible: true, sortable: true },
  { id: 'site', label: t('cameras.column.site', 'Site'), defaultVisible: true, sortable: true },
  { id: 'battery', label: t('cameras.column.battery', 'Battery'), defaultVisible: true, sortable: true },
  { id: 'signal', label: t('cameras.column.signal', 'Signal'), defaultVisible: true, sortable: true },
  { id: 'sd_used', label: t('cameras.column.sdUsed', 'SD used'), defaultVisible: false, sortable: true },
  { id: 'temperature', label: t('cameras.column.temperature', 'Temperature'), defaultVisible: false, sortable: true },
  { id: 'last_report', label: t('cameras.column.lastReport', 'Last report'), defaultVisible: false, sortable: true },
  { id: 'last_image', label: t('cameras.column.lastImage', 'Last image'), defaultVisible: true, sortable: true },
  { id: 'rejected', label: t('cameras.column.rejected', 'Rejected files'), defaultVisible: false, sortable: true },
  { id: 'unplaced', label: t('cameras.column.unplaced', 'Without site'), defaultVisible: false, sortable: true },
  { id: 'location', label: t('cameras.column.location', 'Last GPS reading'), defaultVisible: false, sortable: true },
  { id: 'notes', label: t('cameras.column.notes', 'Notes'), defaultVisible: false, sortable: false },
  { id: 'sim_expiry', label: t('cameras.column.simExpiry', 'SIM expiry'), defaultVisible: false, sortable: true },
  { id: 'last_maintenance', label: t('cameras.column.lastService', 'Last service'), defaultVisible: false, sortable: true },
]);
