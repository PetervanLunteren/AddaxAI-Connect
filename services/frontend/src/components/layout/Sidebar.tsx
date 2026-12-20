/**
 * Sidebar navigation component
 */
import React, { useState } from 'react';
import { NavLink, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  CardSim,
  Camera,
  MapPin,
  LayoutDashboard,
  Images,
  Activity,
  Bell,
  Download,
  FileText,
  X,
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  ShieldAlert,
  Users,
  CirclePile,
  Settings,
  Map,
  ListChecks,
  Upload,
  BarChart3,
  Grid3x3,
  Lightbulb,
  GanttChartSquare,
  TrendingUp,
  LineChart,
  Table2,
  Plug,
  Radio,
  Footprints,
  Rabbit,
  Wrench,
  KeyRound,
  History,
} from 'lucide-react';
import { useProject } from '../../contexts/ProjectContext';
import { cn } from '../../lib/utils';
import { LastUpdate } from '../LastUpdate';
import { InstallAppButton } from '../InstallApp';

interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ isOpen, onClose }) => {
  const { t } = useTranslation();
  const { selectedProject, isProjectAdmin } = useProject();
  const { projectId } = useParams<{ projectId: string }>();
  const [adminToolsOpen, setAdminToolsOpen] = useState(false);
  const [insightsOpen, setInsightsOpen] = useState(false);
  const [integrationsOpen, setIntegrationsOpen] = useState(false);

  // Navigation items (all project-specific). Map and Performance now live
  // under the collapsible Insights group below.
  // A thin divider is drawn before an item with startsSection, so the flat
  // list reads as groups (field, data, outputs) without nesting the items,
  // which would add a click to high-traffic pages.
  const navItems = [
    { to: `/projects/${projectId}/dashboard`, icon: LayoutDashboard, label: t('nav.dashboard', 'Dashboard') },
    { to: `/projects/${projectId}/sites`, icon: MapPin, label: t('nav.sites', 'Sites'), startsSection: true },
    { to: `/projects/${projectId}/cameras`, icon: Camera, label: t('nav.cameras', 'Cameras') },
    { to: `/projects/${projectId}/service`, icon: Wrench, label: t('nav.service', 'Service') },
    { to: `/projects/${projectId}/images`, icon: Images, label: t('nav.images', 'Images'), startsSection: true },
    { to: `/projects/${projectId}/live-feed`, icon: Activity, label: t('nav.liveFeed', 'Live feed') },
    { to: `/projects/${projectId}/notifications`, icon: Bell, label: t('nav.notifications', 'Notifications') },
    { to: `/projects/${projectId}/exports`, icon: Download, label: t('nav.exports', 'Exports'), startsSection: true },
    { to: `/projects/${projectId}/documents`, icon: FileText, label: t('nav.documents', 'Documents') },
  ];

  // Insights group - deeper analytical views, ordered + iconed identically
  // to AddaxAI WebUI's Insights submenu so the two products feel the same
  // here. Naive occupancy is Connect-only (WebUI does not have it) and
  // appears last in the group.
  const insightsItems = [
    { to: `/projects/${projectId}/insights/map`, icon: Map, label: t('nav.map', 'Map') },
    { to: `/projects/${projectId}/insights/trend`, icon: TrendingUp, label: t('nav.trend', 'Trend') },
    { to: `/projects/${projectId}/insights/deployment-timeline`, icon: GanttChartSquare, label: t('nav.timeline', 'Timeline') },
    { to: `/projects/${projectId}/insights/activity-overlap`, icon: LineChart, label: t('nav.activityOverlap', 'Activity overlap') },
    { to: `/projects/${projectId}/insights/group-size`, icon: CirclePile, label: t('nav.groupSize', 'Group size') },
    { to: `/projects/${projectId}/insights/confusion-matrix`, icon: Grid3x3, label: t('nav.confusionMatrix', 'Confusion matrix') },
    { to: `/projects/${projectId}/insights/per-class-performance`, icon: Table2, label: t('nav.performance', 'Performance') },
    { to: `/projects/${projectId}/insights/naive-occupancy`, icon: BarChart3, label: t('nav.naiveOccupancy', 'Naive occupancy') },
  ];

  // Integrations - connections to other platforms, one page each. First the
  // platforms this project sends to, then API keys, with which a platform
  // reads from it. Project level, so project admins only. Every integration
  // is listed whether it is set up or not, so people discover what exists.
  const integrationItems = [
    { to: `/projects/${projectId}/integrations/earthranger`, icon: Radio, label: 'EarthRanger' },
    { to: `/projects/${projectId}/integrations/sensingclues`, icon: Footprints, label: 'Sensing Clues' },
    { to: `/projects/${projectId}/integrations/wildlifenl`, icon: Rabbit, label: 'WildlifeNL' },
    { to: `/projects/${projectId}/api-keys`, icon: KeyRound, label: t('nav.apiKeys', 'API keys') },
  ];

  // Admin tools - visible to project admins and server admins. Deployments
  // sits next to Curation, the other place to clean up what the app did. No
  // badges here or anywhere in the navigation: what needs somebody is in
  // To do in the top bar (components/layout/TodoMenu.tsx).
  const adminTools = [
    { to: `/projects/${projectId}/settings`, icon: Settings, label: t('nav.settings', 'Settings') },
    { to: `/projects/${projectId}/users`, icon: Users, label: t('nav.users', 'Users'), requiresAdmin: true },
    { to: `/projects/${projectId}/manage-images`, icon: ListChecks, label: t('nav.curation', 'Curation') },
    { to: `/projects/${projectId}/deployments`, icon: CardSim, label: t('nav.deployments', 'Deployments') },
    { to: `/projects/${projectId}/bulk-upload`, icon: Upload, label: t('nav.bulkUpload', 'Bulk upload') },
    { to: `/projects/${projectId}/activity`, icon: History, label: t('nav.activityLog', 'Activity log') },
  ];

  return (
    <>
      {/* Mobile backdrop */}
      {isOpen && (
        <div
          className="fixed inset-0 bg-background/80 backdrop-blur-sm z-40 lg:hidden"
          onClick={onClose}
        />
      )}

      {/* Sidebar. Fixed elements ignore the body safe-area padding, so pad
          for the notch and home indicator here (both 0 outside the
          installed app). */}
      <aside
        className={cn(
          'fixed top-0 left-0 z-50 flex flex-col h-[100dvh] w-64 bg-card border-r border-border transition-transform duration-300',
          'pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]',
          'lg:translate-x-0',
          isOpen ? 'translate-x-0' : '-translate-x-full'
        )}
      >
        {/* Header */}
        {/* Same height as the top bar beside it, so the two lines meet */}
        <div className="flex items-center justify-between h-14 px-6 border-b border-border shrink-0">
          <div className="flex items-center space-x-3">
            <img src="/logo-wide.png" alt="AddaxAI Connect" className="h-9 w-auto" />
          </div>
          <button
            onClick={onClose}
            className="lg:hidden p-2 hover:bg-accent rounded-md"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Project header sits between the logo and the nav so the
            active project and its back-link are at the top, where
            users expect workspace context to live. */}
        {selectedProject && (
          <div className="px-4 pt-4 pb-4 border-b border-border shrink-0">
            <div className="border-l-[3px] border-primary pl-3">
              <p className="truncate text-base font-bold text-primary leading-tight">
                {selectedProject.name}
              </p>
              <NavLink
                to="/projects"
                className="mt-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
              >
                <ArrowLeft className="h-3 w-3" />
                {t('nav.backToProjects', 'Back to projects')}
              </NavLink>
            </div>
          </div>
        )}

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-4 py-4 space-y-1 [&_button]:text-left [&_svg]:shrink-0">
          {navItems.map((item) => (
            <React.Fragment key={item.to}>
              {item.startsSection && (
                <div className="my-2 border-t border-border" aria-hidden="true" />
              )}
              <NavLink
                to={item.to}
                onClick={onClose}
                className={({ isActive }) =>
                  cn(
                    'flex items-center justify-between px-4 py-3 rounded-md text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                  )
                }
              >
                <div className="flex items-center space-x-3">
                  <item.icon className="h-5 w-5" />
                  <span>{item.label}</span>
                </div>
              </NavLink>
            </React.Fragment>
          ))}

          {/* Insights section (collapsible) */}
          <div className="mt-2">
            <button
              onClick={() => setInsightsOpen(!insightsOpen)}
              className="flex items-center justify-between w-full px-4 py-3 rounded-md text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <div className="flex items-center space-x-3">
                <Lightbulb className="h-5 w-5" />
                <span>{t('nav.insights', 'Insights')}</span>
              </div>
              {insightsOpen ? (
                <ChevronDown className="h-4 w-4" />
              ) : (
                <ChevronRight className="h-4 w-4" />
              )}
            </button>

            {insightsOpen && (
              <div className="ml-4 mt-1 space-y-1">
                {insightsItems.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={onClose}
                    className={({ isActive }) =>
                      cn(
                        'flex items-center space-x-3 px-4 py-2 rounded-md text-sm font-medium transition-colors',
                        isActive
                          ? 'bg-primary text-primary-foreground'
                          : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                      )
                    }
                  >
                    <item.icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </div>
            )}
          </div>

          {/* Integrations section (collapsible, project admins). */}
          {isProjectAdmin && (
            <div className="mt-2">
              <button
                onClick={() => setIntegrationsOpen(!integrationsOpen)}
                className="flex items-center justify-between w-full px-4 py-3 rounded-md text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
              >
                <div className="flex items-center space-x-3">
                  <Plug className="h-5 w-5" />
                  <span>{t('nav.integrations', 'Integrations')}</span>
                </div>
                {integrationsOpen ? (
                  <ChevronDown className="h-4 w-4" />
                ) : (
                  <ChevronRight className="h-4 w-4" />
                )}
              </button>

              {integrationsOpen && (
                <div className="ml-4 mt-1 space-y-1">
                  {integrationItems.map((item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      onClick={onClose}
                      className={({ isActive }) =>
                        cn(
                          'flex items-center space-x-3 px-4 py-2 rounded-md text-sm font-medium transition-colors',
                          isActive
                            ? 'bg-primary text-primary-foreground'
                            : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                        )
                      }
                    >
                      <item.icon className="h-4 w-4" />
                      <span>{item.label}</span>
                    </NavLink>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Admin Tools Section (project admin or server admin) */}
          {isProjectAdmin && (
            <div className="mt-2">
              <button
                onClick={() => setAdminToolsOpen(!adminToolsOpen)}
                className="flex items-center justify-between w-full px-4 py-3 rounded-md text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
              >
                <div className="flex items-center space-x-3">
                  <ShieldAlert className="h-5 w-5" />
                  <span>{t('nav.adminTools', 'Admin tools')}</span>
                </div>
                {adminToolsOpen ? (
                  <ChevronDown className="h-4 w-4" />
                ) : (
                  <ChevronRight className="h-4 w-4" />
                )}
              </button>

              {/* Admin Tools Submenu */}
              {adminToolsOpen && (
                <div className="ml-4 mt-1 space-y-1">
                  {adminTools.map((tool) => (
                    <NavLink
                      key={tool.to}
                      to={tool.to}
                      onClick={onClose}
                      className={({ isActive }) =>
                        cn(
                          'flex items-center justify-between space-x-3 px-4 py-2 rounded-md text-sm font-medium transition-colors',
                          isActive
                            ? 'bg-primary text-primary-foreground'
                            : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                        )
                      }
                    >
                      <div className="flex items-center space-x-3 min-w-0">
                        <tool.icon className="h-4 w-4 shrink-0" />
                        <span className="truncate">{tool.label}</span>
                      </div>
                    </NavLink>
                  ))}
                </div>
              )}
            </div>
          )}
        </nav>

        {/* Bottom section */}
        <div className="shrink-0 bg-card">
          <InstallAppButton />
          <LastUpdate />
        </div>
      </aside>
    </>
  );
};

