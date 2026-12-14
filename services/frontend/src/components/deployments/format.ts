/**
 * How deployments are worded: days, distances, names. One place, so a card,
 * a table cell and a sentence say the same thing the same way.
 */
import { t } from 'i18next';
import { formatDate } from '../../utils/datetime';
import { formatDecimals } from '../../utils/numbers';

// Plain day labels from YYYY-MM-DD, never shifted by the browser's timezone.
export const dayLabel = (day: string) => formatDate(`${day}T12:00:00`); // eslint-disable-line i18next/no-literal-string

/** "1 Aug 2026 to 31 Aug 2026", "to now" while the camera is still there. */
export const daySpan = (startDate: string | null, endDate: string | null) => {
  const from = startDate ? dayLabel(startDate) : '-';
  return endDate
    ? t('common.dateRange', '{{from}} to {{to}}', { from, to: dayLabel(endDate) })
    : t('deployments.span.toNow', '{{from}} to now', { from });
};

/** Today as YYYY-MM-DD on the browser's own clock, as a date field shows it. */
export function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/**
 * Whether two periods of days (YYYY-MM-DD) share a day. A null end is still
 * open. A null start is a period without days, which overlaps nothing.
 */
export const daysOverlap = (
  aStart: string | null, aEnd: string | null, bStart: string | null, bEnd: string | null,
) =>
  aStart !== null && bStart !== null &&
  (aEnd === null || bStart <= aEnd) && (bEnd === null || aStart <= bEnd);

export const metresLabel = (m: number) =>
  (m < 1000 ? `${Math.round(m)} m` : `${formatDecimals(m / 1000, 1)} km`);

// The site's own name, as on the Sites page, also while it is still the
// automatic "Site at 52.0935, 5.8149": one place has one name everywhere.
// For a name on its own (a card, a cell). A sentence about a deployment
// without a site is a text of its own.
export const siteLabel = (name: string | null | undefined) => name || t('deployments.site.none', 'No site');

// A camera's name where it stands as the camera of a photo, deployment or
// upload. An upload to a chosen site that named no camera has none: the
// server sends null and the text is the same everywhere, never a link.
export const cameraLabel = (name: string | null | undefined) => name || t('deployments.camera.unknown', 'Not known');

// The options of a camera filter: the project's cameras, plus every chosen id
// that is not among them. Such an id is the camera of an upload that named
// none, reached through a link of its deployment card, and it reads as
// everywhere else instead of as a bare number.
export const cameraFilterOptions = (
  cameras: { id: number; name: string }[],
  chosenIds: string[],
) => [
  ...cameras.map((c) => ({ label: c.name, value: String(c.id) })),
  ...chosenIds
    .filter((id) => id !== '' && !cameras.some((c) => String(c.id) === id))
    .map((id) => ({ label: cameraLabel(null), value: id })),
];
