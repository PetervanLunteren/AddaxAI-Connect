/**
 * What deleting or retiring cameras does, from the backend preview.
 *
 * Shared by the camera delete and the project delete so the two dialogs can
 * never disagree. Both read the same backend helper, and both render through
 * the shared ImpactBox so they look like every other destructive dialog.
 *
 * Why the names: the old confirmation counted cameras and nothing else, so
 * removing an empty registration and removing a camera with 374 images and
 * months of verification work looked exactly the same. It also never named
 * the cameras, and the table selection survives filtering, so people could
 * delete rows that were not on screen.
 *
 * In retire mode the same numbers are what stays, so the person sees that
 * nothing recorded is lost and only the open service tasks go.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import type { CameraDeletePreviewItem } from '../api/cameras';
import { ImpactBox, type ImpactSection } from './ui/ImpactBox';
import { cameraLabel } from './deployments/format';

export type ImpactMode = 'delete' | 'retire';

interface DeleteImpactListProps {
  items: CameraDeletePreviewItem[] | undefined;
  isLoading: boolean;
  error: string | null;
  mode?: ImpactMode;
}

/** Totals across the whole selection. Derived here so the API stays lean. */
export function impactTotals(items: CameraDeletePreviewItem[] | undefined) {
  return (items ?? []).reduce(
    (acc, item) => ({
      cameras: acc.cameras + 1,
      images: acc.images + item.images,
      verified: acc.verified + item.verified_images,
      tasks: acc.tasks + item.open_tasks,
    }),
    { cameras: 0, images: 0, verified: 0, tasks: 0 },
  );
}

export const DeleteImpactList: React.FC<DeleteImpactListProps> = ({
  items,
  isLoading,
  error,
  mode = 'delete',
}) => {
  const { t } = useTranslation();
  const tone = mode === 'retire' ? 'neutral' : 'destructive';

  if (isLoading) {
    return (
      <ImpactBox tone={tone} sections={[]}>
        <div className="flex items-center gap-2 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t('deleteImpact.checking', 'Checking what these cameras hold')}
        </div>
      </ImpactBox>
    );
  }

  if (error) {
    return (
      <ImpactBox tone={tone} sections={[]}>
        <p className="text-destructive">
          {mode === 'retire'
            ? t('deleteImpact.retireBlocked', 'Could not check what these cameras hold, so retiring is blocked. {{reason}}', { reason: error })
            : t('deleteImpact.deleteBlocked', 'Could not check what these cameras hold, so deleting is blocked. {{reason}}', { reason: error })}
        </p>
      </ImpactBox>
    );
  }

  const totals = impactTotals(items);
  const imageCount = (count: number) =>
    t('deleteImpact.images', { count, defaultValue_one: '{{count}} image', defaultValue_other: '{{count}} images' });
  const recorded = [
    t('deleteImpact.cameras', {
      count: totals.cameras,
      defaultValue_one: '{{count}} camera',
      defaultValue_other: '{{count}} cameras',
    }),
    totals.verified > 0
      ? t('deleteImpact.imagesVerified', {
          count: totals.images,
          verified: totals.verified,
          defaultValue_one: '{{count}} image, {{verified}} verified by hand',
          defaultValue_other: '{{count}} images, {{verified}} verified by hand',
        })
      : imageCount(totals.images),
    t('deleteImpact.observations', 'all detections, classifications and human observations'),
    t('deleteImpact.history', 'placements, health records and service history'),
  ];
  const tasks = totals.tasks > 0
    ? t('deleteImpact.tasks', {
        count: totals.tasks,
        defaultValue_one: '{{count}} open service task',
        defaultValue_other: '{{count}} open service tasks',
      })
    : null;

  const sections: ImpactSection[] =
    mode === 'retire'
      ? [
          { heading: t('deleteImpact.keep', 'This will keep'), bullets: recorded },
          {
            heading: t('deleteImpact.remove', 'This will remove'),
            bullets: [
              ...(tasks ? [tasks] : []),
              t('deleteImpact.retired', 'the cameras from service, each current placement is closed at its last photo'),
            ],
          },
        ]
      : [
          {
            heading: t('deleteImpact.delete', 'This will delete'),
            bullets: [...recorded, ...(tasks ? [tasks] : []), t('deleteImpact.files', 'the stored image files')],
          },
        ];

  const rows = (items ?? []).map((item) => ({
    key: item.camera_id,
    name: cameraLabel(item.name),
    detail: (
      <>
        {imageCount(item.images)}
        {item.verified_images > 0 && (
          <span className="text-muted-foreground">{t('deleteImpact.rowVerified', ', {{verified}} verified', { verified: item.verified_images })}</span>
        )}
      </>
    ),
  }));

  return <ImpactBox tone={tone} sections={sections} rows={rows} />;
};
