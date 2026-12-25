/**
 * Delete Cameras Modal
 *
 * One dialog for taking cameras out of a project, two ways. Retire keeps
 * everything the camera recorded and only frees its Camera ID, so the same
 * device can be registered in another project; delete removes it all.
 * Retire comes first and is preselected, same reasoning as the Curation
 * delete: a wrong retire can still be followed by a delete, a wrong delete
 * cannot be undone. Both need the typed word. Shows counts after completion.
 * Mirrors DeleteProjectModal so the destructive flows feel identical.
 */
import React, { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, AlertTriangle, Trash2, CheckCircle, Archive } from 'lucide-react';
import { DeleteImpactList, impactTotals } from '../DeleteImpactList';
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
import { ChoiceCards, type ChoiceOption } from '../ui/ChoiceCards';
import { camerasApi, type CameraBulkDeleteResponse } from '../../api/cameras';
import { apiErrorMessage } from '../../api/client';

interface DeleteCamerasModalProps {
  cameraIds: number[];
  open: boolean;
  onClose: () => void;
  // Called after a successful delete or retire so the parent can clear its selection.
  onDeleted?: () => void;
}

type Mode = 'retire' | 'delete';

// The word names the action, so nobody types DELETE to keep their data.
const CONFIRM_WORDS: Record<Mode, string> = { retire: 'RETIRE', delete: 'DELETE' };

export const DeleteCamerasModal: React.FC<DeleteCamerasModalProps> = ({
  cameraIds,
  open,
  onClose,
  onDeleted,
}) => {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const [mode, setMode] = useState<Mode>('retire');
  const [confirmText, setConfirmText] = useState('');
  const [result, setResult] = useState<CameraBulkDeleteResponse | null>(null);
  // Snapshot of the preview at submit time. The parent clears its selection
  // on success, which empties cameraIds and with it the preview query, so
  // the success screen cannot read the kept counts from `impact` any more.
  const [keptImages, setKeptImages] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const count = cameraIds.length;

  // What the cameras hold. Fetched while the dialog is open so the user sees
  // real numbers before typing anything. Until it lands the button stays
  // disabled: if we cannot say what goes, we do not let it go.
  const {
    data: impact,
    isLoading: impactLoading,
    error: impactError,
  } = useQuery({
    queryKey: ['camera-delete-preview', cameraIds],
    queryFn: () => camerasApi.deletePreview(cameraIds),
    // Not once the action is done: the cameras may be gone by then.
    enabled: open && cameraIds.length > 0 && result == null,
    staleTime: 0,
  });

  // Reset state when modal opens/closes
  useEffect(() => {
    if (open) {
      setMode('retire');
      setConfirmText('');
      setResult(null);
      setError(null);
    }
  }, [open]);

  const mutation = useMutation({
    mutationFn: () => camerasApi.bulkDelete(cameraIds, mode === 'retire'),
    onSuccess: (response) => {
      setResult(response);
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      queryClient.invalidateQueries({ queryKey: ['camera-tags'] });
      queryClient.invalidateQueries({ queryKey: ['service-tasks'] });
      onDeleted?.();
    },
    onError: (err) => {
      const reason = apiErrorMessage(err);
      setError(
        mode === 'retire'
          ? t('cameras.retire.failed', 'Failed to retire cameras, {{reason}}', { reason })
          : t('cameras.delete.failed', 'Failed to delete cameras, {{reason}}', { reason }),
      );
    },
  });

  const handleClose = () => {
    if (!mutation.isPending) {
      setConfirmText('');
      setResult(null);
      setError(null);
      onClose();
    }
  };

  const switchMode = (next: Mode) => {
    setMode(next);
    // The word changes with the mode, so a half-typed word never carries over.
    setConfirmText('');
  };

  // Fail closed. Nobody confirms an action whose size we could not read.
  const canSubmit =
    confirmText === CONFIRM_WORDS[mode] && !impactLoading && !impactError && impact != null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setKeptImages(impactTotals(impact).images);
    mutation.mutate();
  };

  if (result) {
    const retired = result.retired_cameras > 0;
    // From the answer, not from cameraIds: the parent emptied its selection.
    const done = result.retired_cameras + result.deleted_cameras;
    return (
      <Dialog open={open} onOpenChange={handleClose}>
        <DialogContent onClose={handleClose}>
          <DialogHeader>
            <div className="flex items-center gap-2 text-success-ink">
              <CheckCircle className="h-5 w-5" />
              <DialogTitle>
                {retired
                  ? t('cameras.retire.doneTitle', {
                      count: done,
                      defaultValue_one: 'Camera retired',
                      defaultValue_other: 'Cameras retired',
                    })
                  : t('cameras.delete.doneTitle', {
                      count: done,
                      defaultValue_one: 'Camera deleted',
                      defaultValue_other: 'Cameras deleted',
                    })}
              </DialogTitle>
            </div>
            <DialogDescription>
              {retired
                ? t('cameras.retire.doneBody', {
                    count: done,
                    defaultValue_one: 'The camera stays in the project as retired, with everything it recorded. Its Camera ID is free to register again.',
                    defaultValue_other: 'The cameras stay in the project as retired, with everything they recorded. Their Camera IDs are free to register again.',
                  })
                : t('cameras.delete.doneBody', {
                    count: done,
                    defaultValue_one: 'The camera and all associated data have been permanently removed.',
                    defaultValue_other: 'The cameras and all associated data have been permanently removed.',
                  })}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3 py-4">
            {retired ? (
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.retire.camerasRetired', 'Cameras retired')}</p>
                  <p className="text-2xl font-bold">{result.retired_cameras}</p>
                </div>
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.retire.imagesKept', 'Images kept')}</p>
                  <p className="text-2xl font-bold">{keptImages}</p>
                </div>
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.retire.tasksRemoved', 'Open service tasks removed')}</p>
                  <p className="text-2xl font-bold">{result.deleted_tasks}</p>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.delete.cameras', 'Cameras')}</p>
                  <p className="text-2xl font-bold">{result.deleted_cameras}</p>
                </div>
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.delete.images', 'Images')}</p>
                  <p className="text-2xl font-bold">{result.deleted_images}</p>
                </div>
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.delete.detections', 'Detections')}</p>
                  <p className="text-2xl font-bold">{result.deleted_detections}</p>
                </div>
                <div className="p-3 bg-gray-50 rounded-md">
                  <p className="text-muted-foreground">{t('cameras.delete.classifications', 'Classifications')}</p>
                  <p className="text-2xl font-bold">{result.deleted_classifications}</p>
                </div>
              </div>
            )}
          </div>

          <DialogFooter>
            <Button onClick={handleClose}>{t('common.close', 'Close')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  const options: ChoiceOption<Mode>[] = [
    {
      value: 'retire',
      title: t('cameras.retire.option', {
        count,
        defaultValue_one: 'Retire the camera, keep the data',
        defaultValue_other: 'Retire the cameras, keep the data',
      }),
      detail: t('cameras.retire.optionHelp', {
        count,
        defaultValue_one: 'For a camera that is stolen, lost, broken or moving to another project. It stays in the project as retired and no longer counts as inactive. Photos, labels, placements, health and service history stay. The Camera ID is free to register again.',
        defaultValue_other: 'For cameras that are stolen, lost, broken or moving to another project. They stay in the project as retired and no longer count as inactive. Photos, labels, placements, health and service history stay. The Camera ID is free to register again.',
      }),
    },
    {
      value: 'delete',
      title: t('cameras.delete.option', {
        count,
        defaultValue_one: 'Delete the camera and all its data',
        defaultValue_other: 'Delete the cameras and all their data',
      }),
      detail: t('cameras.delete.optionHelp', {
        count,
        defaultValue_one: 'Everything the camera recorded disappears, including the stored photo files. This cannot be undone.',
        defaultValue_other: 'Everything the cameras recorded disappears, including the stored photo files. This cannot be undone.',
      }),
    },
  ];

  // The title and the button say the same.
  const actionLabel = mode === 'delete'
    ? t('cameras.delete.submit', {
        count,
        defaultValue_one: 'Delete camera',
        defaultValue_other: 'Delete cameras',
      })
    : t('cameras.retire.submit', {
        count,
        defaultValue_one: 'Retire camera',
        defaultValue_other: 'Retire cameras',
      });

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent onClose={handleClose}>
        <DialogHeader>
          <div className={`flex items-center gap-2 ${mode === 'delete' ? 'text-destructive' : ''}`}>
            {mode === 'delete' ? <AlertTriangle className="h-5 w-5" /> : <Archive className="h-5 w-5" />}
            <DialogTitle>{actionLabel}</DialogTitle>
          </div>
          <DialogDescription>
            {t('cameras.delete.choose', {
              count,
              defaultValue_one: 'Choose what happens to the selected camera.',
              defaultValue_other: 'Choose what happens to the selected cameras.',
            })}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit}>
          <ChoiceCards
            name="camera-delete-mode"
            ariaLabel={t('cameras.delete.whatToDo', 'What to do')}
            value={mode}
            onChange={switchMode}
            disabled={mutation.isPending}
            options={options}
          />

          {/* What the cameras hold. Red only when it is about to go. */}
          <DeleteImpactList
            items={impact}
            isLoading={impactLoading}
            error={impactError ? (impactError as Error).message : null}
            mode={mode}
          />

          <ConfirmWordField
            word={CONFIRM_WORDS[mode]}
            value={confirmText}
            onChange={setConfirmText}
            disabled={mutation.isPending}
          />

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
              disabled={mutation.isPending}
            >
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              type="submit"
              variant={mode === 'delete' ? 'destructive' : 'default'}
              disabled={!canSubmit || mutation.isPending}
            >
              {mutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {mode === 'delete' ? t('cameras.delete.deleting', 'Deleting...') : t('cameras.retire.retiring', 'Retiring...')}
                </>
              ) : (
                <>
                  {mode === 'delete' ? <Trash2 className="h-4 w-4 mr-2" /> : <Archive className="h-4 w-4 mr-2" />}
                  {actionLabel}
                </>
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};
