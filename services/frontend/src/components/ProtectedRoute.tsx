/**
 * Protected route wrapper
 *
 * Redirects to login if user is not authenticated. Every page behind the
 * login goes through here, so this is also where a page that cannot load is
 * caught (PageErrorBoundary), and where the language of the account takes
 * over from the one this device started with. Here and not at the login
 * itself, because the address is the page to open by now and the switch
 * reloads it.
 */
import React, { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { languageDiffers, switchLanguage } from '../i18n';
import { PageErrorBoundary } from './layout/PageErrorBoundary';

interface ProtectedRouteProps {
  children: React.ReactNode;
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ children }) => {
  const { t } = useTranslation();
  const { user, loading } = useAuth();
  const location = useLocation();
  const newLanguage = user && languageDiffers(user.language) ? user.language : null;

  useEffect(() => {
    if (newLanguage) switchLanguage(newLanguage);
  }, [newLanguage]);

  if (loading || newLanguage) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-muted-foreground">{t('common.loadingDots', 'Loading...')}</div>
      </div>
    );
  }

  if (!user) {
    const returnTo = location.pathname + location.search;
    const loginUrl = returnTo && returnTo !== '/'
      ? `/login?from=${encodeURIComponent(returnTo)}`
      : '/login';
    return <Navigate to={loginUrl} replace />;
  }

  return <PageErrorBoundary withTopBar>{children}</PageErrorBoundary>;
};
