/**
 * The words for a SIM expiry date, for the camera slide-out and the cameras
 * table. Whether a card counts as expiring is the server's rule
 * (`sim_expiring` on the camera, shared/camera_status.py), the same one the
 * monthly email and To do use.
 */
import { differenceInCalendarDays, parseISO } from 'date-fns';
import { t } from 'i18next';

// Human-readable status for a SIM expiry date. Used as a caption next to
// the date input on the slideout edit form and inside the cameras table cell.
export function formatSimExpiryStatus(date: string | null | undefined): string {
  if (!date) return t('common.notSet', 'Not set');
  const days = differenceInCalendarDays(parseISO(date), new Date());
  if (days < 0) {
    return t('sim.expired', { count: -days, defaultValue_one: 'Expired {{count}} day ago', defaultValue_other: 'Expired {{count}} days ago' });
  }
  if (days === 0) return t('sim.expiresToday', 'Expires today');
  return t('sim.expires', { count: days, defaultValue_one: 'Expires in {{count}} day', defaultValue_other: 'Expires in {{count}} days' });
}

/** Red text for a card that is expiring, muted otherwise. */
export const simExpiryClass = (expiring: boolean): string =>
  expiring ? 'text-destructive' : 'text-muted-foreground';
