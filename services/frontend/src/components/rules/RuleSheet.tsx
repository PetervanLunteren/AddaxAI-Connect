/**
 * The slideout that lists the rules of one kind (detection alerts, camera
 * alerts, theft watch, species reports), with add, edit, pause and delete.
 *
 * One component, so a change to how rules are listed is made once. A sheet
 * of one kind passes its texts, the two lines of a row and its edit dialog.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Edit2, Plus, Trash2 } from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription, SheetBody } from '../ui/Sheet';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Switch } from '../ui/Switch';
import { useToast } from '../ui/Toaster';
import { apiErrorMessage } from '../../api/client';

interface Rule {
  id: number;
  is_active: boolean;
}

/** The four calls every rule API module has. */
export interface RuleApi<R extends Rule, Payload> {
  list: (projectId: number, channel?: string) => Promise<R[]>;
  create: (projectId: number, payload: Payload) => Promise<unknown>;
  update: (projectId: number, id: number, payload: Payload | { is_active: boolean }) => Promise<unknown>;
  remove: (projectId: number, id: number) => Promise<unknown>;
}

export type RuleDialogMode<R> = { kind: 'add' } | { kind: 'edit'; rule: R };

export interface RuleDialogProps<R, Payload> {
  mode: RuleDialogMode<R>;
  isPending: boolean;
  onClose: () => void;
  onConfirm: (payload: Payload) => void;
}

/** Whole sentences, so every language can order its words its own way. */
export interface RuleSheetTexts<R> {
  title: React.ReactNode;
  description: string;
  empty: string;
  created: string;
  updated: string;
  deleted: string;
  createFailed: (reason: string) => string;
  updateFailed: (reason: string) => string;
  deleteFailed: (reason: string) => string;
  deleteTitle: string;
  deleteBody: (rule: R) => string;
  // The words for one rule. Left out, they are the ones of an alert rule.
  add?: string;
  edit?: string;
  remove?: string;
  pause?: string;
  resume?: string;
  keep?: string;
}

interface RuleSheetProps<R extends Rule, Payload> {
  open: boolean;
  onClose: () => void;
  projectId: number;
  // Set to list the project's rules on one integration channel
  channel?: string;
  // The list's query key. Its first part with the project id is what a
  // change invalidates, so every list of this kind refreshes.
  queryKey: QueryKey;
  api: RuleApi<R, Payload>;
  texts: RuleSheetTexts<R>;
  rowTitle: (rule: R) => string;
  rowSummary: (rule: R) => string;
  renderDialog: (props: RuleDialogProps<R, Payload>) => React.ReactNode;
}

export function RuleSheet<R extends Rule, Payload>({
  open, onClose, projectId, channel, queryKey, api, texts, rowTitle, rowSummary, renderDialog,
}: RuleSheetProps<R, Payload>) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  const { data: rules = [] } = useQuery({
    queryKey,
    queryFn: () => api.list(projectId, channel),
    enabled: open && projectId > 0,
  });

  const [dialog, setDialog] = useState<RuleDialogMode<R> | null>(null);
  const [ruleToDelete, setRuleToDelete] = useState<R | null>(null);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: [queryKey[0], projectId] });

  const createMutation = useMutation({
    mutationFn: (payload: Payload) => api.create(projectId, payload),
    onSuccess: () => {
      invalidate();
      setDialog(null);
      toast.success(texts.created);
    },
    onError: (error) => toast.error(texts.createFailed(apiErrorMessage(error))),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: Payload }) => api.update(projectId, id, payload),
    onSuccess: () => {
      invalidate();
      setDialog(null);
      toast.success(texts.updated);
    },
    onError: (error) => toast.error(texts.updateFailed(apiErrorMessage(error))),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: number; isActive: boolean }) =>
      api.update(projectId, id, { is_active: isActive }),
    onSuccess: () => invalidate(),
    onError: (error) => toast.error(texts.updateFailed(apiErrorMessage(error))),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => api.remove(projectId, id),
    onSuccess: () => {
      invalidate();
      setRuleToDelete(null);
      toast.success(texts.deleted);
    },
    onError: (error) => {
      toast.error(texts.deleteFailed(apiErrorMessage(error)));
      setRuleToDelete(null);
    },
  });

  const editLabel = texts.edit ?? t('notifications.rule.edit', 'Edit rule');
  const removeLabel = texts.remove ?? t('notifications.rule.delete', 'Delete rule');

  return (
    <>
      {/* While the edit or delete dialog is open, Escape and backdrop
          clicks target the dialog, not the sheet behind it */}
      <Sheet
        open={open}
        onOpenChange={(o) => {
          if (!o && dialog === null && ruleToDelete === null) onClose();
        }}
      >
        <SheetContent>
          <SheetHeader>
            <SheetTitle>{texts.title}</SheetTitle>
            <SheetDescription>{texts.description}</SheetDescription>
          </SheetHeader>
          <SheetBody>
            <div className="flex justify-end mb-3">
              <Button size="sm" onClick={() => setDialog({ kind: 'add' })}>
                <Plus className="h-4 w-4 mr-1.5" />
                {texts.add ?? t('notifications.rule.add', 'Add rule')}
              </Button>
            </div>

            {rules.length > 0 ? (
              <ul className="divide-y border rounded-md">
                {rules.map((rule) => (
                  <li key={rule.id} className="p-3 flex items-center gap-2">
                    <Switch
                      id={`${String(queryKey[0])}-${rule.id}`}
                      checked={rule.is_active}
                      onChange={(isActive) => toggleMutation.mutate({ id: rule.id, isActive })}
                      // Only the row that is saving, so a quick second click
                      // cannot send the old state back
                      disabled={toggleMutation.isPending && toggleMutation.variables?.id === rule.id}
                      aria-label={rule.is_active
                        ? texts.pause ?? t('notifications.rule.pause', 'Pause rule')
                        : texts.resume ?? t('notifications.rule.resume', 'Resume rule')}
                    />
                    <div className={`flex-1 min-w-0 ${rule.is_active ? '' : 'opacity-50'}`}>
                      <p className="text-sm font-medium">{rowTitle(rule)}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{rowSummary(rule)}</p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setDialog({ kind: 'edit', rule })}
                      className="text-muted-foreground"
                      aria-label={editLabel}
                    >
                      <Edit2 className="h-4 w-4" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setRuleToDelete(rule)}
                      className="text-muted-foreground"
                      aria-label={removeLabel}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">{texts.empty}</p>
            )}
          </SheetBody>
        </SheetContent>
      </Sheet>

      {dialog !== null && renderDialog({
        mode: dialog,
        isPending: dialog.kind === 'add' ? createMutation.isPending : updateMutation.isPending,
        onClose: () => setDialog(null),
        onConfirm: (payload) => {
          if (dialog.kind === 'add') {
            createMutation.mutate(payload);
          } else {
            updateMutation.mutate({ id: dialog.rule.id, payload });
          }
        },
      })}

      <ConfirmDialog
        open={ruleToDelete !== null}
        onClose={() => setRuleToDelete(null)}
        onConfirm={() => {
          if (ruleToDelete) deleteMutation.mutate(ruleToDelete.id);
        }}
        title={texts.deleteTitle}
        body={ruleToDelete ? texts.deleteBody(ruleToDelete) : ''}
        confirmLabel={removeLabel}
        cancelLabel={texts.keep ?? t('notifications.rule.keep', 'Keep it')}
        variant="destructive"
        isPending={deleteMutation.isPending}
      />
    </>
  );
}
