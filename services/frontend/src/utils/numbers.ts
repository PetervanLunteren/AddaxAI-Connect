import { formatLocale } from './locale';

/** A count for people, with separators: "12,345" or "12.345" by language. */
export const formatNumber = (value: number): string => value.toLocaleString(formatLocale());

/** A number with a fixed number of decimals: "1.25" or "1,25" by language. */
export const formatDecimals = (value: number, digits: number): string =>
  value.toLocaleString(formatLocale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** A share of 1 as a whole percentage: 0.36 is "36%" or "36 %" by language. */
export const formatPercent = (share: number): string =>
  share.toLocaleString(formatLocale(), { style: 'percent' });

/** Two shares of 1 as a range: "30% - 70%". */
export const formatPercentRange = (low: number, high: number): string =>
  `${formatPercent(low)} - ${formatPercent(high)}`;
