/**
 * Deployment cards with everything that sits on them: Edit, Details, the
 * Suspicious marker of a short trip nobody answered, and the corrections
 * that made a card ("Last day set by peter@... on 25 Nov 2026") with Undo.
 * One component for the camera panel, the site panel and the deployment's
 * own panel, so a deployment looks and works the same wherever it is met.
 *
 * - Edit opens the Edit deployment form for the card's camera.
 * - Details opens the deployment's own panel on the Deployments page, where
 *   the map and the photos are.
 * - Suspicious uses the Deployments page's rows (deploymentRows) on the
 *   same cached list, so card and page agree; the question is answered in
 *   the deployment's panel.
 * - A correction a person made (byPerson in rows.ts, the rule of the
 *   Corrected status) belongs to the cards of its camera whose days it
 *   covers. Undo takes back the whole edit: a correction is one fact about
 *   one period, so its parts cannot be undone apart. Cards the app placed,
 *   an upload set or the update carried over show no line: Undo there
 *   would take the site from photos nobody meant to touch.
 *
 * Edit, Details, Undo and Suspicious are for project admins (the endpoints
 * and the Deployments page are);
 * others see plain cards, and none of the admin lists is loaded for them.
 */
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Undo2 } from 'lucide-react';
import { deploymentKeys, deploymentsApi, invalidateDeployments, type Correction } from '../../api/deployments';
import { DeploymentJourney, type JourneyItem } from '../DeploymentJourney';
import { cameraPanelHref, deploymentPanelHref, imagesHref, sitePanelHref } from '../../lib/panel-links';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { useToast } from '../ui/Toaster';
import { apiErrorMessage } from '../../api/client';
import { DeploymentStatus } from './DeploymentStatus';
import { dayLabel, today } from './format';
import { byPerson, covers, deploymentRows, type DeploymentRow } from './rows';
import { SetDeploymentDialog } from './SetDeploymentDialog';

/** One deployment, as both panels have it. */
export interface DeploymentCardData {
  id: number;
  cameraId: number;
  cameraName: string | null; // null = an upload that named no camera
  siteId: number | null;
  siteName: string | null;
  startDate: string | null; // YYYY-MM-DD
  endDate: string | null; // YYYY-MM-DD, null = still there
  imageCount: number;
  lat: number | null;
  lon: number | null;
}

function daysLabel(c: Correction): string {
  return c.until_date
    ? t('deployments.correction.days', '{{site}}, {{from}} to {{to}}', {
      site: c.site_name, from: dayLabel(c.from_date), to: dayLabel(c.until_date),
    })
    : t('deployments.correction.daysOpen', '{{site}} from {{from}}', {
      site: c.site_name, from: dayLabel(c.from_date),
    });
}

// The line on the card: what an edit changed, who did it and when. All
// three (every added deployment, or an edit that changed everything) is a
// deployment set anew, so the line says plainly "Set by", as for older
// corrections that did not record what they changed. Every combination is a
// whole text, because the words change with each other in other languages.
function setBy(c: Correction): string {
  const name = c.created_by;
  const date = dayLabel(c.created_at.slice(0, 10));
  const changes = c.changes?.length === 3 ? [] : c.changes ?? [];
  const site = changes.includes('site');
  const first = changes.includes('first_day');
  const last = changes.includes('last_day');
  if (site && first) {
    return name
      ? t('deployments.setBy.siteFirstDay', 'Site and first day set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.siteFirstDay', 'Site and first day set on {{date}}', { date });
  }
  if (site && last) {
    return name
      ? t('deployments.setBy.siteLastDay', 'Site and last day set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.siteLastDay', 'Site and last day set on {{date}}', { date });
  }
  if (site) {
    return name
      ? t('deployments.setBy.site', 'Site set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.site', 'Site set on {{date}}', { date });
  }
  if (first && last) {
    return name
      ? t('deployments.setBy.bothDays', 'First and last day set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.bothDays', 'First and last day set on {{date}}', { date });
  }
  if (first) {
    return name
      ? t('deployments.setBy.firstDay', 'First day set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.firstDay', 'First day set on {{date}}', { date });
  }
  if (last) {
    return name
      ? t('deployments.setBy.lastDay', 'Last day set by {{name}} on {{date}}', { name, date })
      : t('deployments.setOn.lastDay', 'Last day set on {{date}}', { date });
  }
  return name
    ? t('deployments.setBy.all', 'Set by {{name}} on {{date}}', { name, date })
    : t('deployments.setOn.all', 'Set on {{date}}', { date });
}

interface Props {
  projectId: number;
  deployments: DeploymentCardData[];
  canEdit: boolean;
  emptyText: string;
  // In the deployment's own panel: no Details link to itself, and no
  // Suspicious line, since the panel shows the pill and the question.
  inOwnPanel?: boolean;
}

export const DeploymentCards: React.FC<Props> = ({
  projectId, deployments, canEdit, emptyText, inOwnPanel = false,
}) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [removing, setRemoving] = useState<Correction | null>(null);
  const [editing, setEditing] = useState<DeploymentCardData | null>(null);

  // The admin lists, shared with the Deployments page through their keys.
  const { data: projectDeployments } = useQuery({
    queryKey: deploymentKeys.list(projectId),
    queryFn: () => deploymentsApi.list(projectId),
    enabled: canEdit,
  });
  const { data: corrections = [] } = useQuery({
    queryKey: deploymentKeys.corrections(projectId),
    queryFn: () => deploymentsApi.corrections(projectId),
    enabled: canEdit,
  });

  const suspicious = useMemo(() => new Map<number, DeploymentRow>(
    deploymentRows(projectDeployments ?? [])
      .filter((row) => row.suspicious)
      .map((row) => [row.deployment.id, row]),
  ), [projectDeployments]);

  const undo = useMutation({
    mutationFn: (c: Correction) => deploymentsApi.undoCorrection(projectId, c.id),
    onSuccess: () => {
      invalidateDeployments(queryClient, projectId);
      setRemoving(null);
      toast.success(t('deployments.undo.done', 'Undone'));
    },
    onError: (error) => toast.error(t('deployments.undo.failed', 'Could not undo this. {{reason}}', { reason: apiErrorMessage(error) })),
  });

  const byId = new Map(deployments.map((d) => [d.id, d]));

  const footer = (item: JourneyItem) => {
    const d = byId.get(item.id)!;
    const row = inOwnPanel ? undefined : suspicious.get(d.id);
    const mine = corrections.filter((c) => byPerson(c) && covers(c, d.cameraId, d.startDate, d.endDate));
    return (
      <>
        {row && (
          <div className="mt-2 border-t pt-2 text-xs">
            <DeploymentStatus row={row} />
          </div>
        )}
        {mine.length > 0 && (
          <ul className="mt-2 space-y-1 border-t pt-2">
            {mine.map((c) => (
              <li key={c.id} className="flex items-start justify-between gap-3 text-xs text-muted-foreground">
                {/* Wraps instead of cutting off: the date at the end matters. */}
                <span className="min-w-0 break-words" title={daysLabel(c)}>{setBy(c)}</span>
                {/* The same look as Edit at the top of the card. */}
                <button
                  type="button"
                  onClick={() => setRemoving(c)}
                  className="tap-target inline-flex shrink-0 items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                >
                  <Undo2 className="h-3.5 w-3.5" />
                  {t('deployments.undo.button', 'Undo')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </>
    );
  };

  const items: JourneyItem[] = deployments.map((d) => ({
    id: d.id,
    siteName: d.siteName,
    cameraName: d.cameraName,
    cameraHref: d.cameraName === null ? undefined : cameraPanelHref(projectId, d.cameraId),
    siteHref: d.siteId !== null ? sitePanelHref(projectId, d.siteId) : undefined,
    imagesHref: imagesHref(projectId, { cameraId: d.cameraId, firstDay: d.startDate, lastDay: d.endDate }),
    detailsHref: canEdit && !inOwnPanel ? deploymentPanelHref(projectId, d.id) : undefined,
    startDate: d.startDate,
    endDate: d.endDate,
    imageCount: d.imageCount,
  }));

  return (
    <>
      <DeploymentJourney
        items={items}
        emptyText={emptyText}
        onEdit={canEdit ? (item) => setEditing(byId.get(item.id) ?? null) : undefined}
        footer={canEdit ? footer : undefined}
      />

      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={() => removing && undo.mutate(removing)}
        title={t('deployments.undo.title', 'Undo this?')}
        body={
          removing
            ? t('deployments.undo.body', '{{days}}. The app works out the site of these days again, from the GPS or an earlier correction. Photos without GPS in these days have no site until it is set again.', { days: daysLabel(removing) })
            : ''
        }
        confirmLabel={t('deployments.undo.button', 'Undo')}
        variant="destructive"
        isPending={undo.isPending}
      />

      {editing && (
        <SetDeploymentDialog
          projectId={projectId}
          cameraId={editing.cameraId}
          cameraName={editing.cameraName}
          prefill={{
            deploymentId: editing.id,
            siteId: editing.siteId,
            fromDate: editing.startDate ?? today(),
            untilDate: editing.endDate,
            lat: editing.lat,
            lon: editing.lon,
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
};
