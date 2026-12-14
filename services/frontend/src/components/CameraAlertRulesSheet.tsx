/**
 * Camera condition alert rules manager (slideout).
 *
 * Opens from the Notifications page. Lists the current user's own alert
 * rules for the project. Rules are private, the creator is the only
 * recipient. Supports add, edit, pause, and delete. Evaluated daily,
 * alerts fire once per incident and re-arm when a camera recovers.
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
import { channelLabel, sheetCopy, type ProjectChannel } from '../utils/channels';
import { useToast } from './ui/Toaster';
import { apiErrorMessage } from '../api/client';
import { camerasApi } from '../api/cameras';
import {
  cameraAlertRulesApi,
  type AlertRule,
  type AlertRulePayload,
  type AlertRuleType,
} from '../api/cameraAlertRules';
import { Select } from './ui/Select';

interface CameraAlertRulesSheetProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  telegramLinked: boolean;
  // Set to list and edit the project's rules on one integration channel
  // instead of your own; the dialog then locks the channel and hides the
  // picker. The header copy comes from sheetCopy.
  channel?: ProjectChannel;
}

type DialogMode =
  | { kind: 'closed' }
  | { kind: 'add' }
  | { kind: 'edit'; rule: AlertRule };

// The choices of the dialog. The threshold and its unit stand beside them.
const RULE_TYPE_LABELS: Record<AlertRuleType, string> = {
  battery_low: t('cameraAlerts.condition.batteryLow', 'Battery below'),
  sd_full: t('cameraAlerts.condition.sdFull', 'SD card above'),
  camera_silent: t('cameraAlerts.condition.silent', 'Silent for more than'),
  rejections: t('cameraAlerts.condition.rejections', 'Rejecting files, at least'),
};

// Threshold unit and bounds per rule family. Must match validate_rule_fields
// in services/api/routers/camera_alert_rules.py.
const THRESHOLD_UNIT: Record<AlertRuleType, { min: number; max: number; default: number; label: (count: number) => string }> = {
  battery_low: { min: 1, max: 99, default: 20, label: () => '%' },
  sd_full: { min: 1, max: 99, default: 90, label: () => '%' },
  camera_silent: { min: 1, max: 365, default: 7, label: (count) => t('cameraAlerts.unit.days', { count, defaultValue_one: 'day', defaultValue_other: 'days' }) },
  rejections: { min: 1, max: 999, default: 1, label: (count) => t('cameraAlerts.unit.files', { count, defaultValue_one: 'file in the last day', defaultValue_other: 'files in the last day' }) },
};

// One whole sentence per type, so every language orders the words its own way
const RULE_SENTENCES: Record<AlertRuleType, (threshold: number) => string> = {
  battery_low: (percent) => t('cameraAlerts.rule.batteryLow', 'Battery below {{percent}}%', { percent }),
  sd_full: (percent) => t('cameraAlerts.rule.sdFull', 'SD card above {{percent}}%', { percent }),
  camera_silent: (count) => t('cameraAlerts.rule.silent', { count, defaultValue_one: 'Silent for more than {{count}} day', defaultValue_other: 'Silent for more than {{count}} days' }),
  rejections: (count) => t('cameraAlerts.rule.rejections', { count, defaultValue_one: 'Rejecting files, at least {{count}} file in the last day', defaultValue_other: 'Rejecting files, at least {{count}} files in the last day' }),
};

const ruleSentence = (rule: AlertRule): string => RULE_SENTENCES[rule.rule_type](rule.threshold);

export const CameraAlertRulesSheet: React.FC<CameraAlertRulesSheetProps> = ({
  open, onClose, projectId, telegramLinked, channel,
}) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  const { data: rules } = useQuery({
    queryKey: ['camera-alert-rules', projectId, channel ?? 'own'],
    queryFn: () => cameraAlertRulesApi.list(projectId, channel),
    enabled: open && projectId > 0,
  });

  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled: open && projectId > 0,
  });

  const [dialog, setDialog] = useState<DialogMode>({ kind: 'closed' });
  const [ruleToDelete, setRuleToDelete] = useState<AlertRule | null>(null);

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ['camera-alert-rules', projectId] });

  const createMutation = useMutation({
    mutationFn: (payload: AlertRulePayload) => cameraAlertRulesApi.create(projectId, payload),
    onSuccess: () => {
      invalidate();
      setDialog({ kind: 'closed' });
      toast.success(t('cameraAlerts.toast.created', 'Alert rule created'));
    },
    onError: (error: any) => {
      toast.error(t('cameraAlerts.toast.createFailed', 'Failed to create alert rule, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: AlertRulePayload & { scope_all: boolean } }) =>
      cameraAlertRulesApi.update(projectId, id, payload),
    onSuccess: () => {
      invalidate();
      setDialog({ kind: 'closed' });
      toast.success(t('cameraAlerts.toast.updated', 'Alert rule updated'));
    },
    onError: (error: any) => {
      toast.error(t('cameraAlerts.toast.updateFailed', 'Failed to update alert rule, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: number; isActive: boolean }) =>
      cameraAlertRulesApi.update(projectId, id, { is_active: isActive }),
    onSuccess: () => invalidate(),
    onError: (error: any) => {
      toast.error(t('cameraAlerts.toast.updateFailed', 'Failed to update alert rule, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => cameraAlertRulesApi.remove(projectId, id),
    onSuccess: () => {
      invalidate();
      setRuleToDelete(null);
      toast.success(t('cameraAlerts.toast.deleted', 'Alert rule deleted'));
    },
    onError: (error: any) => {
      toast.error(t('cameraAlerts.toast.deleteFailed', 'Failed to delete alert rule, {{reason}}', { reason: apiErrorMessage(error) }));
      setRuleToDelete(null);
    },
  });

  const scopeLabel = (rule: AlertRule): string => {
    if (!rule.camera_ids) return t('images.filter.allCameras', 'All cameras');
    return t('images.filter.camerasCount', { count: rule.camera_ids.length, defaultValue_one: '{{count}} camera', defaultValue_other: '{{count}} cameras' });
  };

  const channelsLabel = (rule: AlertRule): string =>
    rule.channels
      .map(channelLabel)
      .join(' + ');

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
            <SheetTitle>
              {channel ? sheetCopy(channel, 'camera').title : t('cameraAlerts.sheet.title', 'Camera condition alerts')}
            </SheetTitle>
            <SheetDescription>
              {channel
                ? sheetCopy(channel, 'camera').description
                : t('cameraAlerts.sheet.description', 'Get a message when a camera needs attention. Rules are checked once a day, alert once per incident, and re-arm when the camera recovers. Only you receive your alerts. Battery and SD rules need cameras that send daily health reports; the silent rule counts any sign of life reaching the server, reports or live images.')}
            </SheetDescription>
          </SheetHeader>
          <SheetBody>
            <div className="flex justify-end mb-3">
              <Button size="sm" onClick={() => setDialog({ kind: 'add' })}>
                <Plus className="h-4 w-4 mr-1.5" />
                {t('notifications.rule.add', 'Add rule')}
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
                      aria-label={rule.is_active ? t('notifications.rule.pause', 'Pause rule') : t('notifications.rule.resume', 'Resume rule')}
                    >
                      <span
                        className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                          rule.is_active ? 'translate-x-[1.15rem]' : 'translate-x-1'
                        }`}
                      />
                    </button>
                    <div className={`flex-1 min-w-0 ${rule.is_active ? '' : 'opacity-50'}`}>
                      <p className="text-sm font-medium">{ruleSentence(rule)}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {scopeLabel(rule)} · {channelsLabel(rule)}
                        {rule.notified_camera_ids.length > 0 && (
                          <span> · {t('cameraAlerts.sheet.firing', { count: rule.notified_camera_ids.length, defaultValue_one: '{{count}} firing', defaultValue_other: '{{count}} firing' })}</span>
                        )}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setDialog({ kind: 'edit', rule })}
                      className="text-muted-foreground"
                      aria-label={t('notifications.rule.edit', 'Edit rule')}
                    >
                      <Edit2 className="h-4 w-4" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setRuleToDelete(rule)}
                      className="text-muted-foreground"
                      aria-label={t('notifications.rule.delete', 'Delete rule')}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">{t('cameraAlerts.sheet.empty', 'No alert rules yet.')}</p>
            )}
          </SheetBody>
        </SheetContent>
      </Sheet>

      {(dialog.kind === 'add' || dialog.kind === 'edit') && (
        <AlertRuleEditDialog
          mode={dialog}
          fixedChannels={channel ? [channel] : undefined}
          cameraOptions={(cameras ?? []).map((c) => ({ label: c.name, value: c.id }))}
          telegramLinked={telegramLinked}
          isPending={dialog.kind === 'add' ? createMutation.isPending : updateMutation.isPending}
          onClose={() => setDialog({ kind: 'closed' })}
          onConfirm={(payload) => {
            if (dialog.kind === 'add') {
              createMutation.mutate(payload);
            } else {
              updateMutation.mutate({
                id: dialog.rule.id,
                payload: { ...payload, scope_all: payload.camera_ids === null },
              });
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
        title={t('cameraAlerts.delete.title', 'Delete this alert rule?')}
        body={
          ruleToDelete
            ? t('cameraAlerts.delete.body', 'The rule "{{rule}}" will stop alerting.', { rule: ruleSentence(ruleToDelete) })
            : ''
        }
        confirmLabel={t('notifications.rule.delete', 'Delete rule')}
        cancelLabel={t('notifications.rule.keep', 'Keep it')}
        variant="destructive"
        isPending={deleteMutation.isPending}
      />
    </>
  );
};

interface AlertRuleEditDialogProps {
  mode: { kind: 'add' } | { kind: 'edit'; rule: AlertRule };
  cameraOptions: Option[];
  telegramLinked: boolean;
  isPending: boolean;
  onClose: () => void;
  onConfirm: (payload: AlertRulePayload) => void;
  fixedChannels?: string[];
}

const AlertRuleEditDialog: React.FC<AlertRuleEditDialogProps> = ({
  mode, cameraOptions, telegramLinked, isPending, onClose, onConfirm, fixedChannels,
}) => {
  const { t } = useTranslation();
  const isEdit = mode.kind === 'edit';
  const initial = isEdit ? mode.rule : null;

  const [ruleType, setRuleType] = useState<AlertRuleType>(initial?.rule_type ?? 'battery_low');
  const [threshold, setThreshold] = useState<string>(String(initial?.threshold ?? THRESHOLD_UNIT.battery_low.default));
  const [channels, setChannels] = useState<string[]>(initial?.channels ?? fixedChannels ?? ['email']);

  // Hydrate stored camera ids back into Options for the MultiSelect
  const byId = useMemo(
    () => new Map(cameraOptions.map((opt) => [opt.value as number, opt])),
    [cameraOptions],
  );
  const [selectedCameras, setSelectedCameras] = useState<Option[]>(
    (initial?.camera_ids ?? [])
      .map((id) => byId.get(id))
      .filter((opt): opt is Option => !!opt),
  );

  const unit = THRESHOLD_UNIT[ruleType];
  const thresholdNumber = Number(threshold);
  // Whole numbers only, the API stores an integer and would reject 20.5
  const thresholdValid =
    Number.isInteger(thresholdNumber) &&
    thresholdNumber >= unit.min && thresholdNumber <= unit.max;
  // A telegram-only rule without a linked account could never deliver,
  // the evaluator would skip the channel and the alert would be lost
  const telegramOnlyUnlinked =
    !fixedChannels && channels.length === 1 && channels[0] === 'telegram' && !telegramLinked;
  const canConfirm = thresholdValid && channels.length > 0 && !telegramOnlyUnlinked;

  const toggleChannel = (channel: string) => {
    setChannels((prev) =>
      prev.includes(channel) ? prev.filter((c) => c !== channel) : [...prev, channel],
    );
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{isEdit ? t('cameraAlerts.dialog.editTitle', 'Edit alert rule') : t('cameraAlerts.dialog.addTitle', 'Add an alert rule')}</DialogTitle>
          <DialogDescription>
            {isEdit
              ? t('cameraAlerts.dialog.editDescription', 'Changing what the rule measures re-arms it, so it can alert again on the next check.')
              : t('cameraAlerts.dialog.addDescription', 'The rule is checked once a day and alerts you once per incident.')}
          </DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-3">
          <div>
            <label className="text-xs text-muted-foreground">{t('cameraAlerts.dialog.condition', 'Condition')}</label>
            <div className="flex flex-wrap gap-2 items-center">
              <Select
                wrapperClassName="flex-1 min-w-48" // eslint-disable-line i18next/no-literal-string
                value={ruleType}
                onChange={(e) => {
                  const next = e.target.value as AlertRuleType;
                  setRuleType(next);
                  // Sensible default when switching rule types
                  setThreshold(String(THRESHOLD_UNIT[next].default));
                }}
              >
                <option value="battery_low">{RULE_TYPE_LABELS.battery_low}</option>
                <option value="sd_full">{RULE_TYPE_LABELS.sd_full}</option>
                <option value="camera_silent">{RULE_TYPE_LABELS.camera_silent}</option>
                <option value="rejections">{RULE_TYPE_LABELS.rejections}</option>
              </Select>
              <input
                type="number"
                value={threshold}
                min={unit.min}
                max={unit.max}
                step={1}
                onChange={(e) => setThreshold(e.target.value)}
                className="h-10 w-20 px-3 border rounded-md text-sm"
              />
              <span className="text-sm text-muted-foreground min-w-10 whitespace-nowrap">
                {unit.label(thresholdNumber)}
              </span>
            </div>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{t('images.filter.cameras', 'Cameras')}</label>
            <MultiSelect
              options={cameraOptions}
              value={selectedCameras}
              onChange={setSelectedCameras}
              placeholder={t('images.filter.allCameras', 'All cameras')}
            />
            <p className="text-xs text-muted-foreground mt-1">
              {t('cameraAlerts.dialog.allCamerasHint', 'Leave empty to watch all cameras of the project.')}
            </p>
          </div>
          {!fixedChannels && (
            <div>
              <label className="text-xs text-muted-foreground">{t('notifications.rule.notifyVia', 'Notify via')}</label>
              <div className="flex gap-4 mt-1">
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={channels.includes('email')}
                    onChange={() => toggleChannel('email')}
                  />
                  {channelLabel('email')}
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={channels.includes('telegram')}
                    onChange={() => toggleChannel('telegram')}
                  />
                  {channelLabel('telegram')}
                </label>
              </div>
              {channels.includes('telegram') && !telegramLinked && (
                <p className={`text-xs mt-1 ${telegramOnlyUnlinked ? 'text-destructive' : 'text-muted-foreground'}`}>
                  {telegramOnlyUnlinked
                    ? t('notifications.rule.telegramOnly', 'No Telegram account is linked, so this rule could never reach you. Link Telegram on the notifications page, or add email.')
                    : t('notifications.rule.telegramNeedsLink', 'Telegram alerts need a linked Telegram account, see the notifications page.')}
                </p>
              )}
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={isPending}>
            {t('common.cancel', 'Cancel')}
          </Button>
          <Button
            onClick={() =>
              onConfirm({
                rule_type: ruleType,
                threshold: thresholdNumber,
                camera_ids:
                  selectedCameras.length > 0
                    ? selectedCameras.map((opt) => Number(opt.value))
                    : null,
                channels,
              })
            }
            disabled={isPending || !canConfirm}
          >
            {isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {isEdit ? t('common.saveChanges', 'Save changes') : t('notifications.rule.create', 'Create rule')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
