/**
 * The connection row's pill and one-line detail, shared by the integration
 * pages so EarthRanger and Sensing Clues describe their state the same way.
 */
import { t } from 'i18next';
import { PillTone } from '../components/ui/StatusPill';
import { formatDateTime } from './datetime';

export interface ConnectionHealth {
  health_status: 'healthy' | 'error' | null;
  last_health_check: string | null;
  last_sent_at: string | null;
  last_error: string | null;
  events_sent: number;
}

export const formatWhen = (iso: string | null): string =>
  formatDateTime(iso, t('connection.never', 'never'));

export const connectionPill = (status: ConnectionHealth | undefined): { tone: PillTone; label: string } =>
  status?.health_status === 'healthy' ? { tone: 'success', label: t('connection.connected', 'Connected') }
  : status?.health_status === 'error' ? { tone: 'error', label: t('connection.error', 'Error') }
  : { tone: 'muted', label: t('connection.untested', 'Untested') };

/**
 * One line after the pill. hint is the leading fragment that identifies
 * the setting ("Key ending abcd. " or "Group 3523928. "), untested is the
 * text for a connection that has never been tried.
 */
export const connectionDetail = (
  status: ConnectionHealth,
  hint: string,
  untested: string,
): string => {
  if (status.health_status === 'error') {
    const failed = status.last_health_check
      ? t('connection.failedOn', 'Last attempt failed on {{when}}.', { when: formatWhen(status.last_health_check) })
      : t('connection.failed', 'Last attempt failed.');
    return `${hint}${failed}${status.last_error ? ` ${status.last_error}` : ''}`;
  }
  if (status.health_status === 'healthy') {
    const confirmed = t('connection.confirmed', 'Last confirmed {{when}}.', { when: formatWhen(status.last_health_check) });
    const sent = status.events_sent > 0
      ? ` ${t('connection.sent', 'Last sent {{when}}, {{total}} in total.', {
          when: formatWhen(status.last_sent_at),
          total: status.events_sent,
        })}`
      : '';
    return `${hint}${confirmed}${sent}`;
  }
  return `${hint}${untested}`;
};
