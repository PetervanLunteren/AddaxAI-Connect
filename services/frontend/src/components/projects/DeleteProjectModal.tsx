/**
 * Delete Project Modal
 *
 * Danger zone UI for project deletion with cascade warning.
 * Requires exact project name match to confirm deletion.
 * Shows deletion counts after completion.
 */
import React, { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Loader2, AlertTriangle, Trash2, CheckCircle } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/Dialog';
import { Button } from '../ui/Button';
import { ConfirmWordField } from '../ui/ConfirmWordField';
import { apiErrorMessage } from '../../api/client';
import { projectsApi } from '../../api/projects';
import { formatNumber } from '../../utils/numbers';
import { DeleteImpactList } from '../DeleteImpactList';
import type { Project, ProjectDeleteResponse } from '../../api/types';

interface DeleteProjectModalProps {
  project: Project;
  open: boolean;
  onClose: () => void;
}

export const DeleteProjectModal: React.FC<DeleteProjectModalProps> = ({ project, open, onClose }) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [confirmName, setConfirmName] = useState('');
  const [deleteResult, setDeleteResult] = useState<ProjectDeleteResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // What the delete would destroy, per camera. Same component and same
  // backend helper as the camera delete, so the two dialogs agree.
  const {
    data: impact,
    isLoading: impactLoading,
    error: impactError,
  } = useQuery({
    queryKey: ['project-delete-preview', project.id],
    queryFn: () => projectsApi.deletePreview(project.id),
    enabled: open,
    staleTime: 0,
  });

  // Reset state when modal opens/closes
  useEffect(() => {
    if (open) {
      setConfirmName('');
      setDeleteResult(null);
      setError(null);
    }
  }, [open]);

  const deleteMutation = useMutation({
    mutationFn: () => projectsApi.delete(project.id, confirmName),
    onSuccess: (result) => {
      setDeleteResult(result);
      queryClient.invalidateQueries({ queryKey: ['user-projects'] });
      // Navigate to projects page after short delay to show results
      setTimeout(() => {
        handleClose();
        navigate('/projects');
      }, 3000);
    },
    onError: (error: any) => {
      setError(apiErrorMessage(error));
    },
  });

  const handleClose = () => {
    if (!deleteMutation.isPending) {
      setConfirmName('');
      setDeleteResult(null);
      setError(null);
      onClose();
    }
  };

  // Fail closed. Nobody confirms a delete whose size we could not read.
  const canDelete =
    confirmName === project.name && !impactLoading && !impactError && impact != null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (canDelete) deleteMutation.mutate();
  };

  // Show success results
  if (deleteResult) {
    return (
      <Dialog open={open} onOpenChange={handleClose}>
        <DialogContent onClose={handleClose}>
          <DialogHeader>
            <div className="flex items-center gap-2 text-success-ink">
              <CheckCircle className="h-5 w-5" />
              <DialogTitle>{t('projects.deleted.title', 'Project deleted successfully')}</DialogTitle>
            </div>
            <DialogDescription>
              {t('projects.deleted.description', 'The project and all associated data have been permanently removed.')}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3 py-4">
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="p-3 bg-gray-50 rounded-md">
                <p className="text-muted-foreground">{t('projects.deleted.cameras', 'Cameras')}</p>
                <p className="text-2xl font-bold">{formatNumber(deleteResult.deleted_cameras)}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-md">
                <p className="text-muted-foreground">{t('projects.deleted.images', 'Images')}</p>
                <p className="text-2xl font-bold">{formatNumber(deleteResult.deleted_images)}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-md">
                <p className="text-muted-foreground">{t('projects.deleted.detections', 'Detections')}</p>
                <p className="text-2xl font-bold">{formatNumber(deleteResult.deleted_detections)}</p>
              </div>
              <div className="p-3 bg-gray-50 rounded-md">
                <p className="text-muted-foreground">{t('projects.deleted.classifications', 'Classifications')}</p>
                <p className="text-2xl font-bold">{formatNumber(deleteResult.deleted_classifications)}</p>
              </div>
            </div>
          </div>

          <DialogFooter>
            <Button onClick={handleClose}>{t('common.close', 'Close')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent onClose={handleClose}>
        <DialogHeader>
          <div className="flex items-center gap-2 text-destructive">
            <AlertTriangle className="h-5 w-5" />
            <DialogTitle>{t('projects.delete.title', 'Delete project')}</DialogTitle>
          </div>
          <DialogDescription>
            {t('projects.delete.description', 'This action cannot be undone. This will permanently delete the project and all associated data.')}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit}>
          <DeleteImpactList
            items={impact}
            isLoading={impactLoading}
            error={impactError ? (impactError as Error).message : null}
          />

          <ConfirmWordField
            word={project.name}
            value={confirmName}
            onChange={setConfirmName}
            disabled={deleteMutation.isPending}
          />

          {/* Error Message */}
          {error && (
            <div className="mt-4 p-3 bg-destructive/10 text-destructive text-sm rounded-md">
              {error}
            </div>
          )}

          <DialogFooter className="mt-6">
            <Button
              type="button"
              variant="outline"
              onClick={handleClose}
              disabled={deleteMutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              type="submit"
              variant="destructive"
              disabled={!canDelete || deleteMutation.isPending}
            >
              {deleteMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('projects.delete.busy', 'Deleting...')}
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4 mr-2" />
                  {t('projects.delete.title', 'Delete project')}
                </>
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};
