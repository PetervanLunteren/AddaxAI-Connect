/**
 * Server Settings Page
 *
 * Unified page for server-wide settings: timezone, Telegram, and
 * infrastructure alerts. Only accessible by server admins.
 */
import React, { useState, useEffect } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Loader2, AlertCircle, ExternalLink, Check, Download } from 'lucide-react';
import { CopyButton } from '../../components/ui/CopyButton';
import { Card, CardContent } from '../../components/ui/Card';
import { SettingRow, SettingRowDivider } from '../../components/ui/SettingRow';
import { Switch } from '../../components/ui/Switch';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';
import { TimezoneSelect } from '../../components/ui/TimezoneSelect';
import { Button } from '../../components/ui/Button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../../components/ui/Dialog';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import { useToast } from '../../components/ui/Toaster';
import { adminApi } from '../../api/admin';
import { apiErrorMessage } from '../../api/client';

// Generate random 5-character hash for bot username
const generateBotUsername = (): string => {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  let hash = '';
  for (let i = 0; i < 5; i++) {
    hash += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return `addaxai_connect_${hash}_bot`; // eslint-disable-line i18next/no-literal-string
};

// Download button component for logo
const DownloadButton: React.FC<{ fileName: string }> = ({ fileName }) => {
  const { t } = useTranslation();
  const [downloaded, setDownloaded] = useState(false);

  const handleDownload = () => {
    const a = document.createElement('a');
    a.href = '/logo-square-no-text.png';
    a.download = fileName;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setDownloaded(true);
    setTimeout(() => setDownloaded(false), 2000);
  };

  return (
    <button
      type="button"
      onClick={handleDownload}
      className="inline-flex items-center justify-center p-2 ml-1 hover:bg-accent rounded transition-colors"
      title={t('serverSettings.picture.download', 'Download logo')}
    >
      {downloaded ? (
        <Check className="h-3 w-3 text-green-500" />
      ) : (
        <Download className="h-3 w-3 text-muted-foreground" />
      )}
    </button>
  );
};

export const ServerSettingsPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  // --- Timezone state ---
  const [timezone, setTimezone] = useState('');
  const [tzSaveStatus, setTzSaveStatus] = useState<'idle' | 'saving' | 'success' | 'error'>('idle');
  const [tzError, setTzError] = useState<string | null>(null);

  // --- Telegram state ---
  const [showProfilePicModal, setShowProfilePicModal] = useState(false);
  const [showConfigModal, setShowConfigModal] = useState(false);
  const [botToken, setBotToken] = useState('');
  const [botUsername, setBotUsername] = useState(generateBotUsername());
  const [showTestModal, setShowTestModal] = useState(false);
  const [testChatId, setTestChatId] = useState('');

  // --- Infrastructure alerts state ---
  const [notifyBackupFailures, setNotifyBackupFailures] = useState(true);
  const [notifyColdTierFailures, setNotifyColdTierFailures] = useState(true);
  const [notifySecurityFailures, setNotifySecurityFailures] = useState(true);
  const [infraSaveStatus, setInfraSaveStatus] = useState<'idle' | 'saving' | 'success' | 'error'>('idle');
  const [infraError, setInfraError] = useState<string | null>(null);

  // Query server settings
  const { data: serverSettings, isLoading: settingsLoading } = useQuery({
    queryKey: ['server-settings'],
    queryFn: adminApi.getServerSettings,
    retry: false,
  });

  // Sync state when server settings load
  useEffect(() => {
    if (serverSettings?.timezone) {
      setTimezone(serverSettings.timezone);
    }
    if (serverSettings) {
      setNotifyBackupFailures(serverSettings.notify_backup_failures);
      setNotifyColdTierFailures(serverSettings.notify_cold_tier_failures);
      setNotifySecurityFailures(serverSettings.notify_security_failures);
    }
  }, [serverSettings]);

  const hasTimezoneChanges = timezone !== (serverSettings?.timezone ?? '') && timezone !== '';
  const hasInfraChanges =
    notifyBackupFailures !== (serverSettings?.notify_backup_failures ?? true)
    || notifyColdTierFailures !== (serverSettings?.notify_cold_tier_failures ?? true)
    || notifySecurityFailures !== (serverSettings?.notify_security_failures ?? true);

  // --- Infrastructure alerts logic ---
  const updateInfraMutation = useMutation({
    mutationFn: (data: { notify_backup_failures: boolean; notify_cold_tier_failures: boolean; notify_security_failures: boolean }) =>
      adminApi.updateServerSettings(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['server-settings'] });
      setInfraSaveStatus('success');
      setTimeout(() => setInfraSaveStatus('idle'), 2000);
    },
    onError: (error) => {
      setInfraError(apiErrorMessage(error));
      setInfraSaveStatus('error');
      setTimeout(() => setInfraSaveStatus('idle'), 3000);
    },
  });

  const handleSaveInfra = () => {
    setInfraSaveStatus('saving');
    setInfraError(null);
    updateInfraMutation.mutate({
      notify_backup_failures: notifyBackupFailures,
      notify_cold_tier_failures: notifyColdTierFailures,
      notify_security_failures: notifySecurityFailures,
    });
  };

  // Update timezone mutation
  const updateTimezoneMutation = useMutation({
    mutationFn: (tz: string) => adminApi.updateServerSettings({ timezone: tz }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['server-settings'] });
      setTzSaveStatus('success');
      setTimeout(() => setTzSaveStatus('idle'), 2000);
    },
    onError: (error) => {
      setTzError(apiErrorMessage(error));
      setTzSaveStatus('error');
      setTimeout(() => setTzSaveStatus('idle'), 3000);
    },
  });

  const handleSaveTimezone = () => {
    if (!timezone) return;
    setTzSaveStatus('saving');
    setTzError(null);
    updateTimezoneMutation.mutate(timezone);
  };

  // Query Telegram configuration
  const { data: telegramConfig, isLoading: telegramLoading, error: telegramError } = useQuery({
    queryKey: ['telegram-config'],
    queryFn: adminApi.getTelegramConfig,
    throwOnError: false, // shows its own error
    retry: false,
  });

  // Configure Telegram mutation
  const configureMutation = useMutation({
    mutationFn: adminApi.configureTelegram,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['telegram-config'] });
      setShowConfigModal(false);
      setBotToken('');
      setBotUsername(generateBotUsername());
      toast.success(t('serverSettings.bot.configured', 'Telegram bot configured'));
    },
    onError: (error) => {
      toast.error(t('serverSettings.bot.configureFailed', 'Failed to configure Telegram, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Unconfigure Telegram mutation
  const unconfigureMutation = useMutation({
    mutationFn: adminApi.unconfigureTelegram,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['telegram-config'] });
      toast.success(t('serverSettings.bot.removed', 'Telegram bot removed'));
    },
    onError: (error) => {
      toast.error(t('serverSettings.bot.removeFailed', 'Failed to remove Telegram, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Send test message mutation
  const sendTestMutation = useMutation({
    mutationFn: ({ chatId, message }: { chatId: string; message: string }) =>
      adminApi.sendTestTelegramMessage(chatId, message),
    onSuccess: () => {
      toast.success(t('serverSettings.test.sent', 'Test message sent'));
      setShowTestModal(false);
      setTestChatId('');
    },
    onError: (error) => {
      toast.error(t('serverSettings.test.failed', 'Failed to send test message, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const [showUnconfigureConfirm, setShowUnconfigureConfirm] = useState(false);

  const handleConfigure = (e: React.FormEvent) => {
    e.preventDefault();
    if (!botToken) {
      toast.error(t('serverSettings.bot.tokenMissing', 'Please enter the bot token'));
      return;
    }
    configureMutation.mutate({ bot_token: botToken, bot_username: botUsername });
  };

  const handleUnconfigure = () => setShowUnconfigureConfirm(true);

  const handleSendTest = (e: React.FormEvent) => {
    e.preventDefault();
    if (!testChatId) {
      toast.error(t('serverSettings.test.chatIdMissing', 'Please enter a chat ID'));
      return;
    }
    const message = t('serverSettings.test.message', 'This is a test message from AddaxAI Connect!');
    sendTestMutation.mutate({ chatId: testChatId, message });
  };

  const isTelegramConfigured = !telegramError && telegramConfig?.is_configured;

  return (
    <ServerPageLayout
      title={t('serverSettings.title', 'Server settings')}
      description={t('serverSettings.description', 'Configure server-wide settings for timezone and notifications')}
    >
      <Card>
        <CardContent className="pt-6">
          {/* Camera clock timezone */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-8">
            <div className="w-full sm:w-1/2 sm:shrink-0">
              <label className="text-sm font-medium block">{t('serverSettings.timezone.title', 'Camera clock timezone')}</label>
              <p className="text-sm text-muted-foreground mt-1">
                {t('serverSettings.timezone.help', 'Whatever timezone the cameras were set to when installed. Independent of the server location and the browser. Pick a "UTC±X fixed" option if the cameras run on a fixed offset without daylight saving, or a city name for a regional zone that follows daylight saving. Used for activity charts and export timestamps.')}
              </p>
            </div>
            <div className="flex-1">
              {settingsLoading ? (
                <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
              ) : (
                <TimezoneSelect
                  value={timezone}
                  onChange={setTimezone}
                  disabled={tzSaveStatus === 'saving'}
                />
              )}
            </div>
          </div>

          <div className="border-t my-6" />

          {/* Telegram notifications */}
          <SettingRow
            title={t('serverSettings.telegram.title', 'Telegram notifications')}
            description={isTelegramConfigured && telegramConfig
              ? (
                <Trans
                  i18nKey="serverSettings.telegram.active"
                  defaults="Bot <bot/> is active. Users link their own chat from project settings. <picture>Add a profile picture</picture>."
                  components={{
                    bot: <code className="text-xs bg-muted px-1 py-0.5 rounded">@{telegramConfig.bot_username}</code>,
                    picture: <button onClick={() => setShowProfilePicModal(true)} className="text-primary hover:underline" />,
                  }}
                />
              )
              : t('serverSettings.telegram.help', 'Send alerts to Telegram. One bot per server. Users link their own chat from project settings.')}
          >
            {telegramLoading ? (
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            ) : isTelegramConfigured ? (
              <Button
                variant="outline"
                size="sm"
                onClick={handleUnconfigure}
                disabled={unconfigureMutation.isPending}
              >
                {unconfigureMutation.isPending ? (
                  <><Loader2 className="h-4 w-4 mr-2 animate-spin" /> {t('serverSettings.bot.removing', 'Removing...')}</>
                ) : (
                  t('serverSettings.bot.remove', 'Remove bot')
                )}
              </Button>
            ) : (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setShowConfigModal(true)}
              >
                {t('serverSettings.bot.configure', 'Configure bot')}
              </Button>
            )}
          </SettingRow>

          <SettingRowDivider />

          {/* Backup failure alerts */}
          <SettingRow
            titleFor="notify-backup-failures"
            title={t('serverSettings.backup.title', 'Backup failure alerts')}
            description={t('serverSettings.backup.help', 'Email server admins when the daily automated backup fails or does not run. Does nothing on servers where automated backup is disabled.')}
          >
            <Switch
              id="notify-backup-failures"
              checked={notifyBackupFailures}
              onChange={setNotifyBackupFailures}
              aria-label={t('serverSettings.backup.title', 'Backup failure alerts')}
            />
          </SettingRow>

          <SettingRowDivider />

          {/* Cold-tier failure alerts */}
          <SettingRow
            titleFor="notify-cold-tier-failures"
            title={t('serverSettings.coldTier.title', 'Cold-tier failure alerts')}
            description={t('serverSettings.coldTier.help', 'Email server admins when the cold-tier watchdog cannot reach the remote bucket, crashes, or stops ticking. Does nothing on servers where the cold tier is disabled.')}
          >
            <Switch
              id="notify-cold-tier-failures"
              checked={notifyColdTierFailures}
              onChange={setNotifyColdTierFailures}
              aria-label={t('serverSettings.coldTier.title', 'Cold-tier failure alerts')}
            />
          </SettingRow>

          <SettingRowDivider />

          {/* Security check alerts */}
          <SettingRow
            titleFor="notify-security-failures"
            title={t('serverSettings.security.title', 'Security check alerts')}
            description={t('serverSettings.security.help', 'Email server admins when the daily security check finds a problem, for example the firewall switched off, brute-force protection not running, or password login enabled on SSH. Also emails when the check itself stops running.')}
          >
            <Switch
              id="notify-security-failures"
              checked={notifySecurityFailures}
              onChange={setNotifySecurityFailures}
              aria-label={t('serverSettings.security.title', 'Security check alerts')}
            />
          </SettingRow>

          {/* Infra save block */}
          {infraError && (
            <>
              <div className="border-t my-6" />
              <div className="p-3 bg-destructive/10 text-destructive text-sm rounded-md flex items-center gap-2">
                <AlertCircle className="h-4 w-4" />
                {infraError}
              </div>
            </>
          )}

          {hasInfraChanges && (
            <>
              <div className="border-t my-6" />
              <div className="flex justify-end">
                <Button
                  onClick={handleSaveInfra}
                  disabled={infraSaveStatus === 'saving'}
                >
                  {infraSaveStatus === 'saving' ? (
                    <>
                      <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                      {t('common.saving', 'Saving...')}
                    </>
                  ) : (
                    t('common.saveChanges', 'Save changes')
                  )}
                </Button>
              </div>
            </>
          )}

          {infraSaveStatus === 'success' && !hasInfraChanges && (
            <>
              <div className="border-t my-6" />
              <div className="flex justify-end">
                <p className="text-sm text-[#0f6064]">{t('serverSettings.alerts.saved', 'Alerts saved')}</p>
              </div>
            </>
          )}

          {/* Save button */}
          {tzError && (
            <>
              <div className="border-t my-6" />
              <div className="p-3 bg-destructive/10 text-destructive text-sm rounded-md flex items-center gap-2">
                <AlertCircle className="h-4 w-4" />
                {tzError}
              </div>
            </>
          )}

          {hasTimezoneChanges && (
            <>
              <div className="border-t my-6" />
              <div className="flex justify-end">
                <Button
                  onClick={handleSaveTimezone}
                  disabled={tzSaveStatus === 'saving'}
                >
                  {tzSaveStatus === 'saving' ? (
                    <>
                      <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                      {t('common.saving', 'Saving...')}
                    </>
                  ) : (
                    t('common.saveChanges', 'Save changes')
                  )}
                </Button>
              </div>
            </>
          )}

          {tzSaveStatus === 'success' && !hasTimezoneChanges && (
            <>
              <div className="border-t my-6" />
              <div className="flex justify-end">
                <p className="text-sm text-[#0f6064]">{t('serverSettings.timezone.saved', 'Timezone saved')}</p>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {/* Configuration Modal */}
      <Dialog open={showConfigModal} onOpenChange={setShowConfigModal}>
        <DialogContent className="max-w-2xl" onClose={() => setShowConfigModal(false)}>
          <DialogHeader>
            <DialogTitle>{t('serverSettings.bot.title', 'Configure Telegram bot')}</DialogTitle>
          </DialogHeader>

              <form onSubmit={handleConfigure} className="space-y-4">
                <div className="bg-muted border border-border p-4 rounded-md mb-4">
                  <div className="flex gap-2">
                    <AlertCircle className="h-4 w-4 text-muted-foreground flex-shrink-0 mt-0.5" />
                    <div className="text-sm text-muted-foreground space-y-2">
                      <p>
                        <strong>{t('serverSettings.steps.title', 'Follow these steps to create your Telegram bot:')}</strong>
                      </p>
                      <ol className="list-decimal list-inside space-y-1">
                        <li>{t('serverSettings.steps.account', 'Make sure you have a Telegram account on your phone and the app installed')}</li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.goTo"
                            defaults="Go to: <site/>"
                            components={{
                              site: (
                                <a
                                  href="https://web.telegram.org/"
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-primary hover:underline inline-flex items-center gap-1"
                                >
                                  https://web.telegram.org/
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              ),
                            }}
                          />
                        </li>
                        <li>{t('serverSettings.steps.link', 'Follow the steps to link Telegram to your phone')}</li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.search"
                            defaults="Search for <bot/>"
                            components={{
                              bot: (
                                <code className="px-1.5 py-0.5 bg-background rounded inline-flex items-center">
                                  @BotFather
                                  <CopyButton className="ml-1" text="@BotFather" />
                                </code>
                              ),
                            }}
                          />
                        </li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.command"
                            defaults="Send the command <command/>"
                            components={{
                              command: (
                                <code className="px-1.5 py-0.5 bg-background rounded inline-flex items-center">
                                  /newbot
                                  <CopyButton className="ml-1" text="/newbot" />
                                </code>
                              ),
                            }}
                          />
                        </li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.name"
                            defaults="Name your bot <name/>"
                            components={{
                              name: (
                                <code className="px-1.5 py-0.5 bg-background rounded inline-flex items-center">
                                  AddaxAI Connect
                                  <CopyButton className="ml-1" text="AddaxAI Connect" />
                                </code>
                              ),
                            }}
                          />
                        </li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.username"
                            defaults="Choose username <username/>"
                            components={{
                              username: (
                                <code className="px-1.5 py-0.5 bg-background rounded inline-flex items-center">
                                  {botUsername}
                                  <CopyButton className="ml-1" text={botUsername} />
                                </code>
                              ),
                            }}
                          />
                        </li>
                        <li>
                          <Trans
                            i18nKey="serverSettings.steps.copyToken"
                            defaults="Copy the bot token (looks like: <example/>)"
                            components={{ example: <em>123456789:ABCdefGHIjklMNOpqrs-TUVwxyz_A1</em> }}
                          />
                        </li>
                      </ol>
                    </div>
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-2">
                    {t('serverSettings.bot.token', 'Bot token')}
                  </label>
                  <input
                    type="text"
                    value={botToken}
                    onChange={(e) => setBotToken(e.target.value)}
                    placeholder="123456789:ABCdefGHIjklMNOpqrs-TUVwxyz_A1"
                    className="w-full px-3 py-2 border rounded-md font-mono text-sm"
                    required
                    autoFocus
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    {t('serverSettings.bot.tokenHelp', 'The token provided by @BotFather. Use the bot name and username shown above.')}
                  </p>
                </div>

                <div className="flex justify-end gap-3 pt-4">
                  <button
                    type="button"
                    onClick={() => setShowConfigModal(false)}
                    className="px-4 py-2 border border-border rounded-md hover:bg-accent hover:text-accent-foreground transition-colors"
                  >
                    {t('common.cancel', 'Cancel')}
                  </button>
                  <button
                    type="submit"
                    disabled={configureMutation.isPending}
                    className="px-4 py-2 bg-primary text-primary-foreground rounded-md hover:bg-primary/90 disabled:opacity-50 flex items-center gap-2 transition-colors"
                  >
                    {configureMutation.isPending ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        {t('serverSettings.bot.configuring', 'Configuring...')}
                      </>
                    ) : (
                      t('serverSettings.bot.configure', 'Configure bot')
                    )}
                  </button>
                </div>
              </form>
        </DialogContent>
      </Dialog>

      {/* Test Message Modal */}
      <Dialog open={showTestModal} onOpenChange={setShowTestModal}>
        <DialogContent onClose={() => setShowTestModal(false)}>
          <DialogHeader>
            <DialogTitle>{t('serverSettings.test.title', 'Send test message')}</DialogTitle>
          </DialogHeader>

              <form onSubmit={handleSendTest} className="space-y-4">
                <div className="bg-muted border border-border p-4 rounded-md mb-4">
                  <p className="text-sm text-muted-foreground">
                    <Trans
                      i18nKey="serverSettings.test.note"
                      defaults="<b>Note:</b> The recipient must have started a conversation with the bot by sending /start"
                      components={{ b: <strong /> }}
                    />
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-2">
                    {t('serverSettings.test.chatId', 'Chat ID')}
                  </label>
                  <input
                    type="text"
                    value={testChatId}
                    onChange={(e) => setTestChatId(e.target.value)}
                    placeholder="123456789"
                    className="w-full px-3 py-2 border rounded-md"
                    required
                    autoFocus
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    {t('serverSettings.test.chatIdHelp', "The chat ID obtained from the bot's /start command response")}
                  </p>
                </div>

                <div className="flex justify-end gap-3 pt-4">
                  <button
                    type="button"
                    onClick={() => setShowTestModal(false)}
                    className="px-4 py-2 border border-border rounded-md hover:bg-accent hover:text-accent-foreground transition-colors"
                  >
                    {t('common.cancel', 'Cancel')}
                  </button>
                  <button
                    type="submit"
                    disabled={sendTestMutation.isPending}
                    className="px-4 py-2 bg-primary text-primary-foreground rounded-md hover:bg-primary/90 disabled:opacity-50 flex items-center gap-2 transition-colors"
                  >
                    {sendTestMutation.isPending ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        {t('serverSettings.test.sending', 'Sending...')}
                      </>
                    ) : (
                      t('serverSettings.test.title', 'Send test message')
                    )}
                  </button>
                </div>
              </form>
        </DialogContent>
      </Dialog>

      {/* Profile Picture Modal */}
      <Dialog open={showProfilePicModal} onOpenChange={setShowProfilePicModal}>
        <DialogContent onClose={() => setShowProfilePicModal(false)}>
          <DialogHeader>
            <DialogTitle>{t('serverSettings.picture.title', 'Add a profile picture')}</DialogTitle>
          </DialogHeader>
              <ol className="list-decimal list-inside space-y-2 text-sm text-muted-foreground">
                <li>
                  <Trans
                    i18nKey="serverSettings.picture.logo"
                    defaults="Download the <box>logo<download/></box>"
                    components={{
                      box: <code className="px-1.5 py-0.5 bg-muted rounded inline-flex items-center" />,
                      download: <DownloadButton fileName="addaxai-logo.png" />,
                    }}
                  />
                </li>
                <li>
                  <Trans
                    i18nKey="serverSettings.picture.openBot"
                    defaults="Open <bot/> in Telegram"
                    components={{
                      bot: (
                        <code className="px-1.5 py-0.5 bg-muted rounded inline-flex items-center">
                          @BotFather
                          <CopyButton className="ml-1" text="@BotFather" />
                        </code>
                      ),
                    }}
                  />
                </li>
                <li>
                  <Trans
                    i18nKey="serverSettings.picture.clickOpen"
                    defaults="Click <box>Open</box> next to the message input"
                    components={{ box: <code className="px-1.5 py-0.5 bg-muted rounded" /> }}
                  />
                </li>
                <li>{t('serverSettings.picture.select', 'Select your bot, then Edit info, then Set New Photo')}</li>
              </ol>
              <div className="flex justify-end mt-6">
                <Button variant="outline" onClick={() => setShowProfilePicModal(false)}>
                  {t('common.close', 'Close')}
                </Button>
              </div>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={showUnconfigureConfirm}
        onClose={() => setShowUnconfigureConfirm(false)}
        onConfirm={() => {
          setShowUnconfigureConfirm(false);
          unconfigureMutation.mutate();
        }}
        title={t('serverSettings.removeBot.title', 'Remove Telegram configuration')}
        body={t('serverSettings.removeBot.text', 'This disables all Telegram notifications for every project on this server.')}
        confirmLabel={t('serverSettings.removeBot.submit', 'Remove')}
        variant="destructive"
        isPending={unconfigureMutation.isPending}
      />
    </ServerPageLayout>
  );
};
