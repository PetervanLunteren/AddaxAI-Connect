/**
 * Camera detail side panel
 *
 * Shows full camera details in a slide-out panel with tabs:
 * - Overview: A map of the site, status, health metrics, activity, location (all users)
 * - History: Health history charts (all users)
 * - Deployments: Where this camera has been over time (all users). Project
 *   admins set deployments there and see the corrections
 * - Rejected: Files the server refused but could attribute to this camera
 *   (all users, hidden for site-restricted viewers who get no count)
 * - Details: Camera id, custom fields, remarks, tags, SIM, reference (admins)
 * An action card at the top of the body holds "Images" (everyone) and,
 * for project admins, "Retire or delete" (the page owns the confirm dialog).
 */
import React, { useState, useEffect, useCallback } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import {
  Edit,
  Loader2,
  ExternalLink,
  Camera as CameraIcon,
  Save,
  X,
  Plus,
  XCircle,
  Upload,
  Images,
  Archive,
} from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetBody, SheetFooter } from './ui/Sheet';
import { Button } from './ui/Button';
import { Dialog, DialogContent } from './ui/Dialog';
import { AuthenticatedImage } from './AuthenticatedImage';
import { CameraHealthHistoryChart } from './CameraHealthHistoryChart';
import { CameraDeploymentHistory } from './CameraDeploymentHistory';
import { CameraRejectionsTab } from './CameraRejectionsTab';
import { ServiceSummaryRows } from './service/ServiceSummaryRows';
import { TabStrip } from './ui/TabStrip';
import { TagInput } from './TagInput';
import { camerasApi, type UpdateCameraRequest } from '../api/cameras';
import { apiErrorMessage } from '../api/client';
import type { Camera } from '../api/types';
import { formatDateTime } from '../utils/datetime';
import { getSignalLabel } from '../utils/camera-colors';
import { CameraStatusBadge } from './CameraStatusBadge';
import { SiteLocationMiniMap } from './sites/SiteLocationMiniMap';
import { formatSimExpiryStatus, simExpiryClass } from '../utils/sim-expiry';
import { useToast } from './ui/Toaster';
import { formatPercent } from '../utils/numbers';

interface CameraDetailSheetProps {
  camera: Camera | null;
  isOpen: boolean;
  onClose: () => void;
  canAdmin: boolean;
  isServerAdmin: boolean;
  projectId?: number;
  onUpdate?: (updatedCamera: Camera) => void;
  // Server admins can delete this camera; the page owns the confirm dialog.
  onDeleteRequested?: (camera: { id: number; name: string }) => void;
}

type TabType = 'overview' | 'history' | 'deployments' | 'rejections' | 'details';

export const CameraDetailSheet: React.FC<CameraDetailSheetProps> = ({
  camera,
  isOpen,
  onClose,
  canAdmin,
  isServerAdmin,
  projectId,
  onUpdate,
  onDeleteRequested,
}) => {
  const queryClient = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const [isEditing, setIsEditing] = useState(false);
  const [activeTab, setActiveTab] = useState<TabType>('overview');
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [referenceError, setReferenceError] = useState<string | null>(null);

  // Edit form state
  const [editForm, setEditForm] = useState<UpdateCameraRequest>({});
  const [metadataFields, setMetadataFields] = useState<{key: string, value: string}[]>([]);
  const [editTags, setEditTags] = useState<string[]>([]);

  // Fetch tag suggestions for autocomplete
  const { data: tagSuggestions } = useQuery({
    queryKey: ['camera-tags', projectId],
    queryFn: () => camerasApi.getTags(projectId),
    enabled: isOpen && projectId !== undefined,
  });

  // Reset editing state and tab when a different camera opens. Keyed on the
  // id, not the object: the page refreshes the camera prop with a fresher
  // row after list refetches, and that must not kick the user back to the
  // Overview tab or clobber a form they are editing.
  useEffect(() => {
    if (camera) {
      setEditForm({
        notes: camera.notes || '',
        sim_expiry_date: camera.sim_expiry_date,
      });
      // Initialize metadata fields from camera.custom_fields
      const meta = camera.custom_fields || {};
      setMetadataFields(
        Object.entries(meta).map(([key, value]) => ({ key, value: value || '' }))
      );
      setEditTags(camera.tags || []);
    }
    setIsEditing(false);
    setActiveTab('overview');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [camera?.id]);

  // Check if notes have been modified
  const tagsChanged = camera && (
    JSON.stringify(editTags) !== JSON.stringify(camera.tags || [])
  );
  const metadataChanged = camera && (
    JSON.stringify(Object.fromEntries(
      metadataFields
        .filter((f) => f.key.trim() && f.value.trim())
        .map((f) => [f.key.trim(), f.value.trim()])
    )) !== JSON.stringify(camera.custom_fields || {})
  );
  // Core fields edit inline on the Overview tab; custom fields edit behind the
  // Edit toggle on the Details tab. Track them apart so each tab's save control
  // only reacts to its own fields.
  const coreChanged = camera && (
    editForm.notes !== (camera.notes || '') ||
    tagsChanged ||
    (editForm.sim_expiry_date ?? null) !== (camera.sim_expiry_date ?? null)
  );
  const hasChanges = coreChanged || metadataChanged;

  // Update mutation
  const updateMutation = useMutation({
    mutationFn: (data: UpdateCameraRequest) => camerasApi.update(camera!.id, data),
    onSuccess: (updatedCamera) => {
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      queryClient.invalidateQueries({ queryKey: ['camera-tags'] });
      setIsEditing(false);
      onUpdate?.(updatedCamera);
    },
    onError: (err) => {
      toast.error(t('camera.panel.updateFailed', 'Failed to update camera, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  // Reference image mutations
  const uploadReferenceMutation = useMutation({
    mutationFn: (file: File) => camerasApi.uploadReferenceImage(camera!.id, file),
    onSuccess: (updatedCamera) => {
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      setReferenceError(null);
      onUpdate?.(updatedCamera);
    },
    onError: (err) => {
      setReferenceError(t('camera.reference.uploadFailed', 'Upload failed, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  const deleteReferenceMutation = useMutation({
    mutationFn: () => camerasApi.deleteReferenceImage(camera!.id),
    onSuccess: (updatedCamera) => {
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      setLightboxOpen(false);
      setReferenceError(null);
      onUpdate?.(updatedCamera);
    },
    onError: (err) => {
      setReferenceError(t('camera.reference.deleteFailed', 'Delete failed, {{reason}}', { reason: apiErrorMessage(err) }));
    },
  });

  const onReferenceDrop = useCallback((files: File[]) => {
    const file = files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setReferenceError(t('camera.reference.tooLarge', 'Image must be less than 5MB'));
      return;
    }
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      setReferenceError(t('camera.reference.wrongType', 'Image must be JPEG or PNG'));
      return;
    }
    setReferenceError(null);
    uploadReferenceMutation.mutate(file);
  }, [uploadReferenceMutation, t]);

  const {
    getRootProps: getReferenceRootProps,
    getInputProps: getReferenceInputProps,
    isDragActive: isReferenceDragActive,
  } = useDropzone({
    onDrop: onReferenceDrop,
    accept: { 'image/jpeg': ['.jpg', '.jpeg'], 'image/png': ['.png'] },
    maxFiles: 1,
    multiple: false,
    disabled: !canAdmin,
  });

  if (!camera) return null;

  const handleSave = () => {
    const cleanedData: UpdateCameraRequest = {};

    if (editForm.notes !== undefined) cleanedData.notes = editForm.notes || '';

    // Build custom_fields from key-value fields
    const custom_fields: Record<string, string> = {};
    for (const field of metadataFields) {
      const key = field.key.trim();
      const value = field.value.trim();
      if (key && value) {
        custom_fields[key] = value;
      }
    }
    cleanedData.custom_fields = custom_fields;
    cleanedData.tags = editTags;

    // SIM expiry: send the value (or null when cleared). The API uses
    // model_fields_set on this key so an explicit null clears the column
    // while an omitted key leaves the existing value alone.
    cleanedData.sim_expiry_date = editForm.sim_expiry_date || null;

    updateMutation.mutate(cleanedData);
  };

  // Discard edits and leave edit mode, restoring the form from the camera.
  const handleCancelEdit = () => {
    setEditForm({ notes: camera.notes || '', sim_expiry_date: camera.sim_expiry_date });
    setMetadataFields(
      Object.entries(camera.custom_fields || {}).map(([key, value]) => ({ key, value: value || '' }))
    );
    setEditTags(camera.tags || []);
    setIsEditing(false);
  };

  // Point-in-time health readings (battery, signal, SD) keep showing the
  // last value a camera reported even after it goes silent. For a non-active
  // camera, mute the value and flag it as stale so it does not read as if the
  // camera is still healthy.
  const staleProps = (active: boolean) =>
    active
      ? {}
      : { className: 'text-muted-foreground', title: t('cameras.table.stale', 'Camera is not active, showing the last reported value') };

  // Last report and location both come from the daily health report, so a
  // camera that never sent one reads "N/A" rather than "Never" / "Unknown".
  // Some camera models (INSTAR) never send a report while delivering images
  // fine, so this keys on the absence of a report and not on the liveness
  // status. Last image is excluded: it comes from the images themselves.
  const noReports = camera.last_report_timestamp === null;

  const getGoogleMapsUrl = (location: { lat: number; lon: number }) => {
    return `https://www.google.com/maps?q=${location.lat},${location.lon}`; // eslint-disable-line i18next/no-literal-string
  };

  // Tab button helper
  return (
    <>
      <Sheet open={isOpen} onOpenChange={onClose}>
        <SheetContent onClose={onClose}>
          <SheetHeader>
            <SheetTitle className="flex items-center gap-2">
              <CameraIcon className="h-5 w-5" />
              {camera.name}
            </SheetTitle>
          </SheetHeader>

          <SheetBody className="space-y-6">
            {/* Tab navigation */}
            <TabStrip<TabType>
              className="-mt-2"
              tabs={[
                { key: 'overview', label: t('camera.panel.overview', 'Overview') },
                { key: 'history', label: t('camera.panel.history', 'History') },
                { key: 'deployments', label: t('camera.panel.deployments', 'Deployments') },
                ...(camera.rejected_count_recent !== null ? [{ key: 'rejections' as const, label: t('camera.panel.rejected', 'Rejected') }] : []),
                ...(canAdmin ? [{ key: 'details' as const, label: t('camera.panel.details', 'Details') }] : []),
              ]}
              value={activeTab}
              onChange={setActiveTab}
            />

            {/* Overview tab: key info (read by default, Edit toggles) then a read-only health card */}
            {activeTab === 'overview' && (
              <div className="space-y-6">
                {/* Actions: Images for everyone, Retire or delete for admins.
                    Same row as in SiteDetailSheet: equal buttons that grow
                    with a long text and wrap onto the next line. */}
                <div>
                  <label className="text-xs text-muted-foreground">{t('camera.panel.actions', 'Actions')}</label>
                  <div className="mt-1 flex flex-wrap gap-2 [&>button]:min-w-[7.5rem]">
                    {projectId != null && (
                      <Button
                        variant="outline"
                        onClick={() => navigate(`/projects/${projectId}/images?camera_ids=${camera.id}`)}
                      >
                        <Images className="h-4 w-4 mr-2" />
                        {t('camera.panel.images', 'Images')}
                      </Button>
                    )}
                    {canAdmin && onDeleteRequested && (
                      <Button
                        variant="outline"
                        onClick={() => onDeleteRequested({ id: camera.id, name: camera.name })}
                      >
                        <Archive className="h-4 w-4 mr-2" />
                        {t('cameras.delete.open', 'Retire or delete')}
                      </Button>
                    )}
                  </div>
                </div>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-muted-foreground">{t('camera.field.remarks', 'Remarks')}</label>
                    {canAdmin ? (
                      <textarea
                        value={editForm.notes || ''}
                        onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })}
                        placeholder={t('camera.panel.remarksPlaceholder', 'e.g. a spider moved in and now treats the camera as its home')}
                        className="w-full px-3 py-2 border rounded-md text-sm"
                        rows={4}
                      />
                    ) : (
                      <p className="text-sm mt-1 whitespace-pre-wrap">{camera.notes || '-'}</p>
                    )}
                  </div>
                  <div>
                    <label className="text-xs text-muted-foreground">{t('cameras.column.tags', 'Tags')}</label>
                    {canAdmin ? (
                      <TagInput
                        value={editTags}
                        onChange={setEditTags}
                        suggestions={tagSuggestions ?? []}
                        placeholder={t('camera.panel.tagsPlaceholder', 'For example "unreliable trigger" or "camouflaged casing"')}
                      />
                    ) : (
                      <div className="flex flex-wrap gap-1.5 min-h-[2.5rem] px-3 py-1.5">
                        {editTags.length > 0 ? editTags.map((tag) => (
                          <span
                            key={tag}
                            className="inline-flex items-center px-2 py-0.5 text-xs font-medium rounded-full bg-accent text-accent-foreground"
                          >
                            {tag}
                          </span>
                        )) : (
                          <span className="text-sm text-muted-foreground">{t('camera.panel.noTags', 'No tags')}</span>
                        )}
                      </div>
                    )}
                  </div>
                  <div>
                    <label className="text-xs text-muted-foreground">{t('camera.field.simExpiryDate', 'SIM expiry date')}</label>
                    {canAdmin ? (
                      <>
                        <input
                          type="date"
                          value={editForm.sim_expiry_date || ''}
                          onChange={(e) =>
                            setEditForm({
                              ...editForm,
                              sim_expiry_date: e.target.value || null,
                            })
                          }
                          className="w-full px-3 py-2 border rounded-md text-sm"
                        />
                        <p className="text-xs mt-1 text-muted-foreground">
                          {formatSimExpiryStatus(editForm.sim_expiry_date)}
                        </p>
                      </>
                    ) : (
                      <p className={`text-sm mt-1 ${simExpiryClass(camera.sim_expiring)}`}>
                        {camera.sim_expiry_date
                          ? t('camera.panel.simExpiry', '{{date}} ({{status}})', {
                              date: camera.sim_expiry_date,
                              status: formatSimExpiryStatus(camera.sim_expiry_date),
                            })
                          : t('common.notSet', 'Not set')}
                      </p>
                    )}
                  </div>
                  <div>
                    <label className="text-xs text-muted-foreground">{t('camera.reference.label', 'Reference image')}</label>
                    {camera.reference_thumbnail_url ? (
                      <div className="relative mt-1">
                        <div className="cursor-zoom-in" onClick={() => setLightboxOpen(true)}>
                          <AuthenticatedImage
                            src={camera.reference_thumbnail_url}
                            alt={t('camera.reference.alt', 'Camera reference')}
                            className="w-full h-48 object-cover rounded-md border"
                          />
                        </div>
                        {canAdmin && (
                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            className="absolute top-2 right-2"
                            onClick={() => deleteReferenceMutation.mutate()}
                            disabled={deleteReferenceMutation.isPending}
                          >
                            <X className="h-4 w-4" />
                          </Button>
                        )}
                      </div>
                    ) : canAdmin ? (
                      <div
                        {...getReferenceRootProps()}
                        className={`mt-1 border-2 border-dashed rounded-md p-6 text-center cursor-pointer transition-colors ${
                          isReferenceDragActive ? 'border-primary bg-primary/5' : 'border-gray-300 hover:border-primary/50'
                        }`}
                      >
                        <input {...getReferenceInputProps()} />
                        <Upload className="h-8 w-8 mx-auto mb-2 text-muted-foreground" />
                        <p className="text-sm text-muted-foreground">
                          {isReferenceDragActive
                            ? t('camera.reference.dropHere', 'Drop image here')
                            : t('camera.reference.dropOrSelect', 'Drag and drop an image, or click to select')}
                        </p>
                        <p className="text-xs text-muted-foreground mt-1">
                          {t('camera.reference.limits', 'JPEG or PNG, max 5MB')}
                        </p>
                      </div>
                    ) : (
                      <p className="text-sm text-muted-foreground mt-1">{t('camera.reference.none', 'No reference image')}</p>
                    )}
                    {uploadReferenceMutation.isPending && (
                      <p className="text-xs text-muted-foreground mt-1">{t('camera.reference.uploading', 'Uploading...')}</p>
                    )}
                    {referenceError && (
                      <p className="text-xs text-destructive mt-1">{referenceError}</p>
                    )}
                  </div>
                  {coreChanged && canAdmin && (
                    <Button
                      onClick={handleSave}
                      disabled={updateMutation.isPending}
                      className="w-full"
                    >
                      {updateMutation.isPending ? (
                        <>
                          <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                          {t('common.saving', 'Saving...')}
                        </>
                      ) : (
                        <>
                          <Save className="h-4 w-4 mr-2" />
                          {t('common.saveChanges', 'Save changes')}
                        </>
                      )}
                    </Button>
                  )}
                </div>

                {/* Health metrics, read-only */}
                <div className="rounded-lg border p-4 space-y-2 text-sm">
                  {/* Where the camera is, or was: the pin of its site, the
                      same map as the site panel. */}
                  {camera.current_site && (
                    <SiteLocationMiniMap
                      latitude={camera.current_site.latitude}
                      longitude={camera.current_site.longitude}
                    />
                  )}
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.deviceId', 'Camera ID')}</span>
                    <span>{camera.device_id || '-'}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.status', 'Status')}</span>
                    <CameraStatusBadge status={camera.status} size="sm" />
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.site', 'Site')}</span>
                    {camera.current_site ? (
                      <Link
                        to={`/projects/${projectId}/sites?site=${camera.current_site.id}`}
                        className="text-primary hover:underline"
                      >
                        {camera.current_site.name}
                      </Link>
                    ) : canAdmin && !!camera.unplaced_photo_count ? (
                      // Where the gap shows: the fix, with the dates of the
                      // photos, is the callout on the Deployments tab.
                      <span>
                        {t('camera.panel.noSite', 'No site yet')}{' · '}
                        <button
                          type="button"
                          onClick={() => setActiveTab('deployments')}
                          className="text-primary hover:underline"
                        >
                          {t('camera.deployments.setSite', 'Set site')}
                        </button>
                      </span>
                    ) : (
                      <span>{t('camera.panel.noSite', 'No site yet')}</span>
                    )}
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.battery', 'Battery')}</span>
                    <span {...staleProps(camera.status === 'active')}>
                      {camera.battery_percentage !== null ? formatPercent(camera.battery_percentage / 100) : t('common.notAvailable', 'N/A')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.signal', 'Signal')}</span>
                    <span {...staleProps(camera.status === 'active')}>{getSignalLabel(camera.signal_quality)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.sdUsed', 'SD used')}</span>
                    <span {...staleProps(camera.status === 'active')}>
                      {camera.sd_utilization_percentage !== null
                        ? formatPercent(camera.sd_utilization_percentage / 100)
                        : t('common.notAvailable', 'N/A')}
                    </span>
                  </div>
                  {projectId != null && (
                    <ServiceSummaryRows
                      projectId={projectId}
                      by="camera"
                      id={camera.id}
                      lastService={camera.last_maintenance_date}
                    />
                  )}
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('camera.panel.totalImages', 'Total images')}</span>
                    <span>{camera.total_images ?? t('common.notAvailable', 'N/A')}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('camera.panel.sentToday', 'Images sent today')}</span>
                    <span>{camera.sent_images ?? t('common.notAvailable', 'N/A')}</span>
                  </div>
                  {camera.rejected_count_recent !== null && (
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">{t('cameras.column.rejected', 'Rejected files')}</span>
                      {/* Same number as the Cameras table. Older files sit
                          behind the Rejected tab, collapsed. */}
                      {camera.rejected_count_recent > 0 ? (
                        <button
                          type="button"
                          onClick={() => setActiveTab('rejections')}
                          className="text-primary hover:underline"
                        >
                          {camera.rejected_count_recent}
                        </button>
                      ) : (
                        <span>0</span>
                      )}
                    </div>
                  )}
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.lastReport', 'Last report')}</span>
                    <span>{noReports ? t('common.notAvailable', 'N/A') : formatDateTime(camera.last_report_timestamp, t('common.never', 'Never'))}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.lastImage', 'Last image')}</span>
                    <span>{formatDateTime(camera.last_image_timestamp, t('common.never', 'Never'))}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">{t('cameras.column.location', 'Last GPS reading')}</span>
                    {noReports ? (
                      <span>{t('common.notAvailable', 'N/A')}</span>
                    ) : camera.location ? (
                      <span className="flex items-center gap-1">
                        {camera.location.lat.toFixed(6)}, {camera.location.lon.toFixed(6)}
                        <a
                          href={getGoogleMapsUrl(camera.location)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="p-0.5 rounded hover:bg-accent text-muted-foreground hover:text-foreground"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      </span>
                    ) : (
                      <span>{t('common.unknown', 'Unknown')}</span>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* History tab */}
            {activeTab === 'history' && (
              <CameraHealthHistoryChart cameraId={camera.id} />
            )}

            {/* Deployments tab */}
            {activeTab === 'deployments' && projectId !== undefined && (
              <CameraDeploymentHistory camera={camera} projectId={projectId} canEdit={canAdmin} />
            )}

            {/* Rejected tab: files refused by the server, attributed to this camera */}
            {activeTab === 'rejections' && camera.rejected_count_recent !== null && (
              <CameraRejectionsTab cameraId={camera.id} isServerAdmin={isServerAdmin} />
            )}

            {/* Details tab: custom fields (admins). Read by default; Edit toggles the editor. */}
            {activeTab === 'details' && canAdmin && (
              <div>
                {isEditing ? (
                  <div className="space-y-3">
                    <label className="text-xs text-muted-foreground">{t('camera.panel.customFields', 'Custom fields')}</label>

                    {/* Editable metadata key-value fields */}
                    {metadataFields.length > 0 && (
                      <div className="space-y-2">
                        {metadataFields.map((field, index) => (
                          <div key={index} className="flex gap-2 items-center">
                            <input
                              type="text"
                              value={field.key}
                              onChange={(e) => {
                                const updated = [...metadataFields];
                                updated[index] = { ...updated[index], key: e.target.value };
                                setMetadataFields(updated);
                              }}
                              className="w-1/3 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                              placeholder={t('camera.panel.fieldNamePlaceholder', 'e.g. battery type')}
                            />
                            <input
                              type="text"
                              value={field.value}
                              onChange={(e) => {
                                const updated = [...metadataFields];
                                updated[index] = { ...updated[index], value: e.target.value };
                                setMetadataFields(updated);
                              }}
                              className="flex-1 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                              placeholder={t('camera.panel.fieldValuePlaceholder', 'e.g. lithium')}
                            />
                            <button
                              type="button"
                              onClick={() => setMetadataFields(metadataFields.filter((_, i) => i !== index))}
                              className="p-2 text-muted-foreground hover:text-destructive rounded-md hover:bg-accent"
                            >
                              <XCircle className="h-4 w-4" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setMetadataFields([...metadataFields, { key: '', value: '' }])}
                    >
                      <Plus className="h-4 w-4 mr-1" />
                      {t('camera.field.add', 'Add field')}
                    </Button>
                  </div>
                ) : (
                  camera.custom_fields && Object.keys(camera.custom_fields).length > 0 ? (
                    <div className="space-y-2 text-sm">
                      {Object.entries(camera.custom_fields).map(([key, value]) => (
                        <div key={key} className="flex justify-between">
                          <span className="text-muted-foreground">{key}</span>
                          <span>{value || '-'}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-muted-foreground text-sm">{t('camera.panel.noDetails', 'No additional details')}</p>
                  )
                )}
              </div>
            )}

          </SheetBody>

          {canAdmin && activeTab === 'details' && (
            <SheetFooter>
              {isEditing ? (
                <>
                  <Button
                    variant="outline"
                    onClick={handleCancelEdit}
                    disabled={updateMutation.isPending}
                  >
                    <X className="h-4 w-4 mr-2" />
                    {t('common.cancel', 'Cancel')}
                  </Button>
                  <Button onClick={handleSave} disabled={!hasChanges || updateMutation.isPending}>
                    {updateMutation.isPending ? (
                      <>
                        <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                        {t('common.saving', 'Saving...')}
                      </>
                    ) : (
                      <>
                        <Save className="h-4 w-4 mr-2" />
                        {t('common.saveChanges', 'Save changes')}
                      </>
                    )}
                  </Button>
                </>
              ) : (
                <Button onClick={() => setIsEditing(true)}>
                  <Edit className="h-4 w-4 mr-2" />
                  {t('camera.panel.edit', 'Edit')}
                </Button>
              )}
            </SheetFooter>
          )}

        </SheetContent>
      </Sheet>

      {/* Reference image lightbox */}
      {lightboxOpen && camera.reference_image_url && (
        <Dialog open={lightboxOpen} onOpenChange={(open) => !open && setLightboxOpen(false)}>
          <DialogContent
            onClose={() => setLightboxOpen(false)}
            className="max-w-6xl"
          >
            <AuthenticatedImage
              src={camera.reference_image_url}
              previewSrc={camera.reference_thumbnail_url ?? undefined}
              alt={t('camera.reference.altFull', 'Camera reference, full size')}
              className="w-full max-h-[85vh] object-contain rounded-md"
            />
          </DialogContent>
        </Dialog>
      )}
    </>
  );
};
