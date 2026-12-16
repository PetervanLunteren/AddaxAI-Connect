/**
 * Scheduled species reports manager (slideout).
 *
 * Opens from the Notifications page. Lists the current user's own
 * species report rules for the project. Rules are private, the creator
 * is the only recipient, email only. The form is deliberately tiny, pick
 * species and a rhythm, everything else is fixed report content.
 */
import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Edit2, Loader2, Plus, Trash2 } from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription, SheetBody } from './ui/Sheet';
import { Button } from './ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { MultiSelect, type Option } from './ui/MultiSelect';
import { useToast } from './ui/Toaster';
import { apiErrorMessage } from '../api/client';
import { normalizeLabel } from '../utils/labels';
import {
  scheduledReportsApi,
  type ReportFrequency,
  type SpeciesReportRule,
  type SpeciesReportPayload,
} from '../api/scheduledReports';
import { Select } from './ui/Select';

interface SpeciesReportsSheetProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  speciesOptions: Option[];
}

type DialogMode =
  | { kind: 'closed' }
  | { kind: 'add' }
  | { kind: 'edit'; rule: SpeciesReportRule };

const FREQUENCY_SUMMARIES: Record<ReportFrequency, string> = {
  weekly: t('speciesReports.summary.weekly', 'Weekly, covering the previous week'),
  monthly: t('speciesReports.summary.monthly', 'Monthly, covering the previous month'),
  quarterly: t('speciesReports.summary.quarterly', 'Quarterly, covering the previous quarter'),
};

const ruleTitle = (rule: SpeciesReportRule): string =>
  rule.species.map(normalizeLabel).join(', ');

export const SpeciesReportsSheet: React.FC<SpeciesReportsSheetProps> = ({
  open, onClose, projectId, speciesOptions,
}) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  const { data: rules } = useQuery({
    queryKey: ['species-report-rules', projectId],
    queryFn: () => scheduledReportsApi.list(projectId),
    enabled: open && projectId > 0,
  });

  const [dialog, setDialog] = useState<DialogMode>({ kind: 'closed' });
  const [ruleToDelete, setRuleToDelete] = useState<SpeciesReportRule | null>(null);

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ['species-report-rules', projectId] });

  const createMutation = useMutation({
    mutationFn: (payload: SpeciesReportPayload) => scheduledReportsApi.create(projectId, payload),
    onSuccess: () => {
      invalidate();
      setDialog({ kind: 'closed' });
      toast.success(t('speciesReports.toast.created', 'Species report created'));
    },
    onError: (error: any) => {
      toast.error(t('speciesReports.toast.createFailed', 'Failed to create species report, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: SpeciesReportPayload }) =>
      scheduledReportsApi.update(projectId, id, payload),
    onSuccess: () => {
      invalidate();
      setDialog({ kind: 'closed' });
      toast.success(t('speciesReports.toast.updated', 'Species report updated'));
    },
    onError: (error: any) => {
      toast.error(t('speciesReports.toast.updateFailed', 'Failed to update species report, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: number; isActive: boolean }) =>
      scheduledReportsApi.update(projectId, id, { is_active: isActive }),
    onSuccess: () => invalidate(),
    onError: (error: any) => {
      toast.error(t('speciesReports.toast.updateFailed', 'Failed to update species report, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => scheduledReportsApi.remove(projectId, id),
    onSuccess: () => {
      invalidate();
      setRuleToDelete(null);
      toast.success(t('speciesReports.toast.deleted', 'Species report deleted'));
    },
    onError: (error: any) => {
      toast.error(t('speciesReports.toast.deleteFailed', 'Failed to delete species report, {{reason}}', { reason: apiErrorMessage(error) }));
      setRuleToDelete(null);
    },
  });

  return (
    <>
      {/* While the edit or delete dialog is open, Escape and backdrop
          clicks target the dialog, not the sheet behind it */}
      <Sheet
        open={open}
        onOpenChange={(o) => {
          if (!o && dialog.kind === 'closed' && ruleToDelete === null) onClose();
        }}
      >
        <SheetContent>
          <SheetHeader>
            <SheetTitle>{t('speciesReports.sheet.title', 'Species reports')}</SheetTitle>
            <SheetDescription>
              {t('speciesReports.sheet.description', 'Get an email with the numbers for your selected species at the end of every week, month, or quarter. The report shows the total with the change since the previous period and a per-site table with counts, trap nights, and detections per 100 trap nights. Only you receive your reports.')}
            </SheetDescription>
          </SheetHeader>
          <SheetBody>
            <div className="flex justify-end mb-3">
              <Button size="sm" onClick={() => setDialog({ kind: 'add' })}>
                <Plus className="h-4 w-4 mr-1.5" />
                {t('speciesReports.sheet.add', 'Add report')}
              </Button>
            </div>

            {(rules || []).length > 0 ? (
              <ul className="divide-y border rounded-md">
                {(rules || []).map((rule) => (
                  <li key={rule.id} className="p-3 flex items-center gap-2">
                    <button
                      type="button"
                      role="switch"
                      aria-checked={rule.is_active}
                      onClick={() => toggleMutation.mutate({ id: rule.id, isActive: !rule.is_active })}
                      disabled={toggleMutation.isPending}
                      className={`relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full transition-colors ${
                        rule.is_active ? 'bg-[#0f6064]' : 'bg-gray-300'
                      }`}
                      aria-label={rule.is_active ? t('speciesReports.sheet.pause', 'Pause report') : t('speciesReports.sheet.resume', 'Resume report')}
                    >
                      <span
                        className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                          rule.is_active ? 'translate-x-[1.15rem]' : 'translate-x-1'
                        }`}
                      />
                    </button>
                    <div className={`flex-1 min-w-0 ${rule.is_active ? '' : 'opacity-50'}`}>
                      <p className="text-sm font-medium">{ruleTitle(rule)}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {FREQUENCY_SUMMARIES[rule.frequency]}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setDialog({ kind: 'edit', rule })}
                      className="text-muted-foreground"
                      aria-label={t('speciesReports.sheet.edit', 'Edit report')}
                    >
                      <Edit2 className="h-4 w-4" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setRuleToDelete(rule)}
                      className="text-muted-foreground"
                      aria-label={t('speciesReports.sheet.delete', 'Delete report')}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">{t('speciesReports.sheet.empty', 'No species reports yet.')}</p>
            )}
          </SheetBody>
        </SheetContent>
      </Sheet>

      {(dialog.kind === 'add' || dialog.kind === 'edit') && (
        <SpeciesReportEditDialog
          mode={dialog}
          speciesOptions={speciesOptions}
          isPending={dialog.kind === 'add' ? createMutation.isPending : updateMutation.isPending}
          onClose={() => setDialog({ kind: 'closed' })}
          onConfirm={(payload) => {
            if (dialog.kind === 'add') {
              createMutation.mutate(payload);
            } else {
              updateMutation.mutate({ id: dialog.rule.id, payload });
            }
          }}
        />
      )}

      <ConfirmDialog
        open={ruleToDelete !== null}
        onClose={() => setRuleToDelete(null)}
        onConfirm={() => {
          if (ruleToDelete) deleteMutation.mutate(ruleToDelete.id);
        }}
        title={t('speciesReports.delete.title', 'Delete this species report?')}
        body={
          ruleToDelete
            ? t('speciesReports.delete.body', 'The report for {{species}} will stop arriving.', { species: ruleTitle(ruleToDelete) })
            : ''
        }
        confirmLabel={t('speciesReports.sheet.delete', 'Delete report')}
        cancelLabel={t('speciesReports.delete.keep', 'Keep it')}
        variant="destructive"
        isPending={deleteMutation.isPending}
      />
    </>
  );
};

interface SpeciesReportEditDialogProps {
  mode: { kind: 'add' } | { kind: 'edit'; rule: SpeciesReportRule };
  speciesOptions: Option[];
  isPending: boolean;
  onClose: () => void;
  onConfirm: (payload: SpeciesReportPayload) => void;
}

const FREQUENCY_CHOICES: { value: ReportFrequency; label: string; hint: string }[] = [
  { value: 'weekly', label: t('speciesReports.frequency.weekly', 'Weekly'), hint: t('speciesReports.hint.weekly', 'Sent every Monday, covering the previous week') },
  { value: 'monthly', label: t('speciesReports.frequency.monthly', 'Monthly'), hint: t('speciesReports.hint.monthly', 'Sent on the first of the month, covering the previous month') },
  { value: 'quarterly', label: t('speciesReports.frequency.quarterly', 'Quarterly'), hint: t('speciesReports.hint.quarterly', 'Sent on 1 January, April, July, and October, covering the previous quarter') },
];

const SpeciesReportEditDialog: React.FC<SpeciesReportEditDialogProps> = ({
  mode, speciesOptions, isPending, onClose, onConfirm,
}) => {
  const { t } = useTranslation();
  const isEdit = mode.kind === 'edit';
  const initial = isEdit ? mode.rule : null;

  const speciesById = useMemo(
    () => new Map(speciesOptions.map((opt) => [opt.value as string, opt])),
    [speciesOptions],
  );

  const [selectedSpecies, setSelectedSpecies] = useState<Option[]>(
    (initial?.species ?? [])
      .map((s) => speciesById.get(s) ?? { label: normalizeLabel(s), value: s })
  );
  const [frequency, setFrequency] = useState<ReportFrequency>(initial?.frequency ?? 'monthly');

  const canConfirm = selectedSpecies.length > 0;
  const frequencyHint = FREQUENCY_CHOICES.find((c) => c.value === frequency)?.hint ?? '';

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{isEdit ? t('speciesReports.dialog.editTitle', 'Edit species report') : t('speciesReports.dialog.addTitle', 'Add a species report')}</DialogTitle>
          <DialogDescription>
            {t('speciesReports.dialog.description', 'One email per period with the numbers for your selected species.')}
          </DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-3">
          <div>
            <label className="text-xs text-muted-foreground">{t('images.filter.labels', 'Labels')}</label>
            <MultiSelect
              options={speciesOptions}
              value={selectedSpecies}
              onChange={setSelectedSpecies}
              placeholder={t('speciesReports.dialog.selectLabels', 'Select labels')}
            />
            <p className="text-xs text-muted-foreground mt-1">
              {t('speciesReports.dialog.labelsHint', 'At least one label is required. Several labels share one email.')}
            </p>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{t('speciesReports.dialog.rhythm', 'Rhythm')}</label>
            <Select
              wrapperClassName="mt-1"
              value={frequency}
              onChange={(e) => setFrequency(e.target.value as ReportFrequency)}
            >
              {FREQUENCY_CHOICES.map((choice) => (
                <option key={choice.value} value={choice.value}>{choice.label}</option>
              ))}
            </Select>
            <p className="text-xs text-muted-foreground mt-1">{frequencyHint}</p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>
            {t('common.cancel', 'Cancel')}
          </Button>
          <Button
            onClick={() =>
              onConfirm({
                species: selectedSpecies.map((opt) => String(opt.value)),
                frequency,
              })
            }
            disabled={isPending || !canConfirm}
          >
            {isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {isEdit ? t('common.saveChanges', 'Save changes') : t('speciesReports.dialog.create', 'Create report')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
