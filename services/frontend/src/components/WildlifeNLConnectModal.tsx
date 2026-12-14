/**
 * The WildlifeNL connect flow, in two steps, rendered inside the shared
 * ConnectionRow modal. WildlifeNL logs in by a code it emails: step 1 asks
 * for a code for the address, step 2 takes the code and saves the login.
 * The address must be one the WildlifeNL team gave permission to send
 * detections; the server refuses any other. Changing the connection
 * reopens at step 1 with the address pre-filled.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { Callout } from './ui/Callout';
import { integrationsApi } from '../api/integrations';
import { apiErrorMessage } from '../api/client';

interface Props {
  projectId: number;
  /** Pre-filled on a change, empty on a first connect. */
  initialEmail: string;
  /** Close the modal. */
  onDone: () => void;
  /** After a successful save, so the page can refresh and toast. */
  onSaved: () => void;
}

const inputClass = 'w-full px-3 py-2 border rounded-md text-sm'; // eslint-disable-line i18next/no-literal-string

export const WildlifeNLConnectModal: React.FC<Props> = ({
  projectId, initialEmail, onDone, onSaved,
}) => {
  const { t } = useTranslation();
  const [step, setStep] = useState<1 | 2>(1);
  const [email, setEmail] = useState(initialEmail);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const sendCode = (e: React.FormEvent) => {
    e.preventDefault();
    if (email.trim() === '') return;
    run(async () => {
      await integrationsApi.requestWildlifeNLCode(projectId, email.trim());
      setCode('');
      setStep(2);
    });
  };

  const connect = (e: React.FormEvent) => {
    e.preventDefault();
    if (code.trim() === '') return;
    run(async () => {
      await integrationsApi.configureWildlifeNL(projectId, email.trim(), code.trim());
      onSaved();
      onDone();
    });
  };

  if (step === 1) {
    return (
      <form onSubmit={sendCode} className="space-y-4">
        <p className="text-sm text-muted-foreground">
          {t('integrations.wildlifenl.step1', 'Step 1 of 2. Fill in the email address the WildlifeNL team gave permission to send detections. WildlifeNL emails a login code to it.')}
        </p>
        {error && <Callout variant="error">{error}</Callout>}
        <div>
          <label className="block text-sm font-medium mb-2">{t('integrations.wildlifenl.email', 'Email address')}</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="off"
            autoFocus
            className={inputClass}
          />
        </div>
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          <Button type="button" variant="outline" size="sm" onClick={onDone}>{t('common.cancel', 'Cancel')}</Button>
          <Button type="submit" size="sm" disabled={busy || email.trim() === ''}>
            {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {t('integrations.wildlifenl.sendCode', 'Send code')}
          </Button>
        </div>
      </form>
    );
  }

  return (
    <form onSubmit={connect} className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {t('integrations.wildlifenl.step2', 'Step 2 of 2. WildlifeNL sent a login code to {{email}}. Fill it in to connect.', { email: email.trim() })}
      </p>
      {error && <Callout variant="error">{error}</Callout>}
      <div>
        <label className="block text-sm font-medium mb-2">{t('integrations.wildlifenl.code', 'Login code')}</label>
        <input
          type="text"
          inputMode="numeric"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          autoComplete="one-time-code"
          autoFocus
          className={`${inputClass} font-mono`}
        />
        <p className="text-xs text-muted-foreground mt-1">
          {t('integrations.wildlifenl.codeHint', 'The login is kept on this server so it can send for you.')}
        </p>
      </div>
      <div className="flex flex-wrap justify-end gap-3 pt-2">
        <Button type="button" variant="outline" size="sm" onClick={() => { setStep(1); setError(null); }}>
          {t('integrations.account.back', 'Back')}
        </Button>
        <Button type="submit" size="sm" disabled={busy || code.trim() === ''}>
          {busy && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
          {t('connection.form.connect', 'Connect')}
        </Button>
      </div>
    </form>
  );
};
