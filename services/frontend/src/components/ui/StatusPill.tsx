/**
 * A small rounded status pill: connected, error, linked, and so on.
 *
 * One place for the tone-to-color mapping so every status badge in the app
 * reads the same. The neutral tone matches the count and "Linked" badges that
 * already exist.
 */
import React from 'react';

export type PillTone = 'success' | 'error' | 'warning' | 'neutral' | 'muted';

/* eslint-disable no-restricted-syntax -- class names, not text */
const TONES: Record<PillTone, string> = {
  success: 'bg-success-subtle text-success-ink',
  error: 'bg-destructive-subtle text-destructive-ink',
  warning: 'bg-warning-subtle text-warning-ink',
  neutral: 'bg-primary/10 text-primary',
  muted: 'bg-muted text-muted-foreground',
};
/* eslint-enable no-restricted-syntax */

interface StatusPillProps {
  tone: PillTone;
  children: React.ReactNode;
  className?: string;
}

export const StatusPill: React.FC<StatusPillProps> = ({ tone, children, className = '' }) => (
  <span className={`inline-flex items-center px-2.5 py-1 text-xs font-medium rounded-full ${TONES[tone]} ${className}`}>
    {children}
  </span>
);
