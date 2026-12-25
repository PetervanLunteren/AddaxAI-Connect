/**
 * Email verification page
 */
import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';
import { rateLimitMessage, verifyEmail } from '../api/auth';
import { AuthLayout } from '../components/AuthLayout';

export const VerifyEmail: React.FC = () => {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const [status, setStatus] = useState<'verifying' | 'success' | 'error'>('verifying');
  const [error, setError] = useState('');

  useEffect(() => {
    const token = searchParams.get('token');

    if (!token) {
      setStatus('error');
      setError(t('register.verify.noToken', 'Invalid verification link'));
      return;
    }

    const verify = async () => {
      try {
        await verifyEmail(token);
        setStatus('success');
      } catch (err: any) {
        setStatus('error');
        if (err.response?.data?.detail === 'VERIFY_USER_BAD_TOKEN') {
          setError(t('register.verify.badToken', 'Invalid or expired verification link'));
        } else if (err.response?.data?.detail === 'VERIFY_USER_ALREADY_VERIFIED') {
          setError(t('register.verify.already', 'This email is already verified'));
        } else {
          setError(rateLimitMessage(err) ?? t('register.verify.failed', 'Verification failed. Please try again.'));
        }
      }
    };

    verify();
  }, [searchParams]);

  if (status === 'verifying') {
    return (
      <AuthLayout title={t('register.verify.title', 'Verifying email')} subtitle={t('login.pleaseWait', 'Please wait...')}>
        <div className="text-center py-8">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground">{t('register.verify.busy', 'Verifying your email...')}</p>
        </div>
      </AuthLayout>
    );
  }

  if (status === 'success') {
    return (
      <AuthLayout title={t('register.verify.doneTitle', 'Email verified!')} subtitle={t('register.verify.doneSubtitle', 'You can now log in to your account')}>
        <div className="text-center py-8">
          <div className="mx-auto flex items-center justify-center h-12 w-12 rounded-full bg-success-subtle mb-4">
            <svg className="h-6 w-6 text-success-ink" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <p className="text-muted-foreground mb-6">
            {t('register.verify.done', 'Your email has been successfully verified.')}
          </p>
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

  return (
    <AuthLayout title={t('register.verify.failedTitle', 'Verification failed')} subtitle={error}>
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
};
