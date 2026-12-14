/**
 * Add-camera dialog.
 *
 * Used by the Cameras page and by the camera choice of a bulk upload.
 * Returns the new camera via onCreated so the caller can select it.
 */
import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus, Loader2, XCircle } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/Dialog';
import { Button } from '../ui/Button';
import { camerasApi, type CreateCameraRequest } from '../../api/cameras';
import type { Camera } from '../../api/types';
import { useToast } from '../ui/Toaster';
import { apiErrorMessage } from '../../api/client';

interface Props {
  open: boolean;
  onClose: () => void;
  projectId: number;
  projectName: string;
  onCreated?: (camera: Camera) => void;
}

export const AddCameraDialog: React.FC<Props> = ({
  open,
  onClose,
  projectId,
  projectName,
  onCreated,
}) => {
  const queryClient = useQueryClient();
  const toast = useToast();
  const { t } = useTranslation();
  const [deviceId, setDeviceId] = useState('');
  const [notes, setNotes] = useState('');
  const [simExpiry, setSimExpiry] = useState('');
  const [customFields, setCustomFields] = useState<{ key: string; value: string }[]>([]);

  // Start empty on every open.
  useEffect(() => {
    if (!open) return;
    setDeviceId('');
    setNotes('');
    setSimExpiry('');
    setCustomFields([]);
  }, [open]);

  const mutation = useMutation({
    mutationFn: camerasApi.create,
    onSuccess: (camera) => {
      queryClient.invalidateQueries({ queryKey: ['cameras'] });
      toast.success(t('cameras.add.created', 'Camera created'));
      onCreated?.(camera);
      onClose();
    },
    onError: (err) => toast.error(
      t('cameras.add.failed', 'Could not create camera, {{reason}}', { reason: apiErrorMessage(err) }),
    ),
  });

  const handleClose = () => {
    if (!mutation.isPending) onClose();
  };

  const handleCreate = () => {
    // Build custom_fields from custom fields (skip empty keys)
    const custom_fields: Record<string, string> = {};
    for (const field of customFields) {
      const key = field.key.trim();
      const value = field.value.trim();
      if (key && value) {
        custom_fields[key] = value;
      }
    }

    const data: CreateCameraRequest = {
      device_id: deviceId.trim(),
      notes: notes.trim() || undefined,
      custom_fields: Object.keys(custom_fields).length > 0 ? custom_fields : undefined,
      project_id: projectId,
      sim_expiry_date: simExpiry || undefined,
    };

    mutation.mutate(data);
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && handleClose()}>
      <DialogContent onClose={handleClose}>
        <DialogHeader>
          <DialogTitle>{t('cameras.add.title', 'Add camera')}</DialogTitle>
          <DialogDescription>{t('cameras.add.description', 'A new camera in {{project}}', { project: projectName })}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-4 px-1 -mx-1 max-h-[60vh] overflow-y-auto">
          <div>
            <label htmlFor="device-id" className="block text-sm font-medium mb-2">
              {t('cameras.column.deviceId', 'Camera ID')} <span className="text-destructive">*</span>
            </label>
            <input
              id="device-id"
              type="text"
              value={deviceId}
              onChange={(e) => setDeviceId(e.target.value)}
              className="w-full px-3 py-2 border rounded-md focus:outline-none focus:ring-2 focus:ring-ring"
              placeholder={t('cameras.add.idPlaceholder', 'e.g., 860946063660255')}
            />
            <p className="text-xs text-muted-foreground mt-1">
              {t('cameras.add.idHelp', 'Must exactly match the ID the camera sends, usually the IMEI or serial number. For a camera that never sends, use your own number, such as the serial number.')}
            </p>
          </div>

          <div>
            <label htmlFor="notes" className="block text-sm font-medium mb-2">
              {t('camera.field.remarks', 'Remarks')}
            </label>
            <textarea
              id="notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full px-3 py-2 border rounded-md focus:outline-none focus:ring-2 focus:ring-ring"
              placeholder={t('cameras.add.remarksPlaceholder', 'e.g., Mounted on oak tree, facing north')}
              rows={3}
            />
          </div>

          <div>
            <label htmlFor="sim-expiry" className="block text-sm font-medium mb-2">
              {t('camera.field.simExpiryDate', 'SIM expiry date')}
            </label>
            <input
              id="sim-expiry"
              type="date"
              value={simExpiry}
              onChange={(e) => setSimExpiry(e.target.value)}
              className="w-full px-3 py-2 border rounded-md focus:outline-none focus:ring-2 focus:ring-ring"
            />
            <p className="text-xs text-muted-foreground mt-1">
              {t('cameras.add.simExpiryHelp', 'Optional. Used by the monthly SIM expiry alert if enabled for this project.')}
            </p>
          </div>

          {/* Custom key-value metadata fields */}
          {customFields.length > 0 && (
            <div>
              <label className="block text-sm font-medium mb-2">{t('cameras.add.extraFields', 'Additional fields')}</label>
              <div className="space-y-2">
                {customFields.map((field, index) => (
                  <div key={index} className="flex gap-2 items-center">
                    <input
                      type="text"
                      value={field.key}
                      onChange={(e) => {
                        const updated = [...customFields];
                        updated[index] = { ...updated[index], key: e.target.value };
                        setCustomFields(updated);
                      }}
                      className="w-1/3 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                      placeholder={t('cameras.add.fieldKey', 'Key')}
                    />
                    <input
                      type="text"
                      value={field.value}
                      onChange={(e) => {
                        const updated = [...customFields];
                        updated[index] = { ...updated[index], value: e.target.value };
                        setCustomFields(updated);
                      }}
                      className="flex-1 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                      placeholder={t('cameras.add.fieldValue', 'Value')}
                    />
                    <button
                      type="button"
                      onClick={() => setCustomFields(customFields.filter((_, i) => i !== index))}
                      className="p-2 text-muted-foreground hover:text-destructive rounded-md hover:bg-accent"
                    >
                      <XCircle className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setCustomFields([...customFields, { key: '', value: '' }])}
          >
            <Plus className="h-4 w-4 mr-1" />
            {t('camera.field.add', 'Add field')}
          </Button>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={handleClose} disabled={mutation.isPending}>
            {t('common.cancel', 'Cancel')}
          </Button>
          <Button onClick={handleCreate} disabled={mutation.isPending || !deviceId.trim()}>
            {mutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                {t('cameras.add.creating', 'Creating...')}
              </>
            ) : (
              <>
                <Plus className="h-4 w-4 mr-2" />
                {t('cameras.add.submit', 'Create camera')}
              </>
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
