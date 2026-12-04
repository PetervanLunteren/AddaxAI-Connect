/**
 * Project integrations API client. EarthRanger (via Gundi), Sensing Clues
 * (via Central) and WildlifeNL.
 *
 * Project admins save what the integration needs (a Gundi API key, a Cluey
 * account and the group it posts into, or a WildlifeNL login), read the
 * connection's recorded state, remove it, and test it. A credential never
 * comes back from the server: for EarthRanger only the key's last
 * characters, for Sensing Clues the username and the group, for WildlifeNL
 * the email address.
 */
import apiClient from './client';
import type { ProjectChannel } from '../utils/channels';

export interface IntegrationStatus {
  is_configured: boolean;
  is_enabled: boolean;
  api_key_hint: string | null;
  group_id: number | null;
  group_name: string | null;
  username: string | null;
  health_status: 'healthy' | 'error' | null;
  last_health_check: string | null;
  last_sent_at: string | null;
  last_error: string | null;
  events_sent: number;
}

export interface SensingCluesConfig {
  username: string;
  password: string;
  group_id: number;
  group_name?: string;
}

/** The account fields on their own, before anything is saved. */
export interface SensingCluesAccount {
  username: string;
  password: string;
}

export interface SensingCluesGroup {
  id: number;
  name: string;
}

export const integrationsApi = {
  /** The recorded state of the project's integration of this kind. */
  status: async (projectId: number, kind: ProjectChannel): Promise<IntegrationStatus> => {
    const response = await apiClient.get<IntegrationStatus>(
      `/api/projects/${projectId}/integrations/${kind}`,
    );
    return response.data;
  },

  /** Forget the credential. The rules on the channel stay. */
  remove: async (projectId: number, kind: ProjectChannel): Promise<void> => {
    await apiClient.delete(`/api/projects/${projectId}/integrations/${kind}`);
  },

  /** The integration page's test button. The modal only shows success or the error. */
  test: async (projectId: number, kind: ProjectChannel): Promise<void> => {
    await apiClient.post(`/api/projects/${projectId}/integrations/${kind}/test`);
  },

  configureEarthRanger: async (projectId: number, apiKey: string): Promise<IntegrationStatus> => {
    const response = await apiClient.put<IntegrationStatus>(
      `/api/projects/${projectId}/integrations/earthranger`,
      { api_key: apiKey },
    );
    return response.data;
  },

  configureSensingClues: async (
    projectId: number, config: SensingCluesConfig,
  ): Promise<IntegrationStatus> => {
    const response = await apiClient.put<IntegrationStatus>(
      `/api/projects/${projectId}/integrations/sensingclues`,
      config,
    );
    return response.data;
  },

  /** The groups the account can post into, for the setup dropdown. Asked
   *  while the form is being filled, so the account travels in the body and
   *  nothing is stored. */
  listSensingCluesGroups: async (
    projectId: number, account: SensingCluesAccount,
  ): Promise<SensingCluesGroup[]> => {
    const response = await apiClient.post<{ groups: SensingCluesGroup[] }>(
      `/api/projects/${projectId}/integrations/sensingclues/groups`,
      account,
    );
    return response.data.groups;
  },

  /** The project's labels WildlifeNL knows, the only ones a WildlifeNL rule
   *  may name. Fails while the project is not connected. */
  wildlifeNLSpecies: async (projectId: number): Promise<string[]> => {
    const response = await apiClient.get<{ species: string[] }>(
      `/api/projects/${projectId}/integrations/wildlifenl/species`,
    );
    return response.data.species;
  },

  /** Ask WildlifeNL to email a login code to the address. Nothing is stored. */
  requestWildlifeNLCode: async (projectId: number, email: string): Promise<void> => {
    await apiClient.post(`/api/projects/${projectId}/integrations/wildlifenl/code`, { email });
  },

  /** Trade the emailed code for a login and save it. */
  configureWildlifeNL: async (
    projectId: number, email: string, code: string,
  ): Promise<IntegrationStatus> => {
    const response = await apiClient.put<IntegrationStatus>(
      `/api/projects/${projectId}/integrations/wildlifenl`,
      { email, code },
    );
    return response.data;
  },
};
