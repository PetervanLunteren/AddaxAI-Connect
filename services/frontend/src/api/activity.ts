/**
 * Activity log API client. One call for the log of a project and for the
 * log of the whole server (projectId null).
 */
import apiClient from './client';
import type { ActivityPage } from './types';

export interface ActivityFilters {
  /** The type of action, the part of the code before the dot. */
  group?: string;
  search?: string;
  since?: string; // ISO instants
  until?: string;
  /** Server page only: the lines of one project. */
  project_id?: string;
}

export const activityKeys = {
  list: (projectId: number | null, filters: ActivityFilters) =>
    ['activity', projectId ?? 'server', filters] as const,
};

export const activityApi = {
  /** The newest lines first. beforeId asks for the page below that line. */
  list: async (projectId: number | null, filters: ActivityFilters, beforeId?: number): Promise<ActivityPage> => {
    const url = projectId === null ? '/api/admin/activity' : `/api/projects/${projectId}/activity`;
    const response = await apiClient.get<ActivityPage>(url, { params: { ...filters, before_id: beforeId } });
    return response.data;
  },
};
