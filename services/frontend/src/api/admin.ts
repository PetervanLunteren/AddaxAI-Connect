/**
 * Admin API client
 */
import apiClient from './client';
import type {
  UserWithMemberships,
  AddServerAdminRequest,
  AddServerAdminResponse,
  RemoveServerAdminResponse,
  TelegramConfig,
  TelegramConfigureRequest,
  ServerSettings,
  ClassificationThresholds,
} from './types';

export const adminApi = {
  /**
   * Get all users with their project memberships
   */
  listUsers: async (): Promise<UserWithMemberships[]> => {
    const response = await apiClient.get<UserWithMemberships[]>('/api/admin/users');
    return response.data;
  },

  /**
   * Add a server admin (unified invite/promote)
   */
  addServerAdmin: async (data: AddServerAdminRequest): Promise<AddServerAdminResponse> => {
    const response = await apiClient.post<AddServerAdminResponse>('/api/admin/server-admins/add', data);
    return response.data;
  },

  /**
   * Switch two-factor login off for any user, for example after a lost
   * phone (server admin only)
   */
  resetUserTwoFactor: async (userId: number): Promise<{ message: string }> => {
    const response = await apiClient.post<{ message: string }>(
      `/api/admin/users/${userId}/reset-two-factor`
    );
    return response.data;
  },

  /**
   * Remove a server admin (demote to regular user)
   */
  removeServerAdmin: async (userId: number): Promise<RemoveServerAdminResponse> => {
    const response = await apiClient.delete<RemoveServerAdminResponse>(
      `/api/admin/server-admins/${userId}`
    );
    return response.data;
  },

  /**
   * Cancel a pending invitation
   */
  cancelInvitation: async (invitationId: number): Promise<{ message: string; email: string }> => {
    const response = await apiClient.delete<{ message: string; email: string }>(
      `/api/admin/invitations/${invitationId}`
    );
    return response.data;
  },

  // Telegram Configuration
  /**
   * Get Telegram configuration
   */
  getTelegramConfig: async (): Promise<TelegramConfig> => {
    const response = await apiClient.get<TelegramConfig>('/api/admin/telegram/config');
    return response.data;
  },

  /**
   * Get Telegram status (any authenticated user)
   */
  getTelegramStatus: async (): Promise<{
    is_configured: boolean;
    bot_username: string | null;
    admin_email: string | null;
  }> => {
    const response = await apiClient.get('/api/admin/telegram/status');
    return response.data;
  },

  /**
   * Configure Telegram bot
   */
  configureTelegram: async (data: TelegramConfigureRequest): Promise<TelegramConfig> => {
    const response = await apiClient.post<TelegramConfig>('/api/admin/telegram/configure', data);
    return response.data;
  },

  /**
   * Remove Telegram configuration
   */
  unconfigureTelegram: async (): Promise<void> => {
    await apiClient.delete('/api/admin/telegram');
  },

  /**
   * Send test Telegram message
   */
  sendTestTelegramMessage: async (chatId: string, message: string): Promise<{ message: string }> => {
    const response = await apiClient.post<{ message: string }>('/api/admin/telegram/test-message', {
      chat_id: chatId,
      message
    });
    return response.data;
  },

  // Server Settings
  /**
   * Get server-wide settings (server admin only)
   */
  getServerSettings: async (): Promise<ServerSettings> => {
    const response = await apiClient.get<ServerSettings>('/api/admin/server-settings');
    return response.data;
  },

  /**
   * Update server-wide settings (server admin only)
   */
  updateServerSettings: async (data: Partial<ServerSettings>): Promise<ServerSettings> => {
    const response = await apiClient.patch<ServerSettings>('/api/admin/server-settings', data);
    return response.data;
  },

  /**
   * Check server setup status for project creation prerequisites
   */
  getSetupStatus: async (): Promise<{ timezone: boolean; telegram: boolean; ready: boolean }> => {
    const response = await apiClient.get('/api/admin/setup-status');
    return response.data;
  },

  /**
   * Update detection confidence threshold for a project
   */
  updateDetectionThreshold: async (
    projectId: number,
    threshold: number
  ): Promise<{
    project_id: number;
    project_name: string;
    detection_threshold: number;
    message: string;
  }> => {
    const response = await apiClient.patch<{
      project_id: number;
      project_name: string;
      detection_threshold: number;
      message: string;
    }>(`/api/admin/projects/${projectId}/detection-threshold`, {
      detection_threshold: threshold,
    });
    return response.data;
  },

  updateClassificationThresholds: async (
    projectId: number,
    thresholds: ClassificationThresholds,
  ): Promise<{
    project_id: number;
    project_name: string;
    classification_thresholds: ClassificationThresholds;
  }> => {
    const response = await apiClient.patch<{
      project_id: number;
      project_name: string;
      classification_thresholds: ClassificationThresholds;
    }>(`/api/admin/projects/${projectId}/classification-thresholds`, thresholds);
    return response.data;
  },
};
