/**
 * Dashboard shell: page header and the Overview / Explore tab strip.
 *
 * The two tabs are real routes, so deep links, the back button and
 * "open in new tab" all work. The current query string is carried across when
 * switching tabs, which is what keeps the Explore filters in place.
 *
 * Only Explore has filters. Overview always shows the whole project and never
 * reads the query string, so moving between the tabs cannot disturb what
 * Explore has selected, and Overview cannot end up filtered by a control it
 * does not show.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink, Outlet, useLocation, useParams } from 'react-router-dom';
import { tabClass } from '../../components/ui/TabStrip';

export const DashboardLayout: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const { pathname, search } = useLocation();
  const base = `/projects/${projectId}/dashboard`;
  const onExplore = pathname.endsWith('/explore');

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-0">{t('dashboard.page.title', 'Dashboard')}</h1>
        {/* One line per tab, because the two tabs answer different questions.
            How the numbers are counted is explained on the card it applies
            to, not here. */}
        <p className="text-sm text-gray-600 mt-1">
          {onExplore
            ? t('dashboard.page.exploreCaption', 'One species at a time, over a date range you choose.')
            : t('dashboard.page.overviewCaption', 'The state of the project, across all species.')}
        </p>
      </div>

      {/* Species filtering hint (DeepFaune projects, admins, not yet narrowed) */}

      <div className="flex border-b">
        {/* `end` is required, otherwise the Explore route would also mark
            this tab active. */}
        <NavLink end to={{ pathname: base, search }} className={({ isActive }) => tabClass(isActive)}>
          {t('dashboard.page.overview', 'Overview')}
        </NavLink>
        <NavLink to={{ pathname: `${base}/explore`, search }} className={({ isActive }) => tabClass(isActive)}>
          {t('dashboard.page.explore', 'Explore')}
        </NavLink>
      </div>

      <Outlet />
    </div>
  );
};
