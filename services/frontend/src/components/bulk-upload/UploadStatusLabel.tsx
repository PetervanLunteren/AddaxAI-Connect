/**
 * An upload's status as the table and its panel show it: a pill for what
 * runs or needs attention, plain text for what is finished. The panel adds
 * a muted second line (time left, uploads ahead); the table keeps every row
 * on one line and shows it on hover. What it says comes from `uploadStatus`
 * in upload-rows.ts.
 */
import React from 'react';
import { Loader2 } from 'lucide-react';

import { StatusPill } from '../ui/StatusPill';
import type { UploadStatus } from './upload-rows';

export const UploadStatusLabel: React.FC<{ status: UploadStatus; oneLine?: boolean }> = ({
  status, oneLine = false,
}) => {
  const { label, detail, tone, spinner, group } = status;
  return (
    <div className="min-w-0" title={oneLine ? detail ?? undefined : undefined}>
      {tone ? (
        <StatusPill tone={tone} className="gap-1.5 whitespace-nowrap">
          {spinner && <Loader2 className="h-3 w-3 animate-spin" />}
          {label}
        </StatusPill>
      ) : (
        <span className={group === 'stopped' ? 'text-muted-foreground' : undefined}>{label}</span>
      )}
      {detail && !oneLine && <p className="mt-1 text-xs text-muted-foreground">{detail}</p>}
    </div>
  );
};
