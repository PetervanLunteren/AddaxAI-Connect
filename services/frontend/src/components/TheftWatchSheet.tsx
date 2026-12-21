/**
 * Theft watch rules manager (slideout, beta).
 *
 * Opens from the Notifications page. Lists the current user's own theft
 * watch rules for the project. Rules are private, the creator is the
 * only recipient. Supports add, edit, pause, and delete. One rule
 * carries two triggers, the instant person outlier alert and the hourly
 * adaptive silence alert, tuned by one sensitivity preset.
 */
import React, { useMemo, useState } from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { MultiSelect, type Option } from './ui/MultiSelect';
import { channelLabel, sheetCopy, type ProjectChannel } from '../utils/channels';
import { RuleSheet, type RuleDialogProps } from './rules/RuleSheet';
import { ChannelPicker, canDeliver } from './rules/ChannelPicker';
import {
  theftWatchApi,
  type TheftWatchRule,
  type TheftWatchRulePayload,
  type TheftWatchSensitivity,
} from '../api/theftWatch';
import { Select } from './ui/Select';

interface TheftWatchSheetProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  telegramLinked: boolean;
  siteOptions: Option[];
  // Set to list and edit the project's rules on one integration channel
  // instead of your own; the dialog then locks the channel and hides the
  // picker. The header copy comes from sheetCopy.
  channel?: ProjectChannel;
}

const SENSITIVITY_LABELS: Record<TheftWatchSensitivity, string> = {
  low: t('theftWatch.sensitivity.low', 'Low sensitivity'),
  medium: t('theftWatch.sensitivity.medium', 'Medium sensitivity'),
  high: t('theftWatch.sensitivity.high', 'High sensitivity'),
};

const DELETE_BODIES: Record<TheftWatchSensitivity, string> = {
  low: t('theftWatch.delete.low', 'The low sensitivity rule will stop alerting.'),
  medium: t('theftWatch.delete.medium', 'The medium sensitivity rule will stop alerting.'),
  high: t('theftWatch.delete.high', 'The high sensitivity rule will stop alerting.'),
};

export const TheftWatchSheet: React.FC<TheftWatchSheetProps> = ({
  open, onClose, projectId, telegramLinked, siteOptions, channel,
}) => {
  const { t } = useTranslation();

  const scopeLabel = (rule: TheftWatchRule): string => {
    if (!rule.site_ids) return t('images.filter.allSites', 'All sites');
    return t('images.filter.sitesCount', { count: rule.site_ids.length, defaultValue_one: '{{count}} site', defaultValue_other: '{{count}} sites' });
  };

  return (
    <RuleSheet<TheftWatchRule, TheftWatchRulePayload>
      open={open}
      onClose={onClose}
      projectId={projectId}
      channel={channel}
      queryKey={['theft-watch-rules', projectId, channel ?? 'own']}
      api={theftWatchApi}
      texts={{
        title: (
          <>
            {channel ? sheetCopy(channel, 'theft').title : t('theftWatch.sheet.title', 'Theft watch')}
            <span className="ml-2 align-middle inline-flex items-center px-1.5 h-5 text-[10px] font-semibold uppercase tracking-wide rounded bg-[#882000]/10 text-[#882000]">
              {t('theftWatch.sheet.beta', 'beta')}
            </span>
          </>
        ),
        description: channel
          ? sheetCopy(channel, 'theft').description
          : t('theftWatch.sheet.description', 'Two triggers watch your cameras. A person unusually close to a camera alerts you right away. Where people pass often, only a much closer person than usual counts, and where people are rare, any person counts. A camera that stays silent longer than its own normal rhythm alerts you within hours or days. A new or moved camera first learns its normal pattern for 14 days before alerts start. This feature is in beta. It can miss real thefts and it can raise false alarms. Only you receive your alerts.'),
        empty: t('theftWatch.sheet.empty', 'No theft watch rules yet.'),
        created: t('theftWatch.toast.created', 'Theft watch rule created'),
        updated: t('theftWatch.toast.updated', 'Theft watch rule updated'),
        deleted: t('theftWatch.toast.deleted', 'Theft watch rule deleted'),
        createFailed: (reason) => t('theftWatch.toast.createFailed', 'Failed to create rule, {{reason}}', { reason }),
        updateFailed: (reason) => t('theftWatch.toast.updateFailed', 'Failed to update rule, {{reason}}', { reason }),
        deleteFailed: (reason) => t('theftWatch.toast.deleteFailed', 'Failed to delete rule, {{reason}}', { reason }),
        deleteTitle: t('theftWatch.delete.title', 'Delete this theft watch rule?'),
        deleteBody: (rule) => DELETE_BODIES[rule.sensitivity],
      }}
      rowTitle={(rule) => SENSITIVITY_LABELS[rule.sensitivity]}
      rowSummary={(rule) => `${scopeLabel(rule)} · ${rule.channels.map(channelLabel).join(' + ')}`}
      renderDialog={(props) => (
        <TheftWatchEditDialog
          {...props}
          fixedChannels={channel ? [channel] : undefined}
          siteOptions={siteOptions}
          telegramLinked={telegramLinked}
        />
      )}
    />
  );
};

interface TheftWatchEditDialogProps extends RuleDialogProps<TheftWatchRule, TheftWatchRulePayload> {
  siteOptions: Option[];
  telegramLinked: boolean;
  fixedChannels?: string[];
}

const TheftWatchEditDialog: React.FC<TheftWatchEditDialogProps> = ({
  mode, siteOptions, telegramLinked, isPending, onClose, onConfirm, fixedChannels,
}) => {
  const { t } = useTranslation();
  const isEdit = mode.kind === 'edit';
  const initial = isEdit ? mode.rule : null;

  const [sensitivity, setSensitivity] = useState<TheftWatchSensitivity>(
    initial?.sensitivity ?? 'medium',
  );
  const [channels, setChannels] = useState<string[]>(initial?.channels ?? fixedChannels ?? ['email']);

  // Hydrate stored site ids back into Options for the MultiSelect
  const byId = useMemo(
    () => new Map(siteOptions.map((opt) => [opt.value as number, opt])),
    [siteOptions],
  );
  const [selectedSites, setSelectedSites] = useState<Option[]>(
    (initial?.site_ids ?? [])
      .map((id) => byId.get(id))
      .filter((opt): opt is Option => !!opt),
  );

  const canConfirm = canDeliver(channels, telegramLinked);

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{isEdit ? t('theftWatch.dialog.editTitle', 'Edit theft watch rule') : t('theftWatch.dialog.addTitle', 'Add a theft watch rule')}</DialogTitle>
          <DialogDescription>
            {isEdit
              ? t('theftWatch.dialog.editDescription', 'Changing the sensitivity or the sites re-arms the rule, so it can alert again on the next check.')
              : t('theftWatch.dialog.addDescription', 'Person alerts arrive right away, silence alerts within hours or days depending on each camera.')}
          </DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-3">
          <div>
            <label className="text-xs text-muted-foreground">{t('theftWatch.dialog.sensitivity', 'Sensitivity')}</label>
            <Select
              value={sensitivity}
              onChange={(e) => setSensitivity(e.target.value as TheftWatchSensitivity)}
            >
              <option value="low">{t('theftWatch.dialog.low', 'Low (fewer alerts, only strong outliers)')}</option>
              <option value="medium">{t('theftWatch.dialog.medium', 'Medium (balanced)')}</option>
              <option value="high">{t('theftWatch.dialog.high', 'High (more alerts, earlier warnings)')}</option>
            </Select>
            <p className="text-xs text-muted-foreground mt-1">
              {t('theftWatch.dialog.sensitivityHint', 'Higher sensitivity reacts sooner but raises more false alarms.')}
            </p>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{t('images.filter.sites', 'Sites')}</label>
            <MultiSelect
              options={siteOptions}
              value={selectedSites}
              onChange={setSelectedSites}
              placeholder={t('images.filter.allSites', 'All sites')}
            />
            <p className="text-xs text-muted-foreground mt-1">
              {t('notifications.rule.allSitesHint', 'Leave empty to watch all sites of the project, also sites added later.')}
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
                sensitivity,
                site_ids:
                  selectedSites.length > 0
                    ? selectedSites.map((opt) => Number(opt.value))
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
