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
import { IntegrationPage } from '../../components/IntegrationPage';
import { SensingCluesConnectModal } from '../../components/SensingCluesConnectModal';
import { useToast } from '../../components/ui/Toaster';

const DOCS_URL = 'https://connect.addaxai.com/integrations/sensingclues/';
const CENTRAL_URL = 'https://central.sensingclues.org/';

export const SensingCluesPage: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const queryClient = useQueryClient();
  const toast = useToast();

  return (
    <IntegrationPage
      channel="sensingclues"
      title="Sensing Clues"
      subtitle="Send detections and camera alerts to a Sensing Clues group as observations in the Cluey app."
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/sensingclues-logo.svg', alt: 'Sensing Clues' }}
      about={
        <>
          <p>
            Sensing Clues is a conservation technology platform from a non-profit foundation. Its
            field app Cluey lets rangers and researchers record observations into shared groups, so
            a team sees on one map what everyone recorded. Groups and their members are managed in
            Central, the web app.
          </p>
          <p>
            This integration makes the project one of those group members. When a rule on this
            page fires, the alert lands in your group as an observation with the annotated photo,
            placed at the camera's location, within seconds of the image arriving. The team handles
            it in Cluey like any other observation, while the full image record stays here in
            AddaxAI Connect.
          </p>
        </>
      }
      sentTerm="observation"
      statusHint={(status) =>
        status.group_id != null
          ? `${status.group_name || `Group ${status.group_id}`} as ${status.username}. `
          : ''
      }
      untestedText="Not checked yet. Send a test observation to see one land in your group."
      emptyDescription={
        <>
          Make a group in Cluey or{' '}
          <a href={CENTRAL_URL} target="_blank" rel="noreferrer" className="underline">Central</a>,
          then connect a Sensing Clues account that is a member of that group. The{' '}
          <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline">setup guide</a>{' '}
          walks you through it.
        </>
      }
      notes={{
        notConnected: 'No account is connected, so nothing is sent. The rules below stay as they are and start working again when one is connected.',
        noActiveRules: 'The account is connected, but no rules are active, so nothing is sent yet. Add a detection, camera or theft watch rule below to start posting observations.',
      }}
      disconnect={{
        title: 'Disconnect Sensing Clues?',
        body: 'The account and the group are forgotten and no more observations are sent. The rules stay and start working again when an account is connected.',
        doneToast: 'Sensing Clues disconnected',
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
              toast.success('Connected. Send a test observation to see one arrive in your group.');
            }}
          />
        ),
        testLabel: 'Send test observation',
        testModalTitle: 'Send a test observation',
        testExplanation: <>This posts a real observation to your Sensing Clues group, titled "Test from AddaxAI Connect", so you can see one arrive the way a real alert will. It stays in the group like any other observation.</>,
        testSuccessMessage: 'Test passed. The observation should appear in your Cluey group within a minute.',
        modalTitle: 'Connect Sensing Clues',
        replaceModalTitle: 'Change the connection',
        replaceLabel: 'Change connection',
      })}
    />
  );
};
