/**
 * Deployments of one camera, the Deployments tab of the camera panel: the
 * shared deployment cards (DeploymentCards), oldest first.
 * The site panel shows the same cards from the site's side.
 *
 * Photos without a site, and a camera without any deployment yet, get a
 * Set site button here, since there is no card to click: it opens the same
 * form as Edit, as Add deployment.
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Loader2, MapPinPlus } from 'lucide-react';
import { camerasApi } from '../api/cameras';
import { curationHref, imagesHref, type PhotoSet } from '../lib/panel-links';
import type { Camera } from '../api/types';
import { deploymentKeys } from '../api/deployments';
import { DeploymentCards } from './deployments/DeploymentCards';
import { dayLabel, today } from './deployments/format';
import { SetDeploymentDialog, type SetDeploymentPrefill } from './deployments/SetDeploymentDialog';
import { Button } from './ui/Button';
import { Callout } from './ui/Callout';

const LINK_CLASS = 'tap-target underline hover:text-foreground'; // eslint-disable-line no-restricted-syntax

interface Props {
  camera: Camera;
  projectId: number;
  canEdit: boolean; // project admins
}

export const CameraDeploymentHistory: React.FC<Props> = ({ camera, projectId, canEdit }) => {
  const { t } = useTranslation();
  // Add deployment (Set site); Edit lives on the cards.
  const [adding, setAdding] = useState<SetDeploymentPrefill | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: deploymentKeys.ofCamera(camera.id),
    queryFn: () => camerasApi.getDeployments(camera.id),
  });

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10 text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin mr-2" />
        {t('camera.deployments.loading', 'Loading deployments')}
      </div>
    );
  }

  const deployments = data ?? [];
  const unplaced = camera.unplaced_photo_count ?? 0;
  const unplacedPhotos: PhotoSet = {
    cameraId: camera.id,
    firstDay: camera.unplaced_first_day ?? null,
    lastDay: camera.unplaced_last_day ?? null,
    noSite: true,
  };
  const add = (fromDate: string) =>
    setAdding({ deploymentId: null, siteId: null, fromDate, untilDate: null, lat: null, lon: null });

  return (
    <div className="space-y-6">
      {canEdit && unplaced > 0 && camera.unplaced_first_day && (
        <Callout
          variant="warning"
          action={
            <Button size="sm" variant="outline" onClick={() => add(camera.unplaced_first_day!)}>
              {t('camera.deployments.setSite', 'Set site')}
            </Button>
          }
        >
          {t('camera.deployments.unplaced', {
            count: unplaced,
            from: dayLabel(camera.unplaced_first_day),
            to: dayLabel(camera.unplaced_last_day!),
            defaultValue_one: '{{count}} photo has no site yet, taken from {{from}} to {{to}}.',
            defaultValue_other: '{{count}} photos have no site yet, taken from {{from}} to {{to}}.',
          })}{' '}
          {/* Photos no card shows: open them to look through (is it a test
              photo?) or to delete them, in a new tab. */}
          <span className="whitespace-nowrap">
            <a href={imagesHref(projectId, unplacedPhotos)} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}>
              {t('camera.deployments.showInImages', 'Show in Images')}
            </a>
            {' · '}
            <a href={curationHref(projectId, unplacedPhotos)} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}>
              {t('camera.deployments.openInCuration', 'Open in Curation')}
            </a>
          </span>
        </Callout>
      )}

      {/* Every other fix starts from a card, with Edit. */}
      {canEdit && unplaced === 0 && deployments.length === 0 && (
        <Button size="sm" variant="outline" onClick={() => add(today())}>
          <MapPinPlus className="h-4 w-4 mr-2" />
          {t('camera.deployments.setSite', 'Set site')}
        </Button>
      )}

      <DeploymentCards
        projectId={projectId}
        deployments={deployments.map((d) => ({
          id: d.id,
          cameraId: camera.id,
          cameraName: camera.name,
          siteId: d.site_id,
          siteName: d.site_name,
          startDate: d.start_date,
          endDate: d.end_date,
          imageCount: d.image_count,
          lat: d.latitude,
          lon: d.longitude,
        }))}
        canEdit={canEdit}
        emptyText={t('camera.deployments.empty', 'No deployments for camera {{name}} yet.', { name: camera.name })}
      />

      {adding && (
        <SetDeploymentDialog
          projectId={projectId}
          cameraId={camera.id}
          cameraName={camera.name}
          prefill={adding}
          unplacedDays={{ first: camera.unplaced_first_day ?? null, last: camera.unplaced_last_day ?? null }}
          onClose={() => setAdding(null)}
        />
      )}
    </div>
  );
};
