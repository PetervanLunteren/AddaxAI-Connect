/**
 * Camera condition alert rules manager (slideout).
 *
 * Opens from the Notifications page. Lists the current user's own alert
 * rules for the project. Rules are private, the creator is the only
 * recipient. Supports add, edit, pause, and delete. Evaluated daily,
 * alerts fire once per incident and re-arm when a camera recovers.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { MultiSelect, type Option } from './ui/MultiSelect';
import { channelLabel, sheetCopy, type ProjectChannel } from '../utils/channels';
import { RuleSheet, type RuleApi, type RuleDialogProps } from './rules/RuleSheet';
import { ChannelPicker, canDeliver } from './rules/ChannelPicker';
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

// The update keeps the stored cameras when camera_ids is null, unless
// scope_all says that null means all cameras. A pause sends neither.
const api: RuleApi<AlertRule, AlertRulePayload> = {
  ...cameraAlertRulesApi,
  update: (projectId, id, payload) =>
    cameraAlertRulesApi.update(
      projectId, id, 'camera_ids' in payload ? { ...payload, scope_all: payload.camera_ids === null } : payload,
    ),
};

export const CameraAlertRulesSheet: React.FC<CameraAlertRulesSheetProps> = ({
  open, onClose, projectId, telegramLinked, channel,
}) => {
  const { t } = useTranslation();

  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    enabled: open && projectId > 0,
  });

  const rowSummary = (rule: AlertRule): string => {
    const parts = [
      rule.camera_ids
        ? t('images.filter.camerasCount', { count: rule.camera_ids.length, defaultValue_one: '{{count}} camera', defaultValue_other: '{{count}} cameras' })
        : t('images.filter.allCameras', 'All cameras'),
      rule.channels.map(channelLabel).join(' + '),
    ];
    if (rule.notified_camera_ids.length > 0) {
      parts.push(t('cameraAlerts.sheet.firing', { count: rule.notified_camera_ids.length, defaultValue_one: '{{count}} firing', defaultValue_other: '{{count}} firing' }));
    }
    return parts.join(' · ');
  };

  return (
    <RuleSheet<AlertRule, AlertRulePayload>
      open={open}
      onClose={onClose}
      projectId={projectId}
      channel={channel}
      queryKey={['camera-alert-rules', projectId, channel ?? 'own']}
      api={api}
      texts={{
        title: channel ? sheetCopy(channel, 'camera').title : t('cameraAlerts.sheet.title', 'Camera condition alerts'),
        description: channel
          ? sheetCopy(channel, 'camera').description
          : t('cameraAlerts.sheet.description', 'Get a message when a camera needs attention. Rules are checked once a day, alert once per incident, and re-arm when the camera recovers. Only you receive your alerts. Battery and SD rules need cameras that send daily health reports; the silent rule counts any sign of life reaching the server, reports or live images.'),
        empty: t('cameraAlerts.sheet.empty', 'No alert rules yet.'),
        created: t('cameraAlerts.toast.created', 'Alert rule created'),
        updated: t('cameraAlerts.toast.updated', 'Alert rule updated'),
        deleted: t('cameraAlerts.toast.deleted', 'Alert rule deleted'),
        createFailed: (reason) => t('cameraAlerts.toast.createFailed', 'Failed to create alert rule, {{reason}}', { reason }),
        updateFailed: (reason) => t('cameraAlerts.toast.updateFailed', 'Failed to update alert rule, {{reason}}', { reason }),
        deleteFailed: (reason) => t('cameraAlerts.toast.deleteFailed', 'Failed to delete alert rule, {{reason}}', { reason }),
        deleteTitle: t('cameraAlerts.delete.title', 'Delete this alert rule?'),
        deleteBody: (rule) => t('cameraAlerts.delete.body', 'The rule "{{rule}}" will stop alerting.', { rule: ruleSentence(rule) }),
      }}
      rowTitle={ruleSentence}
      rowSummary={rowSummary}
      renderDialog={(props) => (
        <AlertRuleEditDialog
          {...props}
          fixedChannels={channel ? [channel] : undefined}
          cameraOptions={(cameras ?? []).map((c) => ({ label: c.name, value: c.id }))}
          telegramLinked={telegramLinked}
        />
      )}
    />
  );
};

interface AlertRuleEditDialogProps extends RuleDialogProps<AlertRule, AlertRulePayload> {
  cameraOptions: Option[];
  telegramLinked: boolean;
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
  const canConfirm = thresholdValid && canDeliver(channels, telegramLinked);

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
            <ChannelPicker channels={channels} onChange={setChannels} telegramLinked={telegramLinked} />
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
