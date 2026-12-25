/**
 * Registration page - requires invitation token
 */
import React, { useState, useEffect } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';
import { apiErrorMessage } from '../api/client';
import { rateLimitMessage, register, validateInviteToken } from '../api/auth';
import { AuthLayout } from '../components/AuthLayout';
import { Callout } from '../components/ui/Callout';
import { roleName } from '../components/projects/ProjectCard';
import { MIN_PASSWORD_LENGTH, PASSWORD_HINT, PASSWORD_TOO_SHORT } from '../lib/password';

export const Register: React.FC = () => {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('');
  const [restrictedSiteCount, setRestrictedSiteCount] = useState<number | null>(null);
  const [projectName, setProjectName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);
  const [validatingToken, setValidatingToken] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);

  // Validate token and pre-fill email on mount
  useEffect(() => {
    const inviteToken = searchParams.get('token');

    if (!inviteToken) {
      setError(t('register.noToken', 'No invitation token provided. Registration requires an invitation.'));
      setValidatingToken(false);
      return;
    }

    setToken(inviteToken);

    // Validate the token
    const validateToken = async () => {
      try {
        const data = await validateInviteToken(inviteToken);
        setEmail(data.email);
        setRole(data.role);
        setProjectName(data.project_name || 'AddaxAI Connect');
        setRestrictedSiteCount(data.restricted_site_count ?? null);
        setValidatingToken(false);
      } catch (err: any) {
        setValidatingToken(false);
        if (err.response?.status === 404) {
          setError(t('register.invalidToken', 'Invalid invitation token. Please check your invitation email.'));
        } else if (err.response?.status === 410) {
          setError(err.response?.data?.detail || t('register.expired', 'This invitation has expired or been used.'));
        } else {
          setError(rateLimitMessage(err) ?? t('register.validateFailed', 'Failed to validate invitation. Please try again or contact support.'));
        }
      }
    };

    validateToken();
  }, [searchParams]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    // Validate passwords match
    if (password !== confirmPassword) {
      setError(t('password.mismatch', 'Passwords do not match'));
      return;
    }

    // Validate password length
    if (password.length < MIN_PASSWORD_LENGTH) {
      setError(PASSWORD_TOO_SHORT);
      return;
    }

    setLoading(true);

    try {
      await register(email, password, token);
      setSuccess(true);
    } catch (err: any) {
      if (err.response?.data?.detail === 'REGISTER_USER_ALREADY_EXISTS') {
        setError(t('register.emailTaken', 'An account with this email already exists'));
      } else {
        setError(rateLimitMessage(err) ?? (err.response?.data?.detail ? apiErrorMessage(err) : t('register.failed', 'Registration failed. Please try again.')));
      }
    } finally {
      setLoading(false);
    }
  };

  // Show loading state while validating token
  if (validatingToken) {
    return (
      <AuthLayout title={t('register.validating.title', 'Validating invitation')} subtitle={t('login.pleaseWait', 'Please wait...')}>
        <div className="text-center py-8">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground">{t('register.validating.text', 'Validating your invitation...')}</p>
        </div>
      </AuthLayout>
    );
  }

  // Show error state if token validation failed
  if (error && !email) {
    return (
      <AuthLayout title={t('register.invalidTitle', 'Invalid invitation')} subtitle={error}>
        <div className="text-center py-8">
          <div className="mx-auto flex items-center justify-center h-12 w-12 rounded-full bg-destructive-subtle mb-4">
            <svg className="h-6 w-6 text-destructive-ink" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </div>
          <Link
            to="/login"
            className="text-primary hover:text-primary/80 font-medium"
          >
            {t('login.return', 'Return to login')}
          </Link>
        </div>
      </AuthLayout>
    );
  }

  if (success) {
    return (
      <AuthLayout title={t('register.done.title', 'Account created')} subtitle={t('register.done.subtitle', 'You can now log in with your credentials')}>
        <div className="text-center">
          <div className="mx-auto flex items-center justify-center h-12 w-12 rounded-full bg-success-subtle mb-4">
            <svg className="h-6 w-6 text-success-ink" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <Link
            to="/login"
            className="inline-flex justify-center py-2 px-4 border border-transparent rounded-md shadow-sm text-sm font-medium text-primary-foreground bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary"
          >
            {t('login.go', 'Go to login')}
          </Link>
        </div>
      </AuthLayout>
    );
  }

  const invitedAs = { role: <strong>{roleName(role)}</strong>, project: <strong>{projectName}</strong> };

  return (
    <AuthLayout title={t('register.title', 'Create your account')} subtitle={t('register.join', 'Join {{project}}', { project: projectName })}>
      <form className="space-y-6" onSubmit={handleSubmit}>
            {error && (
              <Callout variant="error">{error}</Callout>
            )}

            <Callout variant="info">
              {restrictedSiteCount != null ? (
                <Trans
                  i18nKey="register.invited.sites"
                  defaults="You've been invited as <role/> for <project/> with access to {{sites}}"
                  values={{
                    sites: t('register.invited.siteCount', {
                      count: restrictedSiteCount,
                      defaultValue_one: '{{count}} site',
                      defaultValue_other: '{{count}} sites',
                    }),
                  }}
                  components={invitedAs}
                />
              ) : projectName !== 'AddaxAI Connect' ? (
                <Trans
                  i18nKey="register.invited.project"
                  defaults="You've been invited as <role/> for <project/>"
                  components={invitedAs}
                />
              ) : (
                <Trans
                  i18nKey="register.invited.server"
                  defaults="You've been invited as <role/>"
                  components={invitedAs}
                />
              )}
            </Callout>

            <div>
              <label htmlFor="email" className="block text-sm font-medium text-foreground">
                {t('login.email', 'Email address')}
              </label>
              <div className="mt-1">
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  disabled
                  className="appearance-none block w-full px-3 py-2 border border-input rounded-md shadow-sm bg-muted text-foreground cursor-not-allowed"
                />
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {t('register.emailFixed', 'This email is from your invitation and cannot be changed')}
              </p>
            </div>

            <div>
              <label htmlFor="password" className="block text-sm font-medium text-foreground">
                {t('login.password', 'Password')}
              </label>
              <div className="mt-1 relative">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="appearance-none block w-full px-3 py-2 pr-10 border border-input rounded-md shadow-sm placeholder-muted-foreground focus:outline-none focus:ring-primary focus:border-primary"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-y-0 right-0 pr-3 flex items-center text-muted-foreground hover:text-foreground"
                >
                  {showPassword ? (
                    <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                    </svg>
                  ) : (
                    <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                    </svg>
                  )}
                </button>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {PASSWORD_HINT}
              </p>
            </div>

            <div>
              <label htmlFor="confirmPassword" className="block text-sm font-medium text-foreground">
                {t('register.confirmPassword', 'Confirm password')}
              </label>
              <div className="mt-1 relative">
                <input
                  id="confirmPassword"
                  name="confirmPassword"
                  type={showConfirmPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="appearance-none block w-full px-3 py-2 pr-10 border border-input rounded-md shadow-sm placeholder-muted-foreground focus:outline-none focus:ring-primary focus:border-primary"
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                  className="absolute inset-y-0 right-0 pr-3 flex items-center text-muted-foreground hover:text-foreground"
                >
                  {showConfirmPassword ? (
                    <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                    </svg>
                  ) : (
                    <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                    </svg>
                  )}
                </button>
              </div>
            </div>

            <div>
              <button
                type="submit"
                disabled={loading}
                className="w-full flex justify-center py-2 px-4 border border-transparent rounded-md shadow-sm text-sm font-medium text-primary-foreground bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? t('register.submitting', 'Creating account...') : t('register.submit', 'Create account')}
              </button>
            </div>
          </form>
    </AuthLayout>
  );
};
