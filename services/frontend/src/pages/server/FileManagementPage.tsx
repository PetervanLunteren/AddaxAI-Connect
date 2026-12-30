/**
 * File Management Page
 *
 * Upload files to FTPS and manage rejected files in one place
 */
import React, { useState, useMemo, useCallback } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import { useDropzone } from 'react-dropzone';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  XCircle,
  Loader2,
  FileText,
  Image as ImageIcon,
  RefreshCw,
  AlertTriangle,
  Trash2,
  ArrowUpCircle,
  Folder,
} from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../../components/ui/Dialog';
import { useToast } from '../../components/ui/Toaster';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';
import { formatDateTime } from '../../utils/datetime';
import { rejectionReasonLabel } from '../../utils/rejectionReason';
import { apiErrorMessage } from '../../api/client';
import { uploadFile } from '../../api/devtools';
import {
  getRejectedFiles,
  deleteRejectedFiles,
  reprocessRejectedFiles,
  getUploadFiles,
  getUploadsTree,
  deleteUploadFile,
  type RejectedFile,
  type TreeNode as TreeNodeData,
} from '../../api/ingestion-monitoring';
import { formatFileSize } from '../../utils/file-size';
import { RejectedFilePreview } from '../../components/RejectedFilePreview';

interface FileUploadStatus {
  filename: string;
  status: 'pending' | 'uploading' | 'success' | 'error';
  message?: string;
}

type SortField = 'filename' | 'reason' | 'device_id' | 'size_bytes' | 'rejected_at';
type SortDirection = 'asc' | 'desc';

/**
 * Recursive tree node for the upload directory viewer.
 */
function UploadTreeNode({
  node,
  depth,
  onDelete,
}: {
  node: TreeNodeData;
  depth: number;
  onDelete: (path: string, name: string) => void;
}) {
  const { t } = useTranslation();
  const paddingLeft = depth * 20;

  const formatRelativeTime = (unixTimestamp: number): string => {
    const seconds = Math.floor(Date.now() / 1000 - unixTimestamp);
    if (seconds < 60) return t('fileManagement.ago.seconds', '{{number}}s ago', { number: seconds });
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return t('fileManagement.ago.minutes', '{{number}}m ago', { number: minutes });
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return t('fileManagement.ago.hours', '{{number}}h ago', { number: hours });
    const days = Math.floor(hours / 24);
    return t('fileManagement.ago.days', '{{number}}d ago', { number: days });
  };

  if (node.type === 'directory') {
    return (
      <>
        <div className="flex items-center py-1" style={{ paddingLeft }}>
          <Folder className="h-4 w-4 mr-2 text-primary shrink-0" />
          <span className="text-foreground">{node.name}/</span>
        </div>
        {node.children?.map((child) => (
          <UploadTreeNode key={child.path} node={child} depth={depth + 1} onDelete={onDelete} />
        ))}
      </>
    );
  }

  return (
    <div className="flex items-center py-1 group" style={{ paddingLeft }}>
      <FileText className="h-4 w-4 mr-2 text-muted-foreground shrink-0" />
      <span className="text-foreground truncate">{node.name}</span>
      <span className="ml-auto flex items-center gap-3 text-muted-foreground text-xs shrink-0 pl-4">
        {node.size_bytes != null && <span>{formatFileSize(node.size_bytes)}</span>}
        {node.modified_at != null && <span>{formatRelativeTime(node.modified_at)}</span>}
        <button
          onClick={() => onDelete(node.path, node.name)}
          className="opacity-0 group-hover:opacity-100 transition-opacity text-muted-foreground hover:text-destructive"
          title={t('fileManagement.deleteFile.title', 'Delete file')}
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      </span>
    </div>
  );
}


export const FileManagementPage: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();

  // Upload state
  const [fileStatuses, setFileStatuses] = useState<FileUploadStatus[]>([]);

  // Rejected files state
  const [selectedFile, setSelectedFile] = useState<RejectedFile | null>(null);
  const [showDetailsModal, setShowDetailsModal] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState<Set<number>>(new Set());
  const [sortField, setSortField] = useState<SortField>('rejected_at');
  const [sortDirection, setSortDirection] = useState<SortDirection>('desc');
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [showReprocessConfirm, setShowReprocessConfirm] = useState(false);

  // Upload logic
  const uploadFiles = async (files: File[]) => {
    const initialStatuses: FileUploadStatus[] = files.map(file => ({
      filename: file.name,
      status: 'pending' as const,
    }));
    setFileStatuses(initialStatuses);

    for (let i = 0; i < files.length; i++) {
      const file = files[i];

      setFileStatuses(prev =>
        prev.map((status, idx) =>
          idx === i ? { ...status, status: 'uploading' as const } : status
        )
      );

      try {
        const result = await uploadFile(file);
        setFileStatuses(prev =>
          prev.map((status, idx) =>
            idx === i ? { ...status, status: 'success' as const, message: result.message } : status
          )
        );
      } catch (error) {
        setFileStatuses(prev =>
          prev.map((status, idx) =>
            idx === i
              ? { ...status, status: 'error' as const, message: apiErrorMessage(error) }
              : status
          )
        );
      }
    }

    setTimeout(() => {
      setFileStatuses([]);
    }, 10000);
  };

  const onDrop = useCallback(
    (acceptedFiles: File[]) => {
      if (acceptedFiles.length > 0) {
        uploadFiles(acceptedFiles);
      }
    },
    []
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'image/jpeg': ['.jpg', '.jpeg'],
      'text/plain': ['.txt'],
    },
    multiple: true,
  });

  // Rejected files queries
  const { data: rejectedFilesData, isLoading, refetch: refetchFiles } = useQuery({
    queryKey: ['rejected-files'],
    queryFn: getRejectedFiles,
    refetchInterval: 30000,
  });

  const { data: uploadFilesData, refetch: refetchUploads } = useQuery({
    queryKey: ['upload-files'],
    queryFn: getUploadFiles,
    refetchInterval: 30000,
  });

  // Upload directory tree state
  const [deleteFilePath, setDeleteFilePath] = useState<string | null>(null);
  const [deleteFileName, setDeleteFileName] = useState<string>('');

  const { data: uploadsTreeData, isLoading: isTreeLoading, refetch: refetchTree } = useQuery({
    queryKey: ['uploads-tree'],
    queryFn: getUploadsTree,
  });

  const deleteUploadFileMutation = useMutation({
    mutationFn: deleteUploadFile,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['uploads-tree'] });
      setDeleteFilePath(null);
    },
    onError: (error) => {
      toast.error(t('fileManagement.deleteFile.failed', 'Failed to delete file, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // The Cameras page and the camera panel show these rows too (count and
  // list), and their cache lives five minutes. Drop all three together.
  const invalidateRejections = () => {
    queryClient.invalidateQueries({ queryKey: ['rejected-files'] });
    queryClient.invalidateQueries({ queryKey: ['cameras'] });
    queryClient.invalidateQueries({ queryKey: ['camera-rejections'] });
  };

  const deleteMutation = useMutation({
    mutationFn: deleteRejectedFiles,
    onSuccess: (result) => {
      invalidateRejections();
      setSelectedFiles(new Set());
      setShowDeleteConfirm(false);
      if (result.errors.length > 0) {
        toast.error(t('fileManagement.delete.doneWithErrors', {
          count: result.success_count,
          errors: result.errors.join(', '),
          defaultValue_one: 'Deleted {{count}} file with errors: {{errors}}',
          defaultValue_other: 'Deleted {{count}} files with errors: {{errors}}',
        }));
      } else {
        toast.success(t('fileManagement.delete.done', {
          count: result.success_count,
          defaultValue_one: 'Deleted {{count}} file',
          defaultValue_other: 'Deleted {{count}} files',
        }));
      }
    },
    onError: (error) => {
      toast.error(t('fileManagement.delete.failed', 'Failed to delete files, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const reprocessMutation = useMutation({
    mutationFn: reprocessRejectedFiles,
    onSuccess: (result) => {
      invalidateRejections();
      setSelectedFiles(new Set());
      setShowReprocessConfirm(false);
      if (result.errors.length > 0) {
        toast.error(t('fileManagement.reprocess.doneWithErrors', {
          count: result.success_count,
          errors: result.errors.join(', '),
          defaultValue_one: 'Reprocessed {{count}} file with errors: {{errors}}',
          defaultValue_other: 'Reprocessed {{count}} files with errors: {{errors}}',
        }));
      } else {
        toast.success(t('fileManagement.reprocess.done', {
          count: result.success_count,
          defaultValue_one: 'Reprocessed {{count}} file',
          defaultValue_other: 'Reprocessed {{count}} files',
        }));
      }
    },
    onError: (error) => {
      toast.error(t('fileManagement.reprocess.failed', 'Failed to reprocess files, {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  const allFiles = useMemo(() => {
    if (!rejectedFilesData) return [];
    return Object.values(rejectedFilesData.by_reason).flat();
  }, [rejectedFilesData]);

  const sortedFiles = useMemo(() => {
    const sorted = [...allFiles];
    sorted.sort((a, b) => {
      let aVal: any = a[sortField];
      let bVal: any = b[sortField];

      if (aVal === null || aVal === undefined) aVal = '';
      if (bVal === null || bVal === undefined) bVal = '';

      if (sortDirection === 'asc') {
        return aVal > bVal ? 1 : aVal < bVal ? -1 : 0;
      } else {
        return aVal < bVal ? 1 : aVal > bVal ? -1 : 0;
      }
    });
    return sorted;
  }, [allFiles, sortField, sortDirection]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortDirection('asc');
    }
  };

  const handleRowClick = (file: RejectedFile, event: React.MouseEvent) => {
    if ((event.target as HTMLElement).closest('input[type="checkbox"]')) { // eslint-disable-line i18next/no-literal-string
      return;
    }
    setSelectedFile(file);
    setShowDetailsModal(true);
  };

  const handleSelectFile = (id: number) => {
    const newSelection = new Set(selectedFiles);
    if (newSelection.has(id)) {
      newSelection.delete(id);
    } else {
      newSelection.add(id);
    }
    setSelectedFiles(newSelection);
  };

  const handleSelectAll = () => {
    if (selectedFiles.size === sortedFiles.length) {
      setSelectedFiles(new Set());
    } else {
      setSelectedFiles(new Set(sortedFiles.map((f) => f.id)));
    }
  };

  const handleDelete = () => {
    deleteMutation.mutate(Array.from(selectedFiles));
  };

  const handleReprocess = () => {
    reprocessMutation.mutate(Array.from(selectedFiles));
  };

  const treeFiles = (count: number) => t('fileManagement.tree.files', {
    count,
    defaultValue_one: '{{count}} file',
    defaultValue_other: '{{count}} files',
  });

  return (
    <ServerPageLayout
      title={t('fileManagement.title', 'File management')}
      description={t('fileManagement.description', 'Upload and monitor files for processing')}
    >
      {/* Card 1: Upload files */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>{t('fileManagement.upload.title', 'Upload files')}</CardTitle>
          <CardDescription>
            {t('fileManagement.upload.help', 'Upload image files (.jpg) and daily report text files (.txt) directly to the FTPS ingestion folder.')}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div
            {...getRootProps()}
            className={`border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors ${
              isDragActive
                ? 'border-primary bg-primary/5'
                : 'border-border hover:border-primary/50 hover:bg-accent/50'
            }`}
          >
            <input {...getInputProps()} />
            <div className="flex flex-col items-center space-y-3">
              <div className="flex space-x-2">
                <ImageIcon className="h-6 w-6 text-muted-foreground" />
                <FileText className="h-6 w-6 text-muted-foreground" />
              </div>
              <p className="text-sm font-medium">
                {isDragActive
                  ? t('fileManagement.upload.dropActive', 'Drop files here...')
                  : t('fileManagement.upload.drop', 'Drop files here, or click to select')}
              </p>
            </div>
          </div>

          {/* Upload status table */}
          {fileStatuses.length > 0 && (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b">
                    <th className="text-left py-2 px-2">{t('fileManagement.upload.file', 'File')}</th>
                    <th className="text-left py-2 px-2">{t('fileManagement.upload.status', 'Status')}</th>
                    <th className="text-left py-2 px-2 hidden sm:table-cell">{t('fileManagement.upload.message', 'Message')}</th>
                  </tr>
                </thead>
                <tbody>
                  {fileStatuses.map((fileStatus, idx) => (
                    <tr key={idx} className="border-b last:border-0">
                      <td className="py-2 px-2 font-medium break-all">{fileStatus.filename}</td>
                      <td className="py-2 px-2">
                        {fileStatus.status === 'pending' && (
                          <span className="text-muted-foreground">{t('fileManagement.upload.pending', 'Pending...')}</span>
                        )}
                        {fileStatus.status === 'uploading' && (
                          <div className="flex items-center space-x-2">
                            <Loader2 className="h-4 w-4 animate-spin" />
                            <span>{t('fileManagement.upload.uploading', 'Uploading...')}</span>
                          </div>
                        )}
                        {fileStatus.status === 'success' && (
                          <div className="flex items-center space-x-2 text-success-ink">
                            <CheckCircle2 className="h-4 w-4" />
                            <span>{t('fileManagement.upload.success', 'Success')}</span>
                          </div>
                        )}
                        {fileStatus.status === 'error' && (
                          <div className="flex items-center space-x-2 text-destructive-ink">
                            <XCircle className="h-4 w-4" />
                            <span>{t('fileManagement.upload.failed', 'Failed')}</span>
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-2 text-muted-foreground hidden sm:table-cell">
                        {fileStatus.message || '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Card 2: Rejected files */}
      <Card className="mb-6">
        <CardHeader>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-2">
              <CardTitle>{t('fileManagement.rejected.title', 'Rejected files')}</CardTitle>
              <CardDescription>
                {t('fileManagement.rejected.help', 'Files rejected by the ingestion pipeline. Rejected files older than 30 days are automatically deleted daily at midnight UTC.')}
                {uploadFilesData && uploadFilesData.total_count > 0 && (
                  <>
                    {' '}
                    <span className="font-medium text-warning-ink">
                      {t('fileManagement.rejected.waiting', {
                        count: uploadFilesData.total_count,
                        defaultValue_one: '{{count}} file waiting in the uploads folder.',
                        defaultValue_other: '{{count}} files waiting in the uploads folder.',
                      })}
                    </span>
                  </>
                )}
              </CardDescription>
            </div>
            <Button onClick={() => { refetchFiles(); refetchUploads(); }} variant="outline" size="sm" className="shrink-0 self-start sm:self-auto">
              <RefreshCw className="h-4 w-4 mr-2" />
              {t('server.refresh', 'Refresh')}
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          <div className="border rounded-lg">
            {isLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
              </div>
            ) : !rejectedFilesData ? (
              <div className="py-6 text-center">
                <p className="text-muted-foreground">{t('fileManagement.rejected.failed', 'Failed to load rejected files')}</p>
              </div>
            ) : rejectedFilesData.total_count === 0 ? (
              <div className="py-6 text-center">
                <CheckCircle2 className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
                <p className="text-muted-foreground">{t('fileManagement.rejected.empty', 'No rejected files')}</p>
              </div>
            ) : (
              <>
                {/* Summary stats */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 m-4">
                  <div className="border rounded-lg p-4">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm text-muted-foreground">{t('fileManagement.rejected.total', 'Total rejected')}</p>
                        <p className="text-2xl font-bold">{rejectedFilesData.total_count}</p>
                      </div>
                      <AlertTriangle className="h-8 w-8 text-warning-ink" />
                    </div>
                  </div>
                  <div className="border rounded-lg p-4">
                    <p className="text-sm text-muted-foreground">{t('fileManagement.rejected.reasons', 'Rejection reasons')}</p>
                    <p className="text-2xl font-bold">{Object.keys(rejectedFilesData.by_reason).length}</p>
                  </div>
                  <div className="border rounded-lg p-4">
                    <p className="text-sm text-muted-foreground">{t('fileManagement.rejected.selected', 'Selected')}</p>
                    <p className="text-2xl font-bold">{selectedFiles.size}</p>
                  </div>
                </div>

                {/* Bulk actions toolbar */}
                {selectedFiles.size > 0 && (
                  <div className="border rounded-lg p-3 mx-4 mb-4">
                    <div className="flex items-center justify-between flex-wrap gap-2">
                      <p className="text-sm font-medium">
                        {t('fileManagement.rejected.selectedCount', {
                          count: selectedFiles.size,
                          defaultValue_one: '{{count}} file selected',
                          defaultValue_other: '{{count}} files selected',
                        })}
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setShowReprocessConfirm(true)}
                          disabled={reprocessMutation.isPending}
                        >
                          <ArrowUpCircle className="h-4 w-4 mr-2" />
                          {t('fileManagement.reprocess.action', 'Reprocess')}
                        </Button>
                        <Button
                          variant="destructive"
                          size="sm"
                          onClick={() => setShowDeleteConfirm(true)}
                          disabled={deleteMutation.isPending}
                        >
                          <Trash2 className="h-4 w-4 mr-2" />
                          {t('common.delete', 'Delete')}
                        </Button>
                      </div>
                    </div>
                  </div>
                )}

                {/* Rejected files table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b">
                        <th className="text-left py-2 px-2 w-8">
                          <input
                            type="checkbox"
                            checked={sortedFiles.length > 0 && selectedFiles.size === sortedFiles.length}
                            onChange={handleSelectAll}
                            className="cursor-pointer"
                          />
                        </th>
                        <th
                          className="text-left py-2 px-2 cursor-pointer hover:bg-accent/50"
                          onClick={() => handleSort('filename')}
                        >
                          {t('fileManagement.field.filename', 'Filename')} {sortField === 'filename' && (sortDirection === 'asc' ? '↑' : '↓')}
                        </th>
                        <th
                          className="text-left py-2 px-2 cursor-pointer hover:bg-accent/50"
                          onClick={() => handleSort('reason')}
                        >
                          {t('fileManagement.field.reason', 'Reason')} {sortField === 'reason' && (sortDirection === 'asc' ? '↑' : '↓')}
                        </th>
                        <th
                          className="text-left py-2 px-2 cursor-pointer hover:bg-accent/50 hidden sm:table-cell"
                          onClick={() => handleSort('device_id')}
                        >
                          {t('cameras.column.deviceId', 'Camera ID')} {sortField === 'device_id' && (sortDirection === 'asc' ? '↑' : '↓')}
                        </th>
                        <th
                          className="text-left py-2 px-2 cursor-pointer hover:bg-accent/50 hidden md:table-cell"
                          onClick={() => handleSort('size_bytes')}
                        >
                          {t('fileManagement.field.size', 'Size')} {sortField === 'size_bytes' && (sortDirection === 'asc' ? '↑' : '↓')}
                        </th>
                        <th
                          className="text-left py-2 px-2 cursor-pointer hover:bg-accent/50 hidden lg:table-cell"
                          onClick={() => handleSort('rejected_at')}
                        >
                          {t('fileManagement.field.rejectedAt', 'Rejected at')} {sortField === 'rejected_at' && (sortDirection === 'asc' ? '↑' : '↓')}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {sortedFiles.map((file) => (
                        <tr
                          key={file.id}
                          onClick={(e) => handleRowClick(file, e)}
                          className="border-b last:border-0 cursor-pointer hover:bg-accent/50 transition-colors"
                        >
                          <td className="py-2 px-2" onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={selectedFiles.has(file.id)}
                              onChange={() => handleSelectFile(file.id)}
                              className="cursor-pointer"
                            />
                          </td>
                          <td className="py-2 px-2 font-mono text-xs break-all max-w-xs">
                            {file.filename}
                          </td>
                          <td className="py-2 px-2">
                            <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-warning-subtle text-warning-ink">
                              {rejectionReasonLabel(file.reason)}
                            </span>
                          </td>
                          <td className="py-2 px-2 font-mono text-xs hidden sm:table-cell">
                            {file.device_id || <span className="text-muted-foreground">-</span>}
                          </td>
                          <td className="py-2 px-2 whitespace-nowrap hidden md:table-cell">
                            {formatFileSize(file.size_bytes)}
                          </td>
                          <td className="py-2 px-2 whitespace-nowrap text-muted-foreground hidden lg:table-cell">
                            {formatDateTime(file.rejected_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        </CardContent>
      </Card>

      {/* File details modal */}
      <Dialog open={showDetailsModal} onOpenChange={setShowDetailsModal}>
        <DialogContent onClose={() => setShowDetailsModal(false)}>
          <DialogHeader>
            <DialogTitle>{t('fileManagement.details.title', 'Rejected file details')}</DialogTitle>
            <DialogDescription>
              {t('fileManagement.details.help', 'Information about why this file was rejected')}
            </DialogDescription>
          </DialogHeader>

          {selectedFile && (
            <div className="space-y-4 py-4">
              <div>
                <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.field.filename', 'Filename')}</label>
                <p className="font-mono text-sm break-all mt-1">{selectedFile.filename}</p>
              </div>

              <div>
                <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.details.reason', 'Rejection reason')}</label>
                <p className="mt-1">
                  <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-warning-subtle text-warning-ink">
                    {rejectionReasonLabel(selectedFile.reason)}
                  </span>
                </p>
              </div>

              {selectedFile.device_id && (
                <div>
                  <label className="text-sm font-medium text-muted-foreground">{t('cameras.column.deviceId', 'Camera ID')}</label>
                  <p className="font-mono text-sm mt-1">{selectedFile.device_id}</p>
                </div>
              )}

              {selectedFile.details && (
                <div>
                  <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.details.error', 'Error details')}</label>
                  <p className="text-sm mt-1 p-3 bg-muted rounded-md">{selectedFile.details}</p>
                </div>
              )}

              {selectedFile.preview && (
                <div>
                  <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.preview.title', 'Preview')}</label>
                  <div className="mt-1">
                    <RejectedFilePreview key={selectedFile.id} file={selectedFile} />
                  </div>
                </div>
              )}

              {selectedFile.exif_metadata && Object.keys(selectedFile.exif_metadata).length > 0 && (
                <div>
                  <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.details.exif', 'EXIF metadata present')}</label>
                  <div className="mt-2 p-3 bg-muted rounded-md space-y-1 max-h-60 overflow-y-auto">
                    {Object.entries(selectedFile.exif_metadata).map(([key, value]) => (
                      <div key={key} className="flex gap-2 text-xs">
                        <span className="font-medium text-muted-foreground min-w-[140px]">{key}:</span>
                        <span className="font-mono break-all">
                          {typeof value === 'object' ? JSON.stringify(value) : String(value)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.details.size', 'File size')}</label>
                <p className="text-sm mt-1">{formatFileSize(selectedFile.size_bytes)}</p>
              </div>

              <div>
                <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.field.rejectedAt', 'Rejected at')}</label>
                <p className="text-sm mt-1">
                  {formatDateTime(selectedFile.rejected_at)}
                </p>
              </div>

              <div>
                <label className="text-sm font-medium text-muted-foreground">{t('fileManagement.details.path', 'File path')}</label>
                <p className="font-mono text-xs text-muted-foreground mt-1 break-all">
                  {selectedFile.filepath}
                </p>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Delete confirmation dialog */}
      <Dialog open={showDeleteConfirm} onOpenChange={setShowDeleteConfirm}>
        <DialogContent onClose={() => setShowDeleteConfirm(false)}>
          <DialogHeader>
            <DialogTitle>{t('fileManagement.delete.title', 'Delete rejected files')}</DialogTitle>
            <DialogDescription>
              {t('fileManagement.delete.confirm', {
                count: selectedFiles.size,
                defaultValue_one: 'Are you sure you want to permanently delete {{count}} file? This action cannot be undone.',
                defaultValue_other: 'Are you sure you want to permanently delete {{count}} files? This action cannot be undone.',
              })}
            </DialogDescription>
          </DialogHeader>

          <DialogFooter>
            <Button variant="outline" onClick={() => setShowDeleteConfirm(false)}>
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={handleDelete}
              disabled={deleteMutation.isPending}
            >
              {deleteMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('fileManagement.delete.busy', 'Deleting...')}
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4 mr-2" />
                  {t('common.delete', 'Delete')}
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Reprocess confirmation dialog */}
      <Dialog open={showReprocessConfirm} onOpenChange={setShowReprocessConfirm}>
        <DialogContent onClose={() => setShowReprocessConfirm(false)}>
          <DialogHeader>
            <DialogTitle>{t('fileManagement.reprocess.title', 'Reprocess rejected files')}</DialogTitle>
            <DialogDescription>
              {t('fileManagement.reprocess.confirm', {
                count: selectedFiles.size,
                defaultValue_one: 'Move {{count}} file back to the uploads directory for reprocessing? Files will be automatically picked up by the ingestion pipeline.',
                defaultValue_other: 'Move {{count}} files back to the uploads directory for reprocessing? Files will be automatically picked up by the ingestion pipeline.',
              })}
            </DialogDescription>
          </DialogHeader>

          <DialogFooter>
            <Button variant="outline" onClick={() => setShowReprocessConfirm(false)}>
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button onClick={handleReprocess} disabled={reprocessMutation.isPending}>
              {reprocessMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  {t('fileManagement.reprocess.busy', 'Reprocessing...')}
                </>
              ) : (
                <>
                  <ArrowUpCircle className="h-4 w-4 mr-2" />
                  {t('fileManagement.reprocess.action', 'Reprocess')}
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {/* Card 3: Upload directory tree */}
      <Card className="mb-6">
        <CardHeader>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-2">
              <CardTitle>{t('fileManagement.tree.title', 'Upload directory')}</CardTitle>
              <CardDescription>
                {t('fileManagement.tree.help', 'Files and folders currently in the upload directory. Excludes rejected files.')}
              </CardDescription>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => refetchTree()}
              disabled={isTreeLoading}
              className="shrink-0 self-start sm:self-auto"
            >
              <RefreshCw className={`h-4 w-4 mr-2 ${isTreeLoading ? 'animate-spin' : ''}`} />
              {t('server.refresh', 'Refresh')}
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          <div className="border rounded-lg">
            {isTreeLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
              </div>
            ) : !uploadsTreeData || (uploadsTreeData.total_files === 0 && uploadsTreeData.total_dirs === 0) ? (
              <div className="py-6 text-center">
                <CheckCircle2 className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
                <p className="text-muted-foreground">{t('fileManagement.tree.empty', 'Upload directory is empty')}</p>
              </div>
            ) : (
              <div className="p-4">
                <div className="space-y-0.5 text-sm font-mono">
                  {uploadsTreeData.tree.map((node) => (
                    <UploadTreeNode
                      key={node.path}
                      node={node}
                      depth={0}
                      onDelete={(path, name) => {
                        setDeleteFilePath(path);
                        setDeleteFileName(name);
                      }}
                    />
                  ))}
                </div>
                <p className="mt-4 text-xs text-muted-foreground">
                  {uploadsTreeData.total_dirs > 0
                    ? t('fileManagement.tree.totalWithFolders', '{{files}}, {{folders}}, {{size}} total', {
                        files: treeFiles(uploadsTreeData.total_files),
                        folders: t('fileManagement.tree.folders', {
                          count: uploadsTreeData.total_dirs,
                          defaultValue_one: '{{count}} folder',
                          defaultValue_other: '{{count}} folders',
                        }),
                        size: formatFileSize(uploadsTreeData.total_size_bytes),
                      })
                    : t('fileManagement.tree.total', '{{files}}, {{size}} total', {
                        files: treeFiles(uploadsTreeData.total_files),
                        size: formatFileSize(uploadsTreeData.total_size_bytes),
                      })}
                </p>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Delete upload file confirmation dialog */}
      <Dialog open={deleteFilePath !== null} onOpenChange={(open) => { if (!open) setDeleteFilePath(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('fileManagement.deleteFile.title', 'Delete file')}</DialogTitle>
            <DialogDescription>
              <Trans
                i18nKey="fileManagement.deleteFile.confirm"
                defaults="Are you sure you want to delete <file/>? This cannot be undone."
                components={{ file: <span className="font-medium">{deleteFileName}</span> }}
              />
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteFilePath(null)}>
              {t('common.cancel', 'Cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                if (deleteFilePath) deleteUploadFileMutation.mutate(deleteFilePath);
              }}
              disabled={deleteUploadFileMutation.isPending}
            >
              {deleteUploadFileMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin mr-2" />
              ) : (
                <Trash2 className="h-4 w-4 mr-2" />
              )}
              {t('common.delete', 'Delete')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </ServerPageLayout>
  );
};
