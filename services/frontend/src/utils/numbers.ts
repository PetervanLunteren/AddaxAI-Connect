import { formatLocale } from './locale';

/** A count for people, with separators: "12,345" or "12.345" by language. */
export const formatNumber = (value: number): string => value.toLocaleString(formatLocale());

/** A number with a fixed number of decimals: "1.25" or "1,25" by language. */
export const formatDecimals = (value: number, digits: number): string =>
  value.toLocaleString(formatLocale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
