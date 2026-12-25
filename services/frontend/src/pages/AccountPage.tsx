/**
 * Account page
 *
 * Everything about the account that is logged in: the email address, the
 * password, two-factor login, the language and the look. Reached from the account menu
 * in the top bar. The two dialogs are the same ones the menu used to open,
 * this page only gives them a place that can be linked to.
 */
import React, { useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { ServerPageLayout } from '../components/layout/ServerPageLayout';
import { Card, CardContent } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { SettingRow, SettingRowDivider } from '../components/ui/SettingRow';
import { StatusPill } from '../components/ui/StatusPill';
import { Select } from '../components/ui/Select';
import { useToast } from '../components/ui/Toaster';
import { ChangePasswordModal } from '../components/ChangePasswordModal';
import { TwoFactorModal } from '../components/TwoFactorModal';
import { useAuth } from '../hooks/useAuth';
import { setLanguage } from '../api/auth';
import { LANGUAGES, switchLanguage } from '../i18n';
import { savedTheme, switchTheme, type Theme } from '../theme';
import { apiErrorMessage } from '../api/client';
import { captionLinkClass } from '../components/projects/SpeciesLabelsRow';
import { isUploading, useBulkUploadStore } from '../lib/bulkUploadStore';

const TRANSLATIONS_DOCS_URL = 'https://connect.addaxai.com/translations/';

export const AccountPage: React.FC = () => {
  const { user } = useAuth();
  const [showChangePassword, setShowChangePassword] = useState(false);
  const [showTwoFactor, setShowTwoFactor] = useState(false);
  const { t } = useTranslation();
  const toast = useToast();

  // Saved on the account first, so emails and Telegram follow too. Then the
  // page reloads in the new language.
  const languageMutation = useMutation({
    mutationFn: setLanguage,
    onSuccess: (saved) => switchLanguage(saved.language),
    onError: (err) => toast.error(
      t('account.language.saveFailed', 'Could not change the language, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  // Another language or look reloads the page, and an upload lives in the
  // page, so that would stop it.
  const uploading = useBulkUploadStore(isUploading);
  const waitForUpload = uploading && (
    <p className="mt-1 text-xs text-muted-foreground">
      {t('account.language.uploading', 'You can change this when your upload is finished.')}
    </p>
  );

  if (!user) return null;

  return (
    <ServerPageLayout title={t('account.title', 'Account')} description={t('account.subtitle', 'Your own login, the same in every project')}>
      <Card>
        <CardContent className="pt-6">
          <SettingRow title={t('account.email.title', 'Email address')} description={t('account.email.description', 'You log in with this address.')}>
            <span className="text-sm break-all">{user.email}</span>
          </SettingRow>

          <SettingRowDivider />

          <SettingRow
            title={t('account.password.title', 'Password')}
            description={t('account.password.description', 'Changing your password logs you out everywhere else.')}
          >
            <Button variant="outline" size="sm" onClick={() => setShowChangePassword(true)}>
              {t('password.change.title', 'Change password')}
            </Button>
          </SettingRow>

          <SettingRowDivider />

          <SettingRow
            title={t('twoFactor.title', 'Two-factor login')}
            description={t('account.twoFactor.description', 'After your password you type a code from an authenticator app on your phone.')}
          >
            <div className="flex items-center gap-3">
              <StatusPill tone={user.two_factor_enabled ? 'neutral' : 'muted'}>
                {user.two_factor_enabled ? t('account.twoFactor.on', 'On') : t('account.twoFactor.off', 'Off')}
              </StatusPill>
              <Button variant="outline" size="sm" onClick={() => setShowTwoFactor(true)}>
                {user.two_factor_enabled ? t('account.twoFactor.manage', 'Manage') : t('account.twoFactor.setUp', 'Set up')}
              </Button>
            </div>
          </SettingRow>

          <SettingRowDivider />

          <SettingRow
            title={t('account.language.title', 'Language')}
            titleFor="account-language"
            description={
              <Trans
                i18nKey="account.language.description"
                defaults="The translations are first made by AI, so there may be mistakes. Would you like to help your fellow speakers? <guide>See how</guide>. Species names are set per project, by a project admin in the project settings."
                components={{
                  guide: <a href={TRANSLATIONS_DOCS_URL} target="_blank" rel="noopener noreferrer" className={captionLinkClass} />,
                }}
              />
            }
          >
            <Select
              id="account-language"
              value={user.language}
              disabled={languageMutation.isPending || uploading}
              onValueChange={(language) => languageMutation.mutate(language)}
            >
              {Object.entries(LANGUAGES).map(([code, name]) => (
                <option key={code} value={code}>{name}</option>
              ))}
            </Select>
            {waitForUpload}
          </SettingRow>

          <SettingRowDivider />

          <SettingRow
            title={t('account.theme.title', 'Appearance')}
            titleFor="account-theme"
            description={t('account.theme.description', 'Light, dark, or the same as this device. Kept on this device only.')}
          >
            <Select
              id="account-theme"
              value={savedTheme()}
              disabled={uploading}
              onValueChange={(theme) => switchTheme(theme as Theme)}
            >
              <option value="system">{t('account.theme.system', 'Same as this device')}</option>
              <option value="light">{t('account.theme.light', 'Light')}</option>
              <option value="dark">{t('account.theme.dark', 'Dark')}</option>
            </Select>
            {waitForUpload}
          </SettingRow>
        </CardContent>
      </Card>

      <ChangePasswordModal
        open={showChangePassword}
        onClose={() => setShowChangePassword(false)}
      />
      <TwoFactorModal
        open={showTwoFactor}
        onClose={() => setShowTwoFactor(false)}
      />
    </ServerPageLayout>
  );
};
