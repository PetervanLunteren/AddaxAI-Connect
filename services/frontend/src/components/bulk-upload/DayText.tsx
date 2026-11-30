/**
 * A day as "2 Sept 2026", or a muted "-" when there is none. Used by the
 * upload table and its panel for the upload day and the photo days.
 */
import React from 'react';

import { formatDate } from '../../utils/datetime';

export const DayText: React.FC<{ value: string | null; title?: string }> = ({ value, title }) => (
  value ? <span title={title}>{formatDate(value)}</span> : <span className="text-muted-foreground">-</span>
);
