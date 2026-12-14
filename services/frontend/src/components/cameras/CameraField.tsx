/**
 * Choose the camera an SD card came from, in the bulk upload form: the list
 * of cameras with "New camera" next to it. Optional. "Not known" is the
 * default, and then the photos have no camera.
 *
 * Only cameras with no live signal are listed (status never_reported), the
 * same rule the server checks. A camera that sends is
 * found from its photos and never needs choosing here.
 *
 * It loads the cameras itself and holds the Add camera window; a camera made
 * there is chosen at once. The form owns the chosen camera.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { camerasApi } from '../../api/cameras';
import type { Camera } from '../../api/types';
import { useProject } from '../../contexts/ProjectContext';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { cameraLabel } from '../deployments/format';
import { AddCameraDialog } from './AddCameraDialog';

interface Props {
  projectId: number;
  value: Camera | null;
  onChange: (camera: Camera | null) => void;
  caption: React.ReactNode;
}

export const CameraField: React.FC<Props> = ({ projectId, value, onChange, caption }) => {
  const { selectedProject } = useProject();
  const { t } = useTranslation();
  const [creating, setCreating] = useState(false);
  // A failed list must not throw away the scanned folder: the field then
  // only offers "Not known".
  const { data: cameras } = useQuery({
    queryKey: ['cameras', projectId],
    queryFn: () => camerasApi.getAll(projectId),
    throwOnError: false,
  });

  // A camera made here is chosen before the list has reloaded, so it is
  // added until it is in there.
  const listed = (cameras ?? []).filter((c) => c.status === 'never_reported');
  const options = value && !listed.some((c) => c.id === value.id) ? [...listed, value] : listed;

  return (
    <div className="space-y-2">
      <label className="block text-sm font-medium" htmlFor="camera-field">{t('camera.field.label', 'Camera')}</label>
      <div className="flex gap-2">
        <div className="min-w-0 flex-1">
          <Select
            id="camera-field"
            value={value?.id ?? ''}
            onChange={(e) => onChange(options.find((c) => String(c.id) === e.target.value) ?? null)}
          >
            <option value="">{cameraLabel(null)}</option>
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </div>
        <Button type="button" variant="outline" className="shrink-0" onClick={() => setCreating(true)}>
          <Plus className="h-4 w-4 mr-1" />
          {t('camera.field.new', 'New camera')}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">{caption}</p>

      {creating && (
        <AddCameraDialog
          open
          onClose={() => setCreating(false)}
          projectId={projectId}
          projectName={selectedProject?.name ?? ''}
          onCreated={onChange}
        />
      )}
    </div>
  );
};
