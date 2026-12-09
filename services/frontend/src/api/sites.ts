/**
 * Site API endpoints.
 *
 * A site is a physical place that groups deployments (one camera at the site
 * for a time range). Reads are open to project members, writes need admin.
 */
import apiClient from './client';

export interface SiteListItem {
  id: number;
  uuid: string;
  name: string;
  latitude: number | null;
  longitude: number | null;
  habitat_type: string | null;
  camera_count: number;
  deployment_count: number;
  image_count: number;
  last_activity: string | null;
  tags: string[] | null;
  notes: string | null;
}

export interface BulkUpdateResponse {
  updated_count: number;
}

export interface DeploymentSummary {
  id: number;
  deployment_number: number;
  camera_id: number;
  camera_name: string | null;
  latitude: number | null;
  longitude: number | null;
  start_date: string | null;
  end_date: string | null;
  image_count: number;
}

export interface SiteDetail {
  id: number;
  uuid: string;
  name: string;
  latitude: number | null;
  longitude: number | null;
  habitat_type: string | null;
  notes: string | null;
  tags: string[] | null;
  camera_count: number;
  deployment_count: number;
  image_count: number;
  deployments: DeploymentSummary[];
}

export interface CreateSiteRequest {
  name: string;
  latitude: number;
  longitude: number;
  habitat_type?: string | null;
  notes?: string | null;
}

export interface UpdateSiteRequest {
  name?: string;
  habitat_type?: string | null;
  notes?: string | null;
  tags?: string[] | null;
}

// What happened to each row of an imported sites CSV.
export interface SiteImportResponse {
  success_count: number;
  failed_count: number;
  results: { row_number: number; name: string; success: boolean; error: string | null; site_id: number | null }[];
}

const base = (projectId: number) => `/api/projects/${projectId}/sites`;

export const sitesApi = {
  list: async (projectId: number): Promise<SiteListItem[]> => {
    const { data } = await apiClient.get(base(projectId));
    return data;
  },
  get: async (projectId: number, siteId: number): Promise<SiteDetail> => {
    const { data } = await apiClient.get(`${base(projectId)}/${siteId}`);
    return data;
  },
  create: async (projectId: number, body: CreateSiteRequest): Promise<SiteDetail> => {
    const { data } = await apiClient.post(base(projectId), body);
    return data;
  },
  importCsv: async (projectId: number, file: File): Promise<SiteImportResponse> => {
    const form = new FormData();
    form.append('file', file);
    const { data } = await apiClient.post(`${base(projectId)}/import-csv`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return data;
  },
  update: async (
    projectId: number,
    siteId: number,
    body: UpdateSiteRequest,
  ): Promise<SiteDetail> => {
    const { data } = await apiClient.patch(`${base(projectId)}/${siteId}`, body);
    return data;
  },
  merge: async (
    projectId: number,
    sourceSiteId: number,
    targetSiteId: number,
  ): Promise<SiteDetail> => {
    const { data } = await apiClient.post(`${base(projectId)}/${sourceSiteId}/merge`, {
      target_site_id: targetSiteId,
    });
    return data;
  },
  remove: async (projectId: number, siteId: number): Promise<void> => {
    await apiClient.delete(`${base(projectId)}/${siteId}`);
  },
  getTags: async (projectId: number): Promise<string[]> => {
    const { data } = await apiClient.get(`${base(projectId)}/tags`);
    return data;
  },
  bulkAddTags: async (
    projectId: number,
    siteIds: number[],
    tags: string[],
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/bulk-add-tags`, {
      site_ids: siteIds,
      tags,
    });
    return data;
  },
  bulkRemoveTags: async (
    projectId: number,
    siteIds: number[],
    tags: string[],
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/bulk-remove-tags`, {
      site_ids: siteIds,
      tags,
    });
    return data;
  },
  /** Rename a tag on every site in the project. Renaming onto an existing
   * tag merges the two. */
  renameTag: async (
    projectId: number,
    oldTag: string,
    newTag: string,
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/tags/rename`, {
      old_tag: oldTag,
      new_tag: newTag,
    });
    return data;
  },
  /** Remove a tag from every site in the project. */
  deleteTag: async (
    projectId: number,
    tag: string,
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/tags/delete`, {
      tag,
    });
    return data;
  },
  bulkSetNotes: async (
    projectId: number,
    siteIds: number[],
    notes: string,
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/bulk-set-notes`, {
      site_ids: siteIds,
      notes,
    });
    return data;
  },
  bulkSetHabitat: async (
    projectId: number,
    siteIds: number[],
    habitatType: string,
  ): Promise<BulkUpdateResponse> => {
    const { data } = await apiClient.post(`${base(projectId)}/bulk-set-habitat`, {
      site_ids: siteIds,
      habitat_type: habitatType,
    });
    return data;
  },
};
