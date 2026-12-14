/**
 * The page every outbound integration uses (project admins).
 *
 * An integration is a notification channel for the project: when one of the
 * rules on its page fires, one item is posted to the other platform. The
 * page holds the connection (what the delivery worker recorded about it,
 * test, disconnect) and opens the rule sheets in that channel's mode. Sent
 * items are never changed again; the record stays here in Connect.
 *
 * Everything that is the same for every integration lives here: the header,
 * the about box, the connection row around the integration's own connect
 * form, the rule rows and sheets, and the disconnect dialog. A page passes
 * its texts and its connect form. Which rule types it offers comes from
 * PROJECT_SHEET_COPY, so one table decides that for the page and the sheets.
 */
import React, { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { ExternalLink, Loader2 } from 'lucide-react';
import { Card, CardContent } from './ui/Card';
import { Button, buttonVariants } from './ui/Button';
import { ConfirmDialog } from './ui/ConfirmDialog';
import { SettingRow, SettingRowDivider } from './ui/SettingRow';
import { ConnectionRow, type ConnectionRowProps } from './ConnectionRow';
import { useToast } from './ui/Toaster';
import type { Option } from './ui/MultiSelect';
import { DetectionAlertRulesSheet } from './DetectionAlertRulesSheet';
import { CameraAlertRulesSheet } from './CameraAlertRulesSheet';
import { TheftWatchSheet } from './TheftWatchSheet';
import { useProject } from '../contexts/ProjectContext';
import { useRuleOptions } from '../hooks/useRuleOptions';
import { integrationsApi, type IntegrationStatus } from '../api/integrations';
import { detectionAlertRulesApi } from '../api/detectionAlertRules';
import { cameraAlertRulesApi } from '../api/cameraAlertRules';
import { theftWatchApi } from '../api/theftWatch';
import { PROJECT_SHEET_COPY, sheetCopy, type ProjectChannel, type SheetKind } from '../utils/channels';
import { apiErrorMessage } from '../api/client';
import { connectionDetail, connectionPill } from '../utils/integrationStatus';

/** The connection row props that differ per integration: the connect form
 *  and the copy of its modals. */
export type ConnectionCopy = Omit<
  ConnectionRowProps,
  'title' | 'isConfigured' | 'pill' | 'statusDetail' | 'emptyDescription' | 'note'
  | 'onDisconnect' | 'onTest' | 'docsUrl'
>;

interface Props {
  channel: ProjectChannel;
  title: string;
  subtitle: string;
  docsUrl: string;
  logo: { src: string; alt: string };
  /** The paragraphs of the about box. */
  about: React.ReactNode;
  /** Start of the status line, such as which key or account is connected. */
  statusHint: (status: IntegrationStatus) => string;
  /** Status line before the first send or test. */
  untestedText: string;
  emptyDescription: React.ReactNode;
  /** The note under the row when nothing is connected, and when something
   *  is connected but no rule is active. */
  notes: { notConnected: string; noActiveRules: string };
  disconnect: { title: string; body: string; doneToast: string };
  /** The integration's connect form and modal copy. Gets the status, for a
   *  form that prefills, and a refresh to call once it saved. */
  connection: (ctx: { status?: IntegrationStatus; refreshStatus: () => void }) => ConnectionCopy;
  /** The only labels the platform takes. When set, a detection rule picks
   *  from these and must name at least one. Default: every label, and an
   *  empty pick means all of them. */
  species?: Option[];
}

const BUTTON_LABELS: Record<SheetKind, string> = {
  detection: t('notifications.detection.manage', 'Manage detection rules'),
  camera: t('integrations.page.manageCamera', 'Manage camera rules'),
  theft: t('integrations.page.manageTheft', 'Manage theft watch rules'),
};

const activeCount = (rules: { is_active: boolean }[] | undefined) =>
  (rules || []).filter((r) => r.is_active).length;

export const IntegrationPage: React.FC<Props> = ({
  channel, title, subtitle, docsUrl, logo, about, statusHint, untestedText,
  emptyDescription, notes, disconnect, connection, species,
}) => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const { selectedProject, canAdminCurrentProject } = useProject();
  const queryClient = useQueryClient();
  const toast = useToast();

  const [confirmRemove, setConfirmRemove] = useState(false);
  const [openSheet, setOpenSheet] = useState<SheetKind | null>(null);

  const ruleOptions = useRuleOptions(projectIdNum, selectedProject);
  const kinds = Object.keys(PROJECT_SHEET_COPY[channel]) as SheetKind[];
  const offers = (kind: SheetKind) => kinds.includes(kind);
  const enabled = projectIdNum > 0 && canAdminCurrentProject;

  const statusKey = [`integration-${channel}`, projectIdNum];
  const { data: status, isLoading } = useQuery({
    queryKey: statusKey,
    queryFn: () => integrationsApi.status(projectIdNum, channel),
    enabled,
  });
  const isConfigured = status?.is_configured ?? false;
  const refreshStatus = () => queryClient.invalidateQueries({ queryKey: statusKey });

  // Rule counts for the rows. Same keys as the sheets in this channel's
  // mode, so edits there refresh these badges. A rule type the channel does
  // not offer is never fetched.
  const { data: detectionRules } = useQuery({
    queryKey: ['detection-alert-rules', projectIdNum, channel],
    queryFn: () => detectionAlertRulesApi.list(projectIdNum, channel),
    enabled: enabled && offers('detection'),
  });
  const { data: cameraRules } = useQuery({
    queryKey: ['camera-alert-rules', projectIdNum, channel],
    queryFn: () => cameraAlertRulesApi.list(projectIdNum, channel),
    enabled: enabled && offers('camera'),
  });
  const { data: theftRules } = useQuery({
    queryKey: ['theft-watch-rules', projectIdNum, channel],
    queryFn: () => theftWatchApi.list(projectIdNum, channel),
    enabled: enabled && offers('theft'),
  });
  const rulesOf: Record<SheetKind, { is_active: boolean }[] | undefined> = {
    detection: detectionRules, camera: cameraRules, theft: theftRules,
  };

  const testMutation = useMutation({
    mutationFn: () => integrationsApi.test(projectIdNum, channel),
    // The test modal shows the outcome; refresh the row's health either way.
    onSettled: () => refreshStatus(),
  });

  const removeMutation = useMutation({
    mutationFn: () => integrationsApi.remove(projectIdNum, channel),
    onSuccess: () => {
      refreshStatus();
      setConfirmRemove(false);
      toast.success(disconnect.doneToast);
    },
    onError: (error: any) => {
      setConfirmRemove(false);
      toast.error(t('integrations.disconnect.failed', 'Could not disconnect. {{reason}}', { reason: apiErrorMessage(error) }));
    },
  });

  // Connection status shown on the row: a pill plus a one-line detail.
  const pill = connectionPill(status);
  const statusDetail = status
    ? connectionDetail(status, statusHint(status), untestedText)
    : null;

  // The note under the Connection row covers the two idle states the pill
  // does not: nothing connected, or connected but no active rule. A paused
  // rule sends nothing either, so this counts active rules. Waits for the
  // rule lists so it does not flash on every page open.
  const rulesLoaded = kinds.every((kind) => rulesOf[kind] !== undefined);
  const activeRules = kinds.reduce((sum, kind) => sum + activeCount(rulesOf[kind]), 0);
  const note = !isConfigured
    ? notes.notConnected
    : rulesLoaded && activeRules === 0
      ? notes.noActiveRules
      : null;

  const closeSheet = () => setOpenSheet(null);

  return (
    <div>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold mb-0">{title}</h1>
          <p className="text-sm text-gray-600 mt-1">{subtitle}</p>
        </div>
        <a
          href={docsUrl}
          target="_blank"
          rel="noreferrer"
          className={`${buttonVariants({ variant: 'outline' })} whitespace-nowrap self-start`}
        >
          <ExternalLink className="h-4 w-4 mr-2" />
          {t('integrations.page.documentation', 'Documentation')}
        </a>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-5 sm:gap-6 mb-6 rounded-lg border bg-muted/30 px-6 py-5">
        <img
          src={logo.src}
          alt={logo.alt}
          className="h-14 w-auto shrink-0 self-start sm:self-center"
        />
        <div className="flex-1 space-y-2 text-sm text-muted-foreground">{about}</div>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </div>
      ) : (
        <Card>
          <CardContent className="pt-6">
            <ConnectionRow
              title={t('integrations.page.connection', 'Connection')}
              isConfigured={isConfigured}
              pill={isConfigured ? pill : null}
              statusDetail={statusDetail}
              emptyDescription={emptyDescription}
              note={note}
              onDisconnect={() => setConfirmRemove(true)}
              onTest={async () => {
                try {
                  await testMutation.mutateAsync();
                } catch (e) {
                  throw new Error(apiErrorMessage(e));
                }
              }}
              docsUrl={docsUrl}
              {...connection({ status, refreshStatus })}
            />

            {kinds.map((kind) => {
              const count = activeCount(rulesOf[kind]);
              const copy = sheetCopy(channel, kind);
              return (
                <React.Fragment key={kind}>
                  <SettingRowDivider />
                  <SettingRow title={copy.rowLabel} description={copy.rowDescription}>
                    <Button type="button" variant="outline" size="sm" onClick={() => setOpenSheet(kind)}>
                      {BUTTON_LABELS[kind]}
                      {count > 0 && (
                        <span className="ml-2 inline-flex items-center justify-center min-w-[1.5rem] px-1.5 h-5 text-xs font-medium rounded-full bg-primary/10 text-primary">
                          {count}
                        </span>
                      )}
                    </Button>
                  </SettingRow>
                </React.Fragment>
              );
            })}
          </CardContent>
        </Card>
      )}

      {offers('detection') && (
        <DetectionAlertRulesSheet
          open={openSheet === 'detection'}
          onClose={closeSheet}
          projectId={projectIdNum}
          telegramLinked={false}
          speciesOptions={species ?? ruleOptions.speciesOptions}
          speciesRequired={species !== undefined}
          siteOptions={ruleOptions.siteOptions}
          defaultCooldownMinutes={ruleOptions.defaultCooldownMinutes}
          channel={channel}
        />
      )}
      {offers('camera') && (
        <CameraAlertRulesSheet
          open={openSheet === 'camera'}
          onClose={closeSheet}
          projectId={projectIdNum}
          telegramLinked={false}
          channel={channel}
        />
      )}
      {offers('theft') && (
        <TheftWatchSheet
          open={openSheet === 'theft'}
          onClose={closeSheet}
          projectId={projectIdNum}
          telegramLinked={false}
          siteOptions={ruleOptions.siteOptions}
          channel={channel}
        />
      )}

      <ConfirmDialog
        open={confirmRemove}
        onClose={() => setConfirmRemove(false)}
        onConfirm={() => removeMutation.mutate()}
        title={disconnect.title}
        body={disconnect.body}
        confirmLabel={t('connection.form.disconnect', 'Disconnect')}
        cancelLabel={t('integrations.disconnect.keep', 'Keep it')}
        variant="destructive"
        isPending={removeMutation.isPending}
      />
    </div>
  );
};
