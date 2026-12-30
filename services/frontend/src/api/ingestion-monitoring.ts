/**
 * API client for ingestion monitoring endpoints
 */
import apiClient from './client';

export interface RejectedFile {
  id: number;
  filename: string;  // original camera filename
  reason: string;
  details: string | null;
  device_id: string | null;
  project_id: number | null;
  filepath: string;  // where the bytes sit now, under rejected/
  size_bytes: number | null;
  rejected_at: string;  // ISO 8601, server wall-clock
  captured_at: string | null;  // camera clock, naive ISO
  exif_metadata: Record<string, any> | null;
  preview: 'image' | 'text' | null;  // which preview the server offers
}

export interface RejectedFileText {
  text: string;
  truncated: boolean;  // the file is longer than what is shown
}

export interface RejectedFilesResponse {
  total_count: number;
  by_reason: Record<string, RejectedFile[]>;
}

export interface BulkActionResponse {
  success_count: number;
  failed_count: number;
  errors: string[];
}

/**
 * Get all rejected files grouped by rejection reason (server admin only)
 */
export const getRejectedFiles = async (): Promise<RejectedFilesResponse> => {
  const response = await apiClient.get<RejectedFilesResponse>(
    '/api/ingestion-monitoring/rejected-files'
  );
  return response.data;
};

/**
 * The start of a rejected text file, such as a daily report (server admin only)
 */
export const getRejectedFileText = async (id: number): Promise<RejectedFileText> => {
  const response = await apiClient.get<RejectedFileText>(
    `/api/ingestion-monitoring/rejected-files/${id}/text`
  );
  return response.data;
};

/**
 * Delete rejected files by row id (server admin only)
 */
export const deleteRejectedFiles = async (ids: number[]): Promise<BulkActionResponse> => {
  const response = await apiClient.post<BulkActionResponse>(
    '/api/ingestion-monitoring/rejected-files/delete',
    { ids }
  );
  return response.data;
};

/**
 * Move rejected files back into the upload tree for reprocessing, by row id
 * (server admin only)
 */
export const reprocessRejectedFiles = async (ids: number[]): Promise<BulkActionResponse> => {
  const response = await apiClient.post<BulkActionResponse>(
    '/api/ingestion-monitoring/rejected-files/reprocess',
    { ids }
  );
  return response.data;
};

export interface UploadFile {
  filename: string;
  filepath: string;
  size_bytes: number;
  timestamp: number;
}

export interface UploadFilesResponse {
  total_count: number;
  files: UploadFile[];
}

/**
 * Get files currently in the uploads folder awaiting processing (server admin only)
 */
export const getUploadFiles = async (): Promise<UploadFilesResponse> => {
  const response = await apiClient.get<UploadFilesResponse>(
    '/api/ingestion-monitoring/upload-files'
  );
  return response.data;
};

// Uploads directory tree

export interface TreeNode {
  name: string;
  type: 'file' | 'directory';
  path: string;
  size_bytes?: number;
  modified_at?: number;
  children?: TreeNode[];
}

export interface UploadsTreeResponse {
  tree: TreeNode[];
  total_files: number;
  total_dirs: number;
  total_size_bytes: number;
}

/**
 * Get the recursive directory tree of the uploads folder (server admin only)
 */
export const getUploadsTree = async (): Promise<UploadsTreeResponse> => {
  const response = await apiClient.get<UploadsTreeResponse>(
    '/api/ingestion-monitoring/uploads-tree'
  );
  return response.data;
};

/**
 * Delete a single file from the uploads directory (server admin only)
 */
export const deleteUploadFile = async (filepath: string): Promise<void> => {
  await apiClient.post('/api/ingestion-monitoring/uploads-tree/delete', { filepath });
};
