/**
 * Sensing Clues integration page (project admins).
 *
 * When a rule on this page fires, one observation with the photo is posted
 * into the project's Cluey group. The connection is the Cluey account that
 * posts and the group it posts into, set in the two-step
 * SensingCluesConnectModal. The rest of the page is the shared
 * IntegrationPage.
 *
 * The modal asks Sensing Clues which groups the account belongs to, so
 * nobody looks a group number up in Central, and a group that would be
 * refused is never offered. That lookup leaves the account refused for
 * about a second, which is why it happens here while someone is typing and
 * never while alerts are going out.
 */
import React from 'react';
import { useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { Trans, useTranslation } from 'react-i18next';
import { IntegrationPage } from '../../components/IntegrationPage';
import { SensingCluesConnectModal } from '../../components/SensingCluesConnectModal';
import { useToast } from '../../components/ui/Toaster';

const DOCS_URL = 'https://connect.addaxai.com/integrations/sensingclues/';
const CENTRAL_URL = 'https://central.sensingclues.org/';
// The server writes this title, in English
const TEST_TITLE = 'Test from AddaxAI Connect'; // eslint-disable-line no-restricted-syntax

export const SensingCluesPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const queryClient = useQueryClient();
  const toast = useToast();

  return (
    <IntegrationPage
      channel="sensingclues"
      title="Sensing Clues"
      subtitle={t('integrations.sensingclues.subtitle', 'Send detections and camera alerts to a Sensing Clues group as observations in the Cluey app.')}
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/sensingclues-logo.svg', alt: 'Sensing Clues' }}
      about={
        <>
          <p>
            {t('integrations.sensingclues.about', 'Sensing Clues is a conservation technology platform from a non-profit foundation. Its field app Cluey lets rangers and researchers record observations into shared groups, so a team sees on one map what everyone recorded. Groups and their members are managed in Central, the web app.')}
          </p>
          <p>
            {t('integrations.sensingclues.aboutProject', 'This integration makes the project one of those group members. When a rule on this page fires, the alert lands in your group as an observation with the annotated photo, placed at the camera\'s location, within seconds of the image arriving. The team handles it in Cluey like any other observation, while the full image record stays here in AddaxAI Connect.')}
          </p>
        </>
      }
      statusHint={(status) =>
        status.group_id != null
          ? `${t('integrations.sensingclues.accountHint', '{{group}} as {{username}}.', {
              group: status.group_name || t('integrations.sensingclues.groupNumber', 'Group {{id}}', { id: status.group_id }),
              username: status.username,
            })} `
          : ''
      }
      untestedText={t('integrations.sensingclues.untested', 'Not checked yet. Send a test observation to see one land in your group.')}
      emptyDescription={
        <Trans
          i18nKey="integrations.sensingclues.empty"
          defaults="Make a group in Cluey or <central>Central</central>, then connect a Sensing Clues account that is a member of that group. The <guide>setup guide</guide> walks you through it."
          components={{
            central: <a href={CENTRAL_URL} target="_blank" rel="noreferrer" className="underline" />,
            guide: <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline" />,
          }}
        />
      }
      notes={{
        notConnected: t('integrations.account.notConnected', 'No account is connected, so nothing is sent. The rules below stay as they are and start working again when one is connected.'),
        noActiveRules: t('integrations.sensingclues.noActiveRules', 'The account is connected, but no rules are active, so nothing is sent yet. Add a detection, camera or theft watch rule below to start posting observations.'),
      }}
      disconnect={{
        title: t('integrations.sensingclues.disconnectTitle', 'Disconnect Sensing Clues?'),
        body: t('integrations.sensingclues.disconnectBody', 'The account and the group are forgotten and no more observations are sent. The rules stay and start working again when an account is connected.'),
        doneToast: t('integrations.sensingclues.disconnected', 'Sensing Clues disconnected'),
      }}
      connection={({ status, refreshStatus }) => ({
        renderConnectModal: ({ onDone }) => (
          <SensingCluesConnectModal
            projectId={projectIdNum}
            initialUsername={status?.username ?? ''}
            onDone={onDone}
            onSaved={() => {
              refreshStatus();
              // Connecting seeds the default detection rule, so the badge and
              // the "no rules active" note must see the fresh list too.
              queryClient.invalidateQueries({ queryKey: ['detection-alert-rules', projectIdNum, 'sensingclues'] });
              toast.success(t('integrations.sensingclues.connected', 'Connected. Send a test observation to see one arrive in your group.'));
            }}
          />
        ),
        testLabel: t('integrations.sensingclues.testSend', 'Send test observation'),
        testModalTitle: t('integrations.sensingclues.testTitle', 'Send a test observation'),
        testExplanation: t('integrations.sensingclues.testExplanation', 'This posts a real observation to your Sensing Clues group, titled "{{title}}", so you can see one arrive the way a real alert will. It stays in the group like any other observation.', { title: TEST_TITLE }),
        testSuccessMessage: t('integrations.sensingclues.testPassed', 'Test passed. The observation should appear in your Cluey group within a minute.'),
        modalTitle: t('integrations.sensingclues.connectTitle', 'Connect Sensing Clues'),
        replaceModalTitle: t('integrations.account.changeTitle', 'Change the connection'),
        replaceLabel: t('integrations.account.change', 'Change connection'),
      })}
    />
  );
};
