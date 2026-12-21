/**
 * The Email and Telegram choice of a rule dialog, with the warning about an
 * unlinked Telegram account. One place, so every rule dialog agrees.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { channelLabel } from '../../utils/channels';

// A telegram-only rule without a linked account could never deliver, the
// evaluator would skip the channel and the alert would be lost
const telegramOnlyUnlinked = (channels: string[], telegramLinked: boolean): boolean =>
  channels.length === 1 && channels[0] === 'telegram' && !telegramLinked;

/** Whether a rule with these channels can reach anyone. */
export const canDeliver = (channels: string[], telegramLinked: boolean): boolean =>
  channels.length > 0 && !telegramOnlyUnlinked(channels, telegramLinked);

const PICKABLE = ['email', 'telegram'];

interface ChannelPickerProps {
  channels: string[];
  onChange: (channels: string[]) => void;
  telegramLinked: boolean;
}

export const ChannelPicker: React.FC<ChannelPickerProps> = ({ channels, onChange, telegramLinked }) => {
  const { t } = useTranslation();
  const onlyUnlinked = telegramOnlyUnlinked(channels, telegramLinked);

  const toggle = (channel: string) =>
    onChange(channels.includes(channel) ? channels.filter((c) => c !== channel) : [...channels, channel]);

  return (
    <div>
      <label className="text-xs text-muted-foreground">{t('notifications.rule.notifyVia', 'Notify via')}</label>
      <div className="flex gap-4 mt-1">
        {PICKABLE.map((channel) => (
          <label key={channel} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={channels.includes(channel)} onChange={() => toggle(channel)} />
            {channelLabel(channel)}
          </label>
        ))}
      </div>
      {channels.includes('telegram') && !telegramLinked && (
        <p className={`text-xs mt-1 ${onlyUnlinked ? 'text-destructive' : 'text-muted-foreground'}`}>
          {onlyUnlinked
            ? t('notifications.rule.telegramOnly', 'No Telegram account is linked, so this rule could never reach you. Link Telegram on the notifications page, or add email.')
            : t('notifications.rule.telegramNeedsLink', 'Telegram alerts need a linked Telegram account, see the notifications page.')}
        </p>
      )}
    </div>
  );
};
