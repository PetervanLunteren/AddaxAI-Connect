/**
 * Real-time detection alert rules manager (slideout).
 *
 * Opens from the Notifications page. Lists the current user's own
 * detection rules for the project. Rules are private, the creator is the
 * only recipient. Supports add, edit, pause, and delete. The happy path
 * is two clicks, pick labels and save; every condition is optional and
 * sits collapsed behind sensible defaults.
 */
import React, { useMemo, useState } from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { ChevronDown, ChevronRight, Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/Dialog';
import { MultiSelect, type Option } from './ui/MultiSelect';
import { channelLabel, sheetCopy, type ProjectChannel } from '../utils/channels';
import { RuleSheet, type RuleDialogProps } from './rules/RuleSheet';
import { ChannelPicker, canDeliver } from './rules/ChannelPicker';
import { normalizeLabel } from '../utils/labels';
import {
  detectionAlertRulesApi,
  type DetectionRule,
  type DetectionRulePayload,
} from '../api/detectionAlertRules';
import { Select } from './ui/Select';

interface DetectionAlertRulesSheetProps {
  open: boolean;
  onClose: () => void;
  projectId: number;
  telegramLinked: boolean;
  speciesOptions: Option[];
  siteOptions: Option[];
  defaultCooldownMinutes: number;
  // Set to list and edit the project's rules on one integration channel
  // instead of your own; the dialog then locks the channel and hides the
  // picker. The header copy comes from sheetCopy.
  channel?: ProjectChannel;
  // The channel takes only the labels in speciesOptions, so a rule must
  // name at least one; an empty pick no longer means all labels.
  speciesRequired?: boolean;
}

const formatHour = (hour: number): string => t('detectionAlerts.hours.hour', '{{hour}}h', { hour: String(hour).padStart(2, '0') });

const ruleTitle = (rule: DetectionRule): string =>
  rule.species === null
    ? t('detectionAlerts.species.all', 'All species')
    : rule.species.map(normalizeLabel).join(', ');

// Independent facts, so each is a whole text of its own and the dots join them
const ruleSummary = (rule: DetectionRule): string => {
  const parts: string[] = [];
  if (rule.site_ids === null) {
    parts.push(t('images.filter.allSites', 'All sites'));
  } else {
    parts.push(t('images.filter.sitesCount', { count: rule.site_ids.length, defaultValue_one: '{{count}} site', defaultValue_other: '{{count}} sites' }));
  }
  parts.push(
    rule.channels.map(channelLabel).join(' + '),
  );
  if (rule.hour_from !== null && rule.hour_to !== null) {
    parts.push(t('detectionAlerts.summary.hours', '{{from}} to {{to}}', { from: formatHour(rule.hour_from), to: formatHour(rule.hour_to) }));
  }
  if (rule.min_group_size !== null) {
    parts.push(t('detectionAlerts.summary.groupSize', '{{size}} or more', { size: rule.min_group_size }));
  }
  if (rule.cooldown_minutes !== null) {
    parts.push(t('detectionAlerts.summary.cooldown', '{{minutes}} min cooldown', { minutes: rule.cooldown_minutes }));
  }
  if (rule.rarity_days !== null) {
    parts.push(t('detectionAlerts.summary.absent', { count: rule.rarity_days, defaultValue_one: 'absent {{count}}+ days', defaultValue_other: 'absent {{count}}+ days' }));
  }
  return parts.join(' · ');
};

export const DetectionAlertRulesSheet: React.FC<DetectionAlertRulesSheetProps> = ({
  open, onClose, projectId, telegramLinked, speciesOptions, siteOptions, defaultCooldownMinutes, channel,
  speciesRequired = false,
}) => {
  const { t } = useTranslation();

  return (
    <RuleSheet<DetectionRule, DetectionRulePayload>
      open={open}
      onClose={onClose}
      projectId={projectId}
      channel={channel}
      queryKey={['detection-alert-rules', projectId, channel ?? 'own']}
      api={detectionAlertRulesApi}
      texts={{
        title: channel ? sheetCopy(channel, 'detection').title : t('detectionAlerts.sheet.title', 'Real-time detection alerts'),
        description: channel
          ? sheetCopy(channel, 'detection').description
          : t('detectionAlerts.sheet.description', 'Get an instant email or Telegram message with a photo when one of your selected labels is detected. Each rule can be narrowed by site, time of day, or group size, quieted with a cooldown, or limited to species that return after a long absence. Only you receive your alerts.'),
        empty: t('detectionAlerts.sheet.empty', 'No detection rules yet.'),
        created: t('detectionAlerts.toast.created', 'Detection rule created'),
        updated: t('detectionAlerts.toast.updated', 'Detection rule updated'),
        deleted: t('detectionAlerts.toast.deleted', 'Detection rule deleted'),
        createFailed: (reason) => t('detectionAlerts.toast.createFailed', 'Failed to create detection rule, {{reason}}', { reason }),
        updateFailed: (reason) => t('detectionAlerts.toast.updateFailed', 'Failed to update detection rule, {{reason}}', { reason }),
        deleteFailed: (reason) => t('detectionAlerts.toast.deleteFailed', 'Failed to delete detection rule, {{reason}}', { reason }),
        deleteTitle: t('detectionAlerts.delete.title', 'Delete this detection rule?'),
        // Title plus scope, so two "All species" rules are told apart
        deleteBody: (rule) => t('detectionAlerts.delete.body', 'The rule for {{species}} ({{summary}}) will stop alerting.', { species: ruleTitle(rule), summary: ruleSummary(rule) }),
      }}
      rowTitle={ruleTitle}
      rowSummary={ruleSummary}
      renderDialog={(props) => (
        <DetectionRuleEditDialog
          {...props}
          fixedChannels={channel ? [channel] : undefined}
          speciesOptions={speciesOptions}
          speciesRequired={speciesRequired}
          siteOptions={siteOptions}
          telegramLinked={telegramLinked}
          defaultCooldownMinutes={defaultCooldownMinutes}
        />
      )}
    />
  );
};

interface DetectionRuleEditDialogProps extends RuleDialogProps<DetectionRule, DetectionRulePayload> {
  speciesOptions: Option[];
  speciesRequired: boolean;
  siteOptions: Option[];
  telegramLinked: boolean;
  defaultCooldownMinutes: number;
  fixedChannels?: string[];
}

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

const DetectionRuleEditDialog: React.FC<DetectionRuleEditDialogProps> = ({
  mode, speciesOptions, speciesRequired, siteOptions, telegramLinked, defaultCooldownMinutes,
  isPending, onClose, onConfirm, fixedChannels,
}) => {
  const { t } = useTranslation();
  const isEdit = mode.kind === 'edit';
  const initial = isEdit ? mode.rule : null;

  const speciesById = useMemo(
    () => new Map(speciesOptions.map((opt) => [opt.value as string, opt])),
    [speciesOptions],
  );
  const sitesById = useMemo(
    () => new Map(siteOptions.map((opt) => [opt.value as number, opt])),
    [siteOptions],
  );

  const [selectedSpecies, setSelectedSpecies] = useState<Option[]>(
    (initial?.species ?? [])
      // A channel that takes only its own labels drops a pick it no longer
      // offers: the picker cannot show it, so nobody could untick it and
      // the rule would be refused on every save.
      .filter((s) => !speciesRequired || speciesById.has(s))
      .map((s) => speciesById.get(s) ?? { label: normalizeLabel(s), value: s })
  );
  // Empty selection means all sites, matching the camera rules dialog
  const [selectedSites, setSelectedSites] = useState<Option[]>(
    (initial?.site_ids ?? [])
      .map((id) => sitesById.get(id))
      .filter((opt): opt is Option => !!opt),
  );
  const [channels, setChannels] = useState<string[]>(
    initial?.channels ?? fixedChannels ?? (telegramLinked ? ['telegram'] : ['email']),
  );

  // Conditions, '' means off for the numeric ones. New rules get the
  // cooldown on by default so a burst collapses into one message.
  const [hourFrom, setHourFrom] = useState<string>(initial?.hour_from?.toString() ?? '');
  const [hourTo, setHourTo] = useState<string>(initial?.hour_to?.toString() ?? '');
  const [minGroupSize, setMinGroupSize] = useState<string>(initial?.min_group_size?.toString() ?? '');
  const [cooldownMinutes, setCooldownMinutes] = useState<string>(
    isEdit ? (initial?.cooldown_minutes?.toString() ?? '') : String(defaultCooldownMinutes),
  );
  const [rarityDays, setRarityDays] = useState<string>(initial?.rarity_days?.toString() ?? '');

  const activeConditionCount =
    (hourFrom !== '' && hourTo !== '' ? 1 : 0) +
    (minGroupSize !== '' ? 1 : 0) +
    (cooldownMinutes !== '' ? 1 : 0) +
    (rarityDays !== '' ? 1 : 0);
  const [showConditions, setShowConditions] = useState<boolean>(
    isEdit && activeConditionCount > 0,
  );

  const groupSizeNumber = minGroupSize === '' ? null : Number(minGroupSize);
  const cooldownNumber = cooldownMinutes === '' ? null : Number(cooldownMinutes);
  const rarityNumber = rarityDays === '' ? null : Number(rarityDays);

  const hoursConsistent = (hourFrom === '') === (hourTo === '')
    && (hourFrom === '' || hourFrom !== hourTo);
  const groupSizeValid = groupSizeNumber === null
    || (Number.isInteger(groupSizeNumber) && groupSizeNumber >= 2 && groupSizeNumber <= 100);
  const cooldownValid = cooldownNumber === null
    || (Number.isInteger(cooldownNumber) && cooldownNumber >= 1 && cooldownNumber <= 10080);
  const rarityValid = rarityNumber === null
    || (Number.isInteger(rarityNumber) && rarityNumber >= 1 && rarityNumber <= 3650);
  const canConfirm =
    canDeliver(channels, telegramLinked) &&
    (!speciesRequired || selectedSpecies.length > 0) &&
    hoursConsistent && groupSizeValid && cooldownValid && rarityValid;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent onClose={onClose}>
        <DialogHeader>
          <DialogTitle>{isEdit ? t('detectionAlerts.dialog.editTitle', 'Edit detection rule') : t('detectionAlerts.dialog.addTitle', 'Add a detection rule')}</DialogTitle>
          <DialogDescription>
            {isEdit
              ? t('detectionAlerts.dialog.editDescription', 'Changing what the rule matches also restarts its cooldown.')
              : t('detectionAlerts.dialog.addDescription', 'You get a message each time a selected label is detected.')}
          </DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-3">
          <div>
            <label className="text-xs text-muted-foreground">{t('images.filter.labels', 'Labels')}</label>
            {/* No selectedText: with it the trigger would always show a
                count and the placeholder would never appear. An empty
                selection means all labels, so the trigger must say
                "All species", not "0 labels selected". Same for sites. */}
            <MultiSelect
              options={speciesOptions}
              value={selectedSpecies}
              onChange={setSelectedSpecies}
              placeholder={speciesRequired ? t('detectionAlerts.species.pick', 'Pick species') : t('detectionAlerts.species.all', 'All species')}
            />
            <p className="text-xs text-muted-foreground mt-1">
              {speciesRequired ? t('detectionAlerts.species.required', 'Pick at least one species.') : t('detectionAlerts.species.emptyMeansAll', 'Leave empty for all species.')}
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

          <button
            type="button"
            onClick={() => setShowConditions((v) => !v)}
            className="flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
          >
            {showConditions ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            {t('detectionAlerts.conditions.title', 'Conditions')}
            {activeConditionCount > 0 && (
              <span className="ml-1 inline-flex items-center justify-center min-w-[1.25rem] px-1 h-4 text-xs font-medium rounded-full bg-primary/10 text-primary">
                {activeConditionCount}
              </span>
            )}
          </button>

          {showConditions && (
            <div className="space-y-3 pl-5 border-l">
              <div>
                <label className="text-xs text-muted-foreground">{t('detectionAlerts.hours.title', 'Time of day')}</label>
                <div className="flex gap-2 items-center mt-1">
                  <Select
                    wrapperClassName="flex-1"
                    value={hourFrom}
                    onChange={(e) => setHourFrom(e.target.value)}
                  >
                    <option value="">{t('detectionAlerts.hours.any', 'Any time')}</option>
                    {HOURS.map((h) => (
                      <option key={h} value={h}>{formatHour(h)}</option>
                    ))}
                  </Select>
                  <span className="text-sm text-muted-foreground">{t('detectionAlerts.hours.to', 'to')}</span>
                  <Select
                    wrapperClassName="flex-1"
                    value={hourTo}
                    onChange={(e) => setHourTo(e.target.value)}
                  >
                    <option value="">{t('detectionAlerts.hours.any', 'Any time')}</option>
                    {HOURS.map((h) => (
                      <option key={h} value={h}>{formatHour(h)}</option>
                    ))}
                  </Select>
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  {t('detectionAlerts.hours.hint', 'Camera clock time. The window wraps past midnight, so {{from}} to {{to}} covers the night.', { from: formatHour(21), to: formatHour(5) })}
                </p>
                {!hoursConsistent && (
                  <p className="text-xs text-destructive mt-1">
                    {hourFrom !== '' && hourFrom === hourTo
                      ? t('detectionAlerts.hours.same', 'Pick two different hours, or set both to any time.')
                      : t('detectionAlerts.hours.incomplete', 'Set both hours, or both to any time.')}
                  </p>
                )}
              </div>
              <div>
                <label className="text-xs text-muted-foreground">{t('detectionAlerts.conditions.groupSize', 'Minimum group size')}</label>
                <input
                  type="number"
                  value={minGroupSize}
                  min={2}
                  max={100}
                  step={1}
                  placeholder={t('detectionAlerts.conditions.off', 'Off')}
                  onChange={(e) => setMinGroupSize(e.target.value)}
                  className="w-full px-3 py-2 border rounded-md text-sm mt-1"
                />
                <p className="text-xs text-muted-foreground mt-1">
                  {t('detectionAlerts.conditions.groupSizeHint', 'Alert only when the image shows at least this many individuals of the label.')}
                </p>
              </div>
              <div>
                <label className="text-xs text-muted-foreground">{t('detectionAlerts.conditions.cooldown', 'Cooldown in minutes')}</label>
                <input
                  type="number"
                  value={cooldownMinutes}
                  min={1}
                  max={10080}
                  step={1}
                  placeholder={t('detectionAlerts.conditions.off', 'Off')}
                  onChange={(e) => setCooldownMinutes(e.target.value)}
                  className="w-full px-3 py-2 border rounded-md text-sm mt-1"
                />
                <p className="text-xs text-muted-foreground mt-1">
                  {t('detectionAlerts.conditions.cooldownHint', 'No repeat alert for the same label at the same site within this many minutes. Turns a feeding sequence into one message. Leave empty for no cooldown.')}
                </p>
              </div>
              <div>
                <label className="text-xs text-muted-foreground">{t('detectionAlerts.conditions.absent', 'Absent for days')}</label>
                <input
                  type="number"
                  value={rarityDays}
                  min={1}
                  max={3650}
                  step={1}
                  placeholder={t('detectionAlerts.conditions.off', 'Off')}
                  onChange={(e) => setRarityDays(e.target.value)}
                  className="w-full px-3 py-2 border rounded-md text-sm mt-1"
                />
                <p className="text-xs text-muted-foreground mt-1">
                  {t('detectionAlerts.conditions.absentHint', 'Alert only when the label was not detected anywhere in the project for at least this many days. Useful for rare visitors that return after a long absence.')}
                </p>
              </div>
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
                species:
                  selectedSpecies.length > 0
                    ? selectedSpecies.map((opt) => String(opt.value))
                    : null,
                site_ids:
                  selectedSites.length > 0
                    ? selectedSites.map((opt) => Number(opt.value))
                    : null,
                channels,
                hour_from: hourFrom === '' ? null : Number(hourFrom),
                hour_to: hourTo === '' ? null : Number(hourTo),
                min_group_size: groupSizeNumber,
                cooldown_minutes: cooldownNumber,
                rarity_days: rarityNumber,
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
