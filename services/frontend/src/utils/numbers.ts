import { formatLocale } from './locale';

/** A count for people, with separators: "12,345" or "12.345" by language. */
export const formatNumber = (value: number): string => value.toLocaleString(formatLocale());
