/**
 * Authentication API functions
 */
import { t } from 'i18next';
import apiClient from './client';
import { ProjectWithRole } from './types';

export interface LoginRequest {
  username: string; // FastAPI-Users uses 'username' field for email
  password: string;
}

export interface LoginToken {
  access_token: string;
  token_type: string;
  // Only after a login with a recovery code, how many unused ones are left
  recovery_codes_left?: number;
}

/**
 * The password was right, but the login is not done. Either a code is asked
 * (code_required), or a project requires two-factor login and this account
 * must set it up first (setup_required). The pending token is what the next
 * step sends back, it opens nothing else.
 */
export interface LoginTwoFactorStep {
  two_factor: 'code_required' | 'setup_required';
  pending_token: string;
}

export type LoginResponse = LoginToken | LoginTwoFactorStep;

export const isTwoFactorStep = (response: LoginResponse): response is LoginTwoFactorStep =>
  'two_factor' in response;

export interface TwoFactorSetup {
  key: string; // What a user types into the authenticator app
  otpauth_uri: string; // What the QR code holds
  email: string; // The account, for the file of recovery codes
}

export interface TwoFactorEnabled {
  recovery_codes: string[];
  access_token?: string; // Only when the setup was part of a login
}

export interface RegisterRequest {
  email: string;
  password: string;
  token: string; // Required invitation token
  language: string; // The language of this device, the account starts with it
}

export interface InviteTokenValidationResponse {
  // Number of sites a restricted viewer invitation is limited to,
  // null when the invitation is unrestricted
  restricted_site_count?: number | null;
  email: string;
  role: string;
  project_name: string | null;
}

export interface User {
  id: number;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  is_verified: boolean;
  two_factor_enabled: boolean;
  /** BCP 47 tag, one of LANGUAGES in i18n.ts */
  language: string;
}

export interface UserProjectsResponse {
  projects: ProjectWithRole[];
}

export interface ForgotPasswordRequest {
  email: string;
}

export interface ResetPasswordRequest {
  token: string;
  password: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface VerifyEmailRequest {
  token: string;
}

/**
 * Login with email and password
 */
export const login = async (email: string, password: string): Promise<LoginResponse> => {
  // FastAPI-Users expects application/x-www-form-urlencoded
  const params = new URLSearchParams();
  params.append('username', email); // FastAPI-Users expects 'username' field
  params.append('password', password);

  const response = await apiClient.post<LoginResponse>('/auth/login', params, {
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
    },
  });

  return response.data;
};

/**
 * Logout (client-side only - clear token)
 */
export const logout = async (): Promise<void> => {
  // FastAPI-Users doesn't have server-side logout for JWT
  // Just clear client-side token
  localStorage.removeItem('access_token');
  localStorage.removeItem('user');
};

/**
 * Validate invitation token
 */
export const validateInviteToken = async (token: string): Promise<InviteTokenValidationResponse> => {
  const response = await apiClient.get<InviteTokenValidationResponse>(`/auth/invite/validate?token=${token}`);
  return response.data;
};

/**
 * Register new user with invitation token
 */
export const register = async (email: string, password: string, token: string, language: string): Promise<User> => {
  const response = await apiClient.post<User>('/auth/register', {
    email,
    password,
    token,
    language,
  });

  return response.data;
};

/**
 * Get current user info
 */
export const getCurrentUser = async (): Promise<User> => {
  const response = await apiClient.get<User>('/users/me');
  return response.data;
};

/**
 * Save the language of the account that is logged in
 */
export const setLanguage = async (language: string): Promise<User> => {
  const response = await apiClient.put<User>('/users/me/language', { language });
  return response.data;
};

/**
 * Get current user's projects with roles
 */
export const getUserProjects = async (): Promise<ProjectWithRole[]> => {
  const response = await apiClient.get<UserProjectsResponse>('/users/me/projects');
  return response.data.projects;
};

/**
 * Verify email with token
 */
export const verifyEmail = async (token: string): Promise<User> => {
  const response = await apiClient.post<User>('/auth/verify', {
    token,
  });

  return response.data;
};

/**
 * Request password reset email
 */
export const forgotPassword = async (email: string): Promise<void> => {
  await apiClient.post('/auth/forgot-password', {
    email,
  });
};

/**
 * Reset password with token
 */
export const resetPassword = async (token: string, password: string): Promise<void> => {
  await apiClient.post('/auth/reset-password', {
    token,
    password,
  });
};

/**
 * Change password for authenticated user.
 *
 * The backend invalidates every other JWT for this user the instant the
 * password changes (it stamps password_changed_at and the JWT strategy
 * rejects any token issued before then). To keep the CURRENT browser
 * session usable, the response returns a fresh access_token; we swap it
 * into localStorage so the next request rides the new token instead of
 * the now-invalid old one.
 */
export const changePassword = async (currentPassword: string, newPassword: string): Promise<void> => {
  const response = await apiClient.post<{ access_token?: string; token_type?: string }>(
    '/auth/change-password',
    {
      current_password: currentPassword,
      new_password: newPassword,
    },
  );
  const newToken = response.data?.access_token;
  if (newToken) {
    localStorage.setItem('access_token', newToken);
  }
};

/**
 * Second step of a login, a code from the authenticator app or a recovery code
 */
export const loginWithCode = async (
  pendingToken: string,
  code: string,
  remember: boolean,
): Promise<LoginToken> => {
  const response = await apiClient.post<LoginToken>('/auth/login/two-factor', {
    pending_token: pendingToken,
    code,
    remember,
  });
  return response.data;
};

/**
 * Start a two-factor setup. With a pending token it is part of a login,
 * without one it is for the account that is logged in.
 */
export const setupTwoFactor = async (pendingToken?: string): Promise<TwoFactorSetup> => {
  const response = await apiClient.post<TwoFactorSetup>('/auth/two-factor/setup', {
    pending_token: pendingToken,
  });
  return response.data;
};

/**
 * Confirm a setup with a first code. Returns the recovery codes, this once.
 */
export const enableTwoFactor = async (code: string, pendingToken?: string): Promise<TwoFactorEnabled> => {
  const response = await apiClient.post<TwoFactorEnabled>('/auth/two-factor/enable', {
    code,
    pending_token: pendingToken,
  });
  return response.data;
};

/**
 * Switch two-factor login off, with a code
 */
export const disableTwoFactor = async (code: string): Promise<void> => {
  await apiClient.post('/auth/two-factor/disable', { code });
};

/**
 * The backend's code for an expired pending token. The login page goes back
 * to the password step on it.
 */
export const TWO_FACTOR_PENDING_EXPIRED = 'TWO_FACTOR_PENDING_EXPIRED';

/**
 * Why two-factor login is not a free choice for this account. One wording,
 * used by the setup at login, by the account dialog and for the API's refusal.
 */
export const TWO_FACTOR_SET_UP_TO_CONTINUE = t('twoFactor.setUpToContinue', 'One of your projects requires two-factor login. Set it up to continue.');
export const TWO_FACTOR_CANNOT_SWITCH_OFF = t('twoFactor.cannotSwitchOff', 'One of your projects requires two-factor login, so you cannot switch it off.');

const TWO_FACTOR_MESSAGES: Record<string, string> = {
  // One wording for a code from the app and for a recovery code, the field takes both
  TWO_FACTOR_BAD_CODE: t('twoFactor.badCode', 'That code is not right. Try again.'),
  [TWO_FACTOR_PENDING_EXPIRED]: t('twoFactor.tooLong', 'That took too long. Log in again.'),
  TWO_FACTOR_TOO_MANY_ATTEMPTS: t('twoFactor.tooManyCodes', 'Too many wrong codes. Wait 15 minutes and try again.'),
  TWO_FACTOR_UNAVAILABLE: t('twoFactor.unavailable', 'Two-factor login is not available right now. Try again in a minute.'),
  TWO_FACTOR_REQUIRED: TWO_FACTOR_CANNOT_SWITCH_OFF,
  TWO_FACTOR_ALREADY_ON: t('twoFactor.alreadyOn', 'Two-factor login is already on for this account.'),
  TWO_FACTOR_NOT_ON: t('twoFactor.notOn', 'Two-factor login is not on for this account.'),
  TWO_FACTOR_NO_SETUP: t('twoFactor.noSetup', 'Start the setup again.'),
  TWO_FACTOR_NOT_FOR_DEMO: t('twoFactor.notForDemo', 'The demo account cannot use two-factor login.'),
};

/**
 * The message for a call that was refused by a rate limit, or undefined for
 * any other failure. One place, so every login, register and password screen
 * says the same thing. The app answers 429. The web server in front of it,
 * which limits requests per address, answers 503.
 */
export const rateLimitMessage = (err: any): string | undefined => {
  const status = err?.response?.status;
  return status === 429 || status === 503
    ? t('login.tooManyRequests', 'Too many requests right now. Wait a minute and try again.')
    : undefined;
};

/**
 * The message to show for a failed two-factor call. One place, so the login
 * page and the account dialog say the same thing.
 */
export const twoFactorErrorMessage = (err: any): string => {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && TWO_FACTOR_MESSAGES[detail]) {
    return TWO_FACTOR_MESSAGES[detail];
  }
  return rateLimitMessage(err) ?? t('common.somethingWrong', 'Something went wrong. Try again.');
};
