/**
 * Image admin API endpoints
 */
import apiClient from './client';
import type { PaginatedResponse } from './types';

/** One row of the Curation table. */
export interface AdminImageListItem {
  uuid: string;
  filename: string;
  camera_id: number;
  camera_name: string | null;
  site_name: string | null;
  captured_at: string;
  status: string;
  thumbnail_url: string | null;
  is_verified: boolean;
  is_hidden: boolean;
}

export interface AdminImageFilterParams {
  camera_id?: number;
  site_id?: string;  // comma-separated site IDs
  start_date?: string;
  end_date?: string;
  species?: string;
  verified?: string;
  hidden?: string;
  search?: string;
  tags?: string;
  liked?: string;
  needs_review?: string;
  origin?: string;
  bulk_upload_job?: string;
  min_detection_confidence?: number;
  max_detection_confidence?: number;
  min_classification_confidence?: number;
  max_classification_confidence?: number;
}

export interface AdminImageListFilters extends AdminImageFilterParams {
  project_id: number;
  page?: number;
  limit?: number;
  sort_by?: string;
  sort_dir?: string;
}

export interface EmptiedSite {
  id: number;
  name: string;
}

export interface BulkActionResponse {
  success_count: number;
  failed_count: number;
  errors: string[];
  // Sites a delete left without cameras or images; the UI offers to delete them.
  emptied_sites?: EmptiedSite[];
}

/**
 * Bulk action target. Either an explicit uuid list (per-page selection)
 * or a filter set that the backend resolves on the fly (select all
 * matching across pages).
 */
export type BulkActionTarget =
  | { image_uuids: string[]; filters?: undefined }
  | { filters: AdminImageFilterParams; image_uuids?: undefined };

export const imageAdminApi = {
  getAll: async (filters: AdminImageListFilters): Promise<PaginatedResponse<AdminImageListItem>> => {
    const response = await apiClient.get<PaginatedResponse<AdminImageListItem>>('/api/admin/images', {
      params: filters,
    });
    return response.data;
  },

  bulkHide: async (projectId: number, target: BulkActionTarget): Promise<BulkActionResponse> => {
    const response = await apiClient.post<BulkActionResponse>(
      '/api/admin/images/hide',
      target,
      { params: { project_id: projectId } },
    );
    return response.data;
  },

  bulkUnhide: async (projectId: number, target: BulkActionTarget): Promise<BulkActionResponse> => {
    const response = await apiClient.post<BulkActionResponse>(
      '/api/admin/images/unhide',
      target,
      { params: { project_id: projectId } },
    );
    return response.data;
  },

  // keepRecords replaces the photo files with the privacy placeholder and
  // keeps the rows, instead of deleting everything.
  bulkDelete: async (
    projectId: number,
    target: BulkActionTarget,
    keepRecords = false,
  ): Promise<BulkActionResponse> => {
    const response = await apiClient.post<BulkActionResponse>(
      '/api/admin/images/delete',
      { ...target, keep_records: keepRecords },
      { params: { project_id: projectId } },
    );
    return response.data;
  },

  /**
   * Ask for a download of the selection as a zip. The server checks it and
   * returns the address of the zip, which works once, within ten minutes,
   * with the number of photos and about how large the zip will be. The
   * browser then downloads it as a normal file: the zip can be many
   * gigabytes, so it must never pass through the page's memory.
   */
  downloadTicket: async (
    projectId: number,
    target: BulkActionTarget,
  ): Promise<{ url: string; count: number; estimatedBytes: number | null }> => {
    const response = await apiClient.post<{ ticket: string; count: number; estimated_bytes: number | null }>(
      '/api/admin/images/download-ticket',
      target,
      { params: { project_id: projectId } },
    );
    return {
      url: `${apiClient.defaults.baseURL ?? ''}/api/admin/images/download/${response.data.ticket}`,
      count: response.data.count,
      estimatedBytes: response.data.estimated_bytes,
    };
  },
};
