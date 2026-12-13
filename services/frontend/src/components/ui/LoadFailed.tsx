/**
 * The message in place of something that could not load, with Try again.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from './Button';

interface LoadFailedProps {
  message: string;
  onRetry: () => void;
}

export const LoadFailed: React.FC<LoadFailedProps> = ({ message, onRetry }) => {
  const { t } = useTranslation();
  return (
    <div className="py-16 text-center space-y-3">
      <p className="text-muted-foreground">{message}</p>
      <Button variant="outline" size="sm" onClick={onRetry}>{t('common.tryAgain', 'Try again')}</Button>
    </div>
  );
};
