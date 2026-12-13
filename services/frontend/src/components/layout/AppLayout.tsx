/**
 * Main application layout with sidebar, around every project page.
 *
 * A project page is shown once its project is known: the project in the
 * address, selected from the user's project list (ProjectContext). Until
 * then the layout says what it waits for, so no page ever renders without
 * a project or with the previous one.
 */
import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Menu } from 'lucide-react';
import { useProject } from '../../contexts/ProjectContext';
import { Sidebar } from './Sidebar';
import { TopBar, TopBarLogo } from './TopBar';
import { InstallHint } from '../InstallApp';
import { LoadFailed } from '../ui/LoadFailed';
import { PageErrorBoundary } from './PageErrorBoundary';

interface AppLayoutProps {
  children: React.ReactNode;
}

export const AppLayout: React.FC<AppLayoutProps> = ({ children }) => {
  const { t } = useTranslation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { missingProject, projectsFailed, refreshProjects, selectedProject, loading } = useProject();
  const { projectId } = useParams();
  const projectKnown = selectedProject !== null && String(selectedProject.id) === projectId;

  return (
    <div className="min-h-screen bg-background">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <main className="lg:pl-64 min-h-screen">
        {/* On a phone the bar also opens the navigation and shows the logo.
            On desktop the sidebar does both, and the bar holds the account
            menu only. */}
        <TopBar
          left={
            <div className="flex items-center gap-3 lg:hidden">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label={t('nav.openMenu', 'Open menu')}
                className="p-2 -ml-2 rounded-md hover:bg-accent"
              >
                <Menu className="h-5 w-5" />
              </button>
              <TopBarLogo />
            </div>
          }
        />

        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
          {/* The page only once its project is known. Before that: the
              project does not exist for this user, the project list failed
              to load, or it is still loading. Nothing for the moment
              between the list arriving and the project being selected. */}
          {missingProject ? (
            <div className="py-16 text-center space-y-3">
              <p className="text-muted-foreground">{t('layout.missingProject', 'This project does not exist, or you have no access to it.')}</p>
              <Link to="/projects" className="text-sm text-primary hover:underline">{t('nav.backToProjects', 'Back to projects')}</Link>
            </div>
          ) : projectKnown ? (
            <PageErrorBoundary>{children}</PageErrorBoundary>
          ) : projectsFailed ? (
            <LoadFailed message={t('layout.projectsFailed', 'Could not load your projects.')} onRetry={refreshProjects} />
          ) : loading ? (
            <p className="py-16 text-center text-muted-foreground">{t('common.loadingDots', 'Loading...')}</p>
          ) : null}
        </div>
      </main>

      {/* One-time install discovery hint. Lives here so it only shows after
          login, never on the shared demo login page. */}
      <InstallHint />
    </div>
  );
};
