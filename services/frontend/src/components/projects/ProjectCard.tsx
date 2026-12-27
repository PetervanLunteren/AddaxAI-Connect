/**
 * Project Card Component
 *
 * Displays a project with image, name, description, and user's role.
 * Shows three-dot menu for project admins/server admins to edit/delete.
 * Clicking the card navigates to the dashboard with the project selected.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { useNavigate } from 'react-router-dom';
import {
  Bird, Edit, Eye, MoreVertical, Panda, PawPrint, Rabbit, Rat, Shield, Squirrel, Trash2, Users,
} from 'lucide-react';
import { Card, CardContent } from '../ui/Card';
import { Button } from '../ui/Button';
import { AuthenticatedImage } from '../AuthenticatedImage';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../ui/DropdownMenu';
import { EditProjectModal } from './EditProjectModal';
import { DeleteProjectModal } from './DeleteProjectModal';
import type { ProjectWithRole } from '../../api/types';

interface ProjectCardProps {
  project: ProjectWithRole;
  canManage: boolean;
}

// Shown for a project without an image. Picked by the project's id, which never
// changes, so a project keeps its icon as long as this list stays the same.
const PLACEHOLDER_ICONS = [Bird, Rabbit, Squirrel, PawPrint, Panda, Rat];

/** The name of a role. The registration page shows it too. */
export const roleName = (role: string): string => {
  switch (role) {
    case 'server-admin':
      return t('projects.role.serverAdmin', 'server admin');
    case 'project-admin':
      return t('projects.role.projectAdmin', 'project admin');
    case 'project-viewer':
      return t('projects.role.projectViewer', 'project viewer');
    default:
      return role;
  }
};

// Role badge component
const RoleBadge: React.FC<{ role: string }> = ({ role }) => {
  /* eslint-disable i18next/no-literal-string -- class names */
  const getRoleConfig = (role: string) => {
    switch (role) {
      case 'server-admin':
        return {
          icon: Shield,
          className: 'bg-primary/10 text-primary border-primary/20',
        };
      case 'project-admin':
        return {
          icon: Users,
          className: 'bg-primary-light/40 text-primary border-primary-light',
        };
      case 'project-viewer':
        return {
          icon: Eye,
          className: 'bg-muted text-foreground border-border',
        };
      default:
        return {
          icon: Shield,
          className: 'bg-muted text-foreground border-border',
        };
    }
  };
  /* eslint-enable i18next/no-literal-string */

  const config = getRoleConfig(role);
  const Icon = config.icon;

  return (
    <div className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium border ${config.className}`}>
      <Icon className="h-3 w-3" />
      <span>{roleName(role)}</span>
    </div>
  );
};

export const ProjectCard: React.FC<ProjectCardProps> = ({ project, canManage }) => {
  const { t } = useTranslation();
  // Deleting wipes every camera, site and image of the project, so the API
  // keeps it for server admins, also on projects a project admin created.
  const canDelete = project.role === 'server-admin';
  const navigate = useNavigate();
  const PlaceholderIcon = PLACEHOLDER_ICONS[project.id % PLACEHOLDER_ICONS.length];
  const [showEditModal, setShowEditModal] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);

  const handleCardClick = () => {
    // Navigate to project dashboard
    navigate(`/projects/${project.id}/dashboard`);
  };

  const handleMenuClick = (e: React.MouseEvent) => {
    e.stopPropagation(); // Prevent card click when clicking menu
  };

  return (
    <>
      <Card
        className="flex h-full flex-col cursor-pointer hover:shadow-lg transition-shadow duration-200"
        onClick={handleCardClick}
      >
        {/* Project Image */}
        <div className="relative w-full bg-muted overflow-hidden rounded-t-lg" style={{ aspectRatio: '4/3' }}>
          {project.thumbnail_url ? (
            <AuthenticatedImage
              src={project.thumbnail_url}
              alt={project.name}
              className="w-full h-full object-cover"
            />
          ) : (
            <div className="w-full h-full flex items-center justify-center bg-brand">
              <PlaceholderIcon className="h-16 w-16 text-white opacity-50" />
            </div>
          )}

          {/* Three-dot menu (project admins and server admins) */}
          {canManage && (
            <div className="absolute top-2 right-2" onClick={handleMenuClick}>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-card/90 hover:bg-card"
                  >
                    <MoreVertical className="h-4 w-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onClick={() => setShowEditModal(true)}>
                    <Edit className="h-4 w-4 mr-2" />
                    {t('projects.card.edit', 'Edit')}
                  </DropdownMenuItem>
                  {canDelete && (
                    <DropdownMenuItem
                      onClick={() => setShowDeleteModal(true)}
                      className="text-destructive focus:text-destructive"
                    >
                      <Trash2 className="h-4 w-4 mr-2" />
                      {t('common.delete', 'Delete')}
                    </DropdownMenuItem>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          )}
        </div>

        {/* Project Info */}
        {/* Two margins and not one gap: a line of text has empty space above
            and below its letters and the badge has none, so equal gaps
            between the boxes look unequal. These two look the same.
            The tiles of a row are equally high, and the badge sits at the
            bottom, so the badges line up whatever the lengths of the texts. */}
        <CardContent className="flex flex-1 flex-col p-4">
          {/* Two lines: names often differ only at their end */}
          <h3 className="font-semibold text-lg line-clamp-2" title={project.name}>{project.name}</h3>
          {project.description && (
            <p className="mt-1 text-sm text-muted-foreground line-clamp-2">
              {project.description}
            </p>
          )}
          <div className="mt-auto pt-3">
            <RoleBadge role={project.role} />
          </div>
        </CardContent>
      </Card>

      {/* Edit Modal */}
      {canManage && (
        <EditProjectModal
          project={project}
          open={showEditModal}
          onClose={() => setShowEditModal(false)}
        />
      )}

      {/* Delete Modal */}
      {canDelete && (
        <DeleteProjectModal
          project={project}
          open={showDeleteModal}
          onClose={() => setShowDeleteModal(false)}
        />
      )}
    </>
  );
};
