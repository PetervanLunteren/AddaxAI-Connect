/**
 * Scheduled species reports manager (slideout).
 *
 * Opens from the Notifications page. Lists the current user's own
 * species report rules for the project. Rules are private, the creator
 * is the only recipient, email only. The form is deliberately tiny, pick
 * species and a rhythm, everything else is fixed report content.
 */
import React, { useMemo, useState } from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { MultiSelect, type Option } from './ui/MultiSelect';
import { RuleSheet, type RuleDialogProps } from './rules/RuleSheet';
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

  return (
    <RuleSheet<SpeciesReportRule, SpeciesReportPayload>
      open={open}
      onClose={onClose}
      projectId={projectId}
      queryKey={['species-report-rules', projectId]}
      api={scheduledReportsApi}
      texts={{
        title: t('speciesReports.sheet.title', 'Species reports'),
        description: t('speciesReports.sheet.description', 'Get an email with the numbers for your selected species at the end of every week, month, or quarter. The report shows the total with the change since the previous period and a per-site table with counts, trap nights, and detections per 100 trap nights. Only you receive your reports.'),
        empty: t('speciesReports.sheet.empty', 'No species reports yet.'),
        created: t('speciesReports.toast.created', 'Species report created'),
        updated: t('speciesReports.toast.updated', 'Species report updated'),
        deleted: t('speciesReports.toast.deleted', 'Species report deleted'),
        createFailed: (reason) => t('speciesReports.toast.createFailed', 'Failed to create species report, {{reason}}', { reason }),
        updateFailed: (reason) => t('speciesReports.toast.updateFailed', 'Failed to update species report, {{reason}}', { reason }),
        deleteFailed: (reason) => t('speciesReports.toast.deleteFailed', 'Failed to delete species report, {{reason}}', { reason }),
        deleteTitle: t('speciesReports.delete.title', 'Delete this species report?'),
        deleteBody: (rule) => t('speciesReports.delete.body', 'The report for {{species}} will stop arriving.', { species: ruleTitle(rule) }),
        add: t('speciesReports.sheet.add', 'Add report'),
        edit: t('speciesReports.sheet.edit', 'Edit report'),
        remove: t('speciesReports.sheet.delete', 'Delete report'),
        pause: t('speciesReports.sheet.pause', 'Pause report'),
        resume: t('speciesReports.sheet.resume', 'Resume report'),
        keep: t('speciesReports.delete.keep', 'Keep it'),
      }}
      rowTitle={ruleTitle}
      rowSummary={(rule) => FREQUENCY_SUMMARIES[rule.frequency]}
      renderDialog={(props) => <SpeciesReportEditDialog {...props} speciesOptions={speciesOptions} />}
    />
  );
};

interface SpeciesReportEditDialogProps extends RuleDialogProps<SpeciesReportRule, SpeciesReportPayload> {
  speciesOptions: Option[];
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
