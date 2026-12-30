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
import { getRejectedFileText, type RejectedFile } from '../api/ingestion-monitoring';
import { AuthenticatedImage } from './AuthenticatedImage';
import { Callout } from './ui/Callout';

export const RejectedFilePreview: React.FC<{ file: RejectedFile }> = ({ file }) => {
  const { t } = useTranslation();

  const { data, isPending, isError } = useQuery({
    queryKey: ['rejected-file-text', file.id],
    queryFn: () => getRejectedFileText(file.id),
    enabled: file.preview === 'text',
    throwOnError: false, // shows its own error
  });

  const notShown = (
    <Callout variant="info">{t('fileManagement.preview.notShown', 'This file cannot be shown')}</Callout>
  );

  if (file.preview === 'image') {
    return (
      <AuthenticatedImage
        src={`/api/ingestion-monitoring/rejected-files/${file.id}/image`} // eslint-disable-line i18next/no-literal-string
        alt={file.filename}
        // Never wider than the dialog, and a small picture is not blown up
        className="max-w-full rounded-md"
        fallback={notShown}
      />
    );
  }

  if (isPending) {
    return <p className="text-sm text-muted-foreground">{t('common.loadingDots', 'Loading...')}</p>;
  }
  if (isError) return notShown;
  if (data.text === '') {
    return <Callout variant="info">{t('fileManagement.preview.empty', 'This file is empty')}</Callout>;
  }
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
