/**
 * The bar above a table while rows are selected, shared by the cameras,
 * sites and service tables. The page passes its action buttons as
 * children; the count and the button that clears the selection are the
 * same everywhere.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from './Button';

interface BulkActionBarProps {
  /** How many rows are selected, as a whole text: "3 of 20 cameras selected". */
  summary: string;
  onClear: () => void;
  children: React.ReactNode;
}

export const BulkActionBar: React.FC<BulkActionBarProps> = ({ summary, onClear, children }) => {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-3 p-3 mb-3 bg-muted rounded-md flex-wrap">
      <span className="text-sm font-medium">{summary}</span>
      <div className="flex gap-2 flex-wrap ml-auto">
        {children}
        <Button variant="ghost" size="sm" onClick={onClear}>
          {t('common.clearSelection', 'Clear selection')}
        </Button>
      </div>
    </div>
  );
};
