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
  Bird, Edit, Eye, Feather, Footprints, MoreVertical, Panda, PawPrint, Rabbit, Rat,
  Shield, Snail, Squirrel, Trash2, Turtle, Users,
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
const PLACEHOLDER_ICONS = [
  Bird, Rabbit, Squirrel, Turtle, PawPrint, Panda, Snail, Feather, Rat, Footprints,
];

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
          className: 'bg-gray-100 text-gray-700 border-gray-200',
        };
      default:
        return {
          icon: Shield,
          className: 'bg-gray-100 text-gray-700 border-gray-200',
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
        className="cursor-pointer hover:shadow-lg transition-shadow duration-200"
        onClick={handleCardClick}
      >
        {/* Project Image */}
        <div className="relative w-full bg-gray-200 overflow-hidden rounded-t-lg" style={{ aspectRatio: '4/3' }}>
          {project.thumbnail_url ? (
            <AuthenticatedImage
              src={project.thumbnail_url}
              alt={project.name}
              className="w-full h-full object-cover"
            />
          ) : (
            <div className="w-full h-full flex items-center justify-center bg-primary">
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
                    className="h-8 w-8 bg-white/90 hover:bg-white"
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
        <CardContent className="p-4 space-y-2">
          <h3 className="font-semibold text-lg line-clamp-1">{project.name}</h3>
          {project.description && (
            <p className="text-sm text-muted-foreground line-clamp-2">
              {project.description}
            </p>
          )}
          <RoleBadge role={project.role} />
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
