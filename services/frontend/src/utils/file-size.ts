import { formatDecimals } from './numbers';

/** A file size for people: "512 B", "3.4 KB", "4.1 MB", "5.5 GB". "-" when unknown. */
export function formatFileSize(bytes: number | null): string {
  if (bytes === null) return '-';
  if (bytes < 1024) return `${bytes} B`; // eslint-disable-line i18next/no-literal-string
  if (bytes < 1024 ** 2) return `${formatDecimals(bytes / 1024, 1)} KB`; // eslint-disable-line i18next/no-literal-string
  if (bytes < 1024 ** 3) return `${formatDecimals(bytes / 1024 ** 2, 1)} MB`; // eslint-disable-line i18next/no-literal-string
  return `${formatDecimals(bytes / 1024 ** 3, 1)} GB`; // eslint-disable-line i18next/no-literal-string
}
