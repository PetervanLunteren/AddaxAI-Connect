/**
 * Projects Page
 *
 * Shows all projects as cards with user's role in each.
 * Server admins see all projects, regular users see their assigned projects.
 * Server admins and project admins can manage their projects.
 */
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, Plus } from 'lucide-react';
import { adminApi } from '../api/admin';
import { useProject } from '../contexts/ProjectContext';
import { Card, CardContent } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { ProjectCard } from '../components/projects/ProjectCard';
import { CreateProjectModal } from '../components/projects/CreateProjectModal';
import { ServerPageLayout } from '../components/layout/ServerPageLayout';

export const ProjectsPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const { projects, loading, isServerAdmin } = useProject();
  const [showCreateModal, setShowCreateModal] = useState(false);

  // Anyone already trusted to manage a project may start a new one and
  // becomes its admin. Mirrors require_any_project_admin on the API.
  const canCreateProject =
    isServerAdmin || (projects ?? []).some((p) => p.role === 'project-admin');

  // Server setup status, for everyone who may create a project: it gates
  // the button on the timezone.
  const { data: setupStatus } = useQuery({
    queryKey: ['setup-status'],
    queryFn: adminApi.getSetupStatus,
    enabled: canCreateProject,
  });

  // On first-ever load for a server admin, seed the server timezone from the
  // browser so they don't have to visit the settings page just to save a value.
  // They can still change it later in Server Settings if the browser guessed wrong.
  const autoSeededTimezone = useRef(false);
  useEffect(() => {
    if (autoSeededTimezone.current) return;
    if (!isServerAdmin || !setupStatus || setupStatus.timezone) return;
    const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (!browserTz) return;
    autoSeededTimezone.current = true;
    adminApi.updateServerSettings({ timezone: browserTz })
      .then(() => {
        queryClient.invalidateQueries({ queryKey: ['setup-status'] });
        queryClient.invalidateQueries({ queryKey: ['server-settings'] });
      })
      .catch(() => {
        autoSeededTimezone.current = false;
      });
  }, [isServerAdmin, setupStatus, queryClient]);

  return (
    <ServerPageLayout
      title={t('projects.title', 'Projects')}
      description={isServerAdmin ? t('projects.subtitleAdmin', 'Manage wildlife monitoring projects') : t('projects.subtitle', 'Your assigned projects')}
      action={
        canCreateProject && (
          <Button
            size="sm"
            onClick={() => setShowCreateModal(true)}
            disabled={setupStatus && !setupStatus.ready}
            title={setupStatus && !setupStatus.ready ? t('projects.setupIncomplete', 'Server setup incomplete. A server admin sets the timezone in server settings first.') : undefined}
            className="self-start shrink-0"
          >
            <Plus className="h-4 w-4 mr-2" />
            {t('projects.add', 'Add project')}
          </Button>
        )
      }
    >

      {loading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </div>
      ) : !projects || projects.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <p className="text-muted-foreground">
              {isServerAdmin
                ? t('projects.emptyAdmin', 'No projects yet. Click "Add project" above to create your first project.')
                : t('projects.empty', 'No projects assigned. Contact an administrator.')
              }
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
          {projects.map((project) => (
            <ProjectCard
              key={project.id}
              project={project}
              canManage={project.role === 'server-admin' || project.role === 'project-admin'}
            />
          ))}
        </div>
      )}

        {/* Create Project Modal */}
        {canCreateProject && (
          <CreateProjectModal
            open={showCreateModal}
            onClose={() => setShowCreateModal(false)}
          />
        )}
    </ServerPageLayout>
  );
};
