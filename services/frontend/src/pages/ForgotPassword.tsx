/**
 * Forgot password page
 */
import React, { useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { forgotPassword, rateLimitMessage } from '../api/auth';
import { AuthLayout } from '../components/AuthLayout';
import { Callout } from '../components/ui/Callout';

export const ForgotPassword: React.FC = () => {
  const { t } = useTranslation();
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      await forgotPassword(email);
      setSuccess(true);
    } catch (err: any) {
      setError(rateLimitMessage(err) ?? t('password.forgot.failed', 'Failed to send reset email. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  if (success) {
    return (
      <AuthLayout title={t('password.forgot.sentTitle', 'Check your email')} subtitle={t('password.forgot.sentSubtitle', 'The reset link will expire in 1 hour')}>
        <div className="text-center">
          <div className="mx-auto flex items-center justify-center h-12 w-12 rounded-full bg-success-subtle mb-4">
            <svg className="h-6 w-6 text-success-ink" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <p className="text-muted-foreground mb-6">
            <Trans
              i18nKey="password.forgot.sent"
              defaults="If an account exists with <email/>, password reset instructions have been sent."
              components={{ email: <strong>{email}</strong> }}
            />
          </p>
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

  return (
    <AuthLayout title={t('password.forgot.title', 'Reset your password')} subtitle={t('password.forgot.subtitle', 'Enter your email to receive a reset link')}>
      <form className="space-y-6" onSubmit={handleSubmit}>
            {error && (
              <Callout variant="error">{error}</Callout>
            )}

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
                  onChange={(e) => setEmail(e.target.value)}
                  className="appearance-none block w-full px-3 py-2 border border-input rounded-md shadow-sm placeholder-muted-foreground focus:outline-none focus:ring-primary focus:border-primary"
                />
              </div>
            </div>

            <div>
              <button
                type="submit"
                disabled={loading}
                className="w-full flex justify-center py-2 px-4 border border-transparent rounded-md shadow-sm text-sm font-medium text-primary-foreground bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? t('password.forgot.sending', 'Sending...') : t('password.forgot.submit', 'Send reset link')}
              </button>
            </div>
          </form>

          <div className="mt-6 text-center">
            <Link to="/login" className="text-sm text-primary hover:text-primary/80 font-medium">
              {t('login.back', 'Back to login')}
            </Link>
          </div>
    </AuthLayout>
  );
};
