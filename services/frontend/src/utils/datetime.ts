/**
 * Shared date formatting helpers. Every formatter follows the language of
 * utils/locale.ts so a Dutch user sees Dutch month abbreviations and
 * relative labels ("gisteren", "3 dagen geleden"), while an English user
 * sees "yesterday", "3 days ago". Time is always rendered in 24-hour format
 * regardless of locale, matching the way Europeans and field scientists
 * expect camera-trap timestamps to read.
 *
 * Input is any ISO 8601 string parseable by `new Date()`, a unix
 * milliseconds number, or a Date instance. Null, undefined, empty string,
 * and unparseable input all return the caller-provided fallback.
 */

import { t } from 'i18next';
import { formatLocale } from './locale';

type DateInput = string | number | Date | null | undefined;

const DATE_OPTIONS: Intl.DateTimeFormatOptions = {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
};

const DATE_SHORT_OPTIONS: Intl.DateTimeFormatOptions = {
  day: 'numeric',
  month: 'short',
};

const MONTH_OPTIONS: Intl.DateTimeFormatOptions = {
  year: 'numeric',
  month: 'short',
};

const DATE_TIME_OPTIONS: Intl.DateTimeFormatOptions = {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
};

function parseDate(value: DateInput): Date | null {
  if (value === null || value === undefined || value === '') return null;
  // Some ingestion paths surface EXIF DateTimeOriginal raw as
  // "YYYY:MM:DD HH:MM:SS"; new Date() rejects the colons in the date
  // segment, so normalise to "YYYY-MM-DDTHH:MM:SS" first.
  // A date without a time is a day, not a moment. new Date() reads it as
  // midnight UTC, which is the day before west of Greenwich, so give it a
  // time to make it local.
  const normalised =
    typeof value === 'string'
      ? value.replace(/^(\d{4}):(\d{2}):(\d{2})/, '$1-$2-$3').replace(/^\d{4}-\d{2}-\d{2}$/, '$&T00:00:00') // eslint-disable-line i18next/no-literal-string
      : value;
  const date = normalised instanceof Date ? normalised : new Date(normalised);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "3 Apr 2026" / "3 apr. 2026" / "Apr 3, 2026" depending on the language. */
export function formatDate(value: DateInput, fallback = '—'): string {
  const date = parseDate(value);
  if (!date) return fallback;
  return new Intl.DateTimeFormat(formatLocale(), DATE_OPTIONS).format(date);
}

/** "3 Apr" / "3 apr." / "Apr 3" — no year, for space-constrained chart axes. */
export function formatDateShort(value: DateInput, fallback = '—'): string {
  const date = parseDate(value);
  if (!date) return fallback;
  return new Intl.DateTimeFormat(formatLocale(), DATE_SHORT_OPTIONS).format(date);
}

/** "Apr 2026" / "apr. 2026" — no day, for month-granularity chart axes. */
export function formatMonth(value: DateInput, fallback = '—'): string {
  const date = parseDate(value);
  if (!date) return fallback;
  return new Intl.DateTimeFormat(formatLocale(), MONTH_OPTIONS).format(date);
}

/** "3 Apr 2026, 14:31" / "3 apr. 2026, 14:31" — always 24-hour. */
export function formatDateTime(value: DateInput, fallback = '—'): string {
  const date = parseDate(value);
  if (!date) return fallback;
  return new Intl.DateTimeFormat(formatLocale(), DATE_TIME_OPTIONS).format(date);
}

/**
 * Human-friendly relative time for recent dates, locale-aware via
 * Intl.RelativeTimeFormat. Falls through to formatDate() for anything
 * older than 7 days.
 *
 * en: "now", "5 minutes ago", "3 hours ago", "yesterday", "3 days ago", "3 Apr 2026"
 * nl: "nu", "5 minuten geleden", "3 uur geleden", "gisteren", "3 dagen geleden", "3 apr. 2026"
 */
export function formatRelative(value: DateInput, fallback = t('common.never', 'Never')): string {
  const date = parseDate(value);
  if (!date) return fallback;
  const diffMs = Date.now() - date.getTime();
  if (diffMs < 0) return formatDate(value, fallback);

  const rtf = new Intl.RelativeTimeFormat(formatLocale(), { numeric: 'auto' });
  const diffSec = Math.floor(diffMs / 1000);
  const diffMin = Math.floor(diffSec / 60);
  const diffHr = Math.floor(diffMin / 60);
  const diffDay = Math.floor(diffHr / 24);

  if (diffDay >= 7) return formatDate(value, fallback);
  if (diffDay >= 1) return rtf.format(-diffDay, 'day');
  if (diffHr >= 1) return rtf.format(-diffHr, 'hour');
  if (diffMin >= 1) return rtf.format(-diffMin, 'minute');
  return rtf.format(0, 'second');
}

/**
 * "3 Apr 2026, 14:31:07" — as formatDateTime but with seconds.
 *
 * Only for places that compare two timestamps, where the gap is the point.
 * Camera trap photos reach the server in about twenty seconds, so minute
 * precision would round the whole answer away.
 */
export function formatDateTimeSeconds(value: DateInput, fallback = '—'): string {
  const date = parseDate(value);
  if (!date) return fallback;
  return new Intl.DateTimeFormat(formatLocale(), { ...DATE_TIME_OPTIONS, second: '2-digit' }).format(date);
}

/** Today as YYYY-MM-DD where the user is, for date fields and file names.
 * toISOString() gives the day in UTC, which differs around midnight. */
export function localToday(): string {
  return new Date().toLocaleDateString('sv');
}
