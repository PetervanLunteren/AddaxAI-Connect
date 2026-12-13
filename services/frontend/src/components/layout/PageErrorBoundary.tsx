/**
 * Around every page: when the page cannot load its data (isPageLoadFailure in
 * lib/query-client.ts) or breaks, it says so and offers Try again, instead of
 * showing an empty page.
 *
 * Two places use it. AppLayout puts it around a project page, so the sidebar
 * stays. ProtectedRoute puts it around every page behind the login with a top
 * bar of its own, because a server page draws its top bar itself and is gone
 * with the page.
 */
import { t } from 'i18next';
import React from 'react';
import { useLocation } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import ErrorBoundary from '../ErrorBoundary';
import { LoadFailed } from '../ui/LoadFailed';
import { isPageLoadFailure } from '../../lib/query-client';
import { TopBar, TopBarLogo } from './TopBar';

interface PageErrorBoundaryProps {
  children: React.ReactNode;
  withTopBar?: boolean;
}

export const PageErrorBoundary: React.FC<PageErrorBoundaryProps> = ({ children, withTopBar = false }) => {
  const { pathname } = useLocation();
  const queryClient = useQueryClient();

  // Once queries may throw, TanStack no longer fetches a failed query again
  // when it mounts. Clearing the failed ones lets the page fetch them again,
  // on Try again and when leaving the failed page.
  const clearFailed = () => {
    void queryClient.resetQueries({
      predicate: (query) => isPageLoadFailure(query.state.error, query),
    });
  };

  const fallback = (retry: () => void) => {
    const message = <LoadFailed message={t('layout.pageFailed', 'Could not load this page.')} onRetry={retry} />;
    return withTopBar ? (
      <div className="min-h-screen bg-background">
        <TopBar left={<TopBarLogo />} />
        {message}
      </div>
    ) : message;
  };

  return (
    <ErrorBoundary fallback={fallback} onReset={clearFailed} resetKey={pathname}>
      {children}
    </ErrorBoundary>
  );
};
