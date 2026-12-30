/**
 * What is inside a rejected file: the photo, or the text of a daily report.
 *
 * The server decides which files get a preview (`file.preview`) and sends a
 * photo as a new, smaller JPEG, never the uploaded bytes. Text is put on the
 * page as text, so markup in an uploaded file is shown and never run.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { getRejectedFileText, type RejectedFile } from '../api/ingestion-monitoring';
import { AuthenticatedImage } from './AuthenticatedImage';
import { Callout } from './ui/Callout';

export const RejectedFilePreview: React.FC<{ file: RejectedFile }> = ({ file }) => {
  const { t } = useTranslation();

  const { data, isPending, error } = useQuery({
    queryKey: ['rejected-file-text', file.id],
    queryFn: () => getRejectedFileText(file.id),
    enabled: file.preview === 'text' && file.size_bytes !== 0,
    throwOnError: false, // shows its own error
    retry: false, // a file that is gone stays gone, say so at once
  });

  const empty = <Callout variant="info">{t('fileManagement.preview.empty', 'This file is empty')}</Callout>;

  // A 404 is a row whose file is gone from the disk, for example after the
  // database was restored without the files. Anything else is a file the
  // server refused to show, such as a .jpg that is not a picture.
  const notShown = (failure: unknown) => (
    <Callout variant="info">
      {isAxiosError(failure) && failure.response?.status === 404
        ? t('fileManagement.preview.gone', 'This file is no longer on the server')
        : t('fileManagement.preview.notShown', 'This file cannot be shown')}
    </Callout>
  );

  // Nothing to ask the server for, and the most common file without a picture
  if (file.size_bytes === 0) return empty;

  if (file.preview === 'image') {
    return (
      <AuthenticatedImage
        src={`/api/ingestion-monitoring/rejected-files/${file.id}/image`} // eslint-disable-line i18next/no-literal-string
        alt={file.filename}
        // Never wider or taller than fits the dialog, and a small picture is
        // not blown up
        className="max-w-full max-h-[70vh] w-auto rounded-md"
        fallback={notShown}
      />
    );
  }

  if (isPending) {
    return <p className="text-sm text-muted-foreground">{t('common.loadingDots', 'Loading...')}</p>;
  }
  if (error) return notShown(error);
  if (data.text === '') return empty; // a row from before the size was stored
  return (
    <div className="space-y-2">
      <pre className="p-3 bg-muted rounded-md font-mono text-xs whitespace-pre-wrap break-all max-h-60 overflow-y-auto">
        {data.text}
      </pre>
      {data.truncated && (
        <p className="text-xs text-muted-foreground">
          {t('fileManagement.preview.truncated', 'Only the first part of this file is shown')}
        </p>
      )}
    </div>
  );
};
