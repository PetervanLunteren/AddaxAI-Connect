/**
 * Labels for rejection reasons.
 *
 * One list for the Live feed, File management and the camera slide-out, so a
 * reason reads the same everywhere. The keys are the reason strings ingestion
 * writes (services/ingestion/main.py). Plain, natural caps, no colons.
 */
import { t } from 'i18next';

const REASON_LABELS: Record<string, string> = {
  missing_gps: t('rejection.missingGps', 'Missing GPS'),
  invalid_gps: t('rejection.invalidGps', 'Invalid GPS'),
  missing_datetime: t('rejection.missingDatetime', 'Missing date'),
  missing_device_id: t('rejection.missingDeviceId', 'Missing camera ID'),
  unknown_camera: t('rejection.unknownCamera', 'Unknown camera'),
  unsupported_camera: t('rejection.unsupportedCamera', 'Unsupported camera'),
  no_camera_exif: t('rejection.noCameraExif', 'No camera info'),
  exif_extraction_failed: t('rejection.exifExtractionFailed', 'No metadata'),
  validation_failed: t('rejection.validationFailed', 'Invalid file'),
  parse_failed: t('rejection.parseFailed', 'Bad report'),
  unsupported_file_type: t('rejection.unsupportedFileType', 'Unsupported file'),
  late_duplicate: t('rejection.lateDuplicate', 'Late duplicate'),
};

export function rejectionReasonLabel(reason: string | null | undefined): string {
  if (!reason) return t('rejection.rejected', 'Rejected');
  return REASON_LABELS[reason] ?? reason.replace(/_/g, ' ');
}
