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

const ROLE_ICONS: Record<string, typeof Shield> = {
  'server-admin': Shield,
  'project-admin': Users,
  'project-viewer': Eye,
};

/** Your role in the project, on its image: an icon the size of the menu
 *  button in the other corner, with the name of the role beside it when you
 *  hover over it. A screen without hover, such as a phone, always shows the
 *  name, because the icons do not explain themselves. The name is hidden
 *  from the eye only, so a screen reader always reads it. */
const RoleBadge: React.FC<{ role: string }> = ({ role }) => {
  const Icon = ROLE_ICONS[role] ?? Shield;
  return (
    <div className="group/role absolute top-2 left-2 inline-flex h-8 min-w-8 items-center justify-center gap-1 rounded-md bg-card/90 px-2 text-xs font-medium">
      <Icon className="h-4 w-4" />
      <span className="[@media(hover:hover)]:sr-only [@media(hover:hover)]:group-hover/role:not-sr-only">
        {roleName(role)}
      </span>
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

          <RoleBadge role={project.role} />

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
        <CardContent className="p-4">
          {/* Two lines: names often differ only at their end */}
          <h3 className="font-semibold text-lg line-clamp-2" title={project.name}>{project.name}</h3>
          {project.description && (
            <p className="mt-1 text-sm text-muted-foreground line-clamp-2">
              {project.description}
            </p>
          )}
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
