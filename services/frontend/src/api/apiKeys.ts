/**
 * API keys API client. One set of calls for the keys of a project and for
 * the keys of the whole server (projectId null).
 */
import apiClient from './client';
import type { ApiKeyCreated, ApiKeyList } from './types';

const base = (projectId: number | null) =>
  projectId === null ? '/api/admin/api-keys' : `/api/projects/${projectId}/api-keys`;

export const apiKeyKeys = {
  list: (projectId: number | null) => ['api-keys', projectId ?? 'server'] as const,
};

export interface ApiKeyCreateRequest {
  name: string;
  scopes: string[];
  expires_in_days: number | null; // null: no expiry
}

export const apiKeysApi = {
  list: async (projectId: number | null): Promise<ApiKeyList> => {
    const response = await apiClient.get<ApiKeyList>(base(projectId));
    return response.data;
  },

  create: async (projectId: number | null, request: ApiKeyCreateRequest): Promise<ApiKeyCreated> => {
    const response = await apiClient.post<ApiKeyCreated>(base(projectId), request);
    return response.data;
  },

  revoke: async (projectId: number | null, keyId: number): Promise<void> => {
    await apiClient.delete(`${base(projectId)}/${keyId}`);
  },
};
