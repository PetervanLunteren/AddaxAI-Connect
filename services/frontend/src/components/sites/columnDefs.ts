/**
 * Column definitions for the sites table.
 *
 * Single source of truth for which columns the table can render, in what
 * order, and which are visible by default. Both the ColumnPicker and the
 * page render off this list. Visibility persists per browser via
 * localStorage, handled by the shared column-prefs helper.
 */
import { t } from 'i18next';
import { makeColumnPrefs } from '../../lib/columnPrefs';

export type SiteColumnId =
  | 'name'
  | 'tags'
  | 'habitat'
  | 'cameras'
  | 'deployments'
  | 'images'
  | 'last_activity'
  | 'coordinates'
  | 'notes';

export const siteColumnPrefs = makeColumnPrefs<SiteColumnId>('sites-visible-columns', [
  { id: 'name', label: t('common.name', 'Name'), defaultVisible: true, sortable: true, alwaysVisible: true },
  { id: 'tags', label: t('sites.column.tags', 'Tags'), defaultVisible: true, sortable: true },
  { id: 'habitat', label: t('sites.column.habitat', 'Habitat'), defaultVisible: false, sortable: true },
  { id: 'cameras', label: t('sites.column.cameras', 'Cameras'), defaultVisible: true, sortable: true },
  { id: 'deployments', label: t('sites.column.deployments', 'Deployments'), defaultVisible: false, sortable: true },
  { id: 'images', label: t('sites.column.images', 'Images'), defaultVisible: true, sortable: true },
  { id: 'last_activity', label: t('sites.column.lastActivity', 'Last activity'), defaultVisible: true, sortable: true },
  { id: 'coordinates', label: t('sites.column.coordinates', 'Coordinates'), defaultVisible: false, sortable: false },
  { id: 'notes', label: t('sites.column.notes', 'Notes'), defaultVisible: false, sortable: false },
]);
