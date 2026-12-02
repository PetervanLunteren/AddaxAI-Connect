/**
 * WildlifeNL integration page (project admins).
 *
 * When a detection rule on this page fires, one detection is sent to
 * WildlifeNL with the facts only: species, time, place and confidence,
 * without the photo or a link. WildlifeNL has no place for camera or theft
 * alerts, so the page offers detection rules only, and those can pick only
 * animals with a scientific name. The connection is a WildlifeNL login,
 * made in the two-step WildlifeNLConnectModal. The test only checks that
 * the login still works: a test detection would stay in WildlifeNL's open
 * data for good. The rest of the page is the shared IntegrationPage.
 */
import React from 'react';
import { useParams } from 'react-router-dom';
import { IntegrationPage } from '../../components/IntegrationPage';
import { WildlifeNLConnectModal } from '../../components/WildlifeNLConnectModal';
import { useToast } from '../../components/ui/Toaster';

const DOCS_URL = 'https://connect.addaxai.com/integrations/wildlifenl/';

export const WildlifeNLPage: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const toast = useToast();

  return (
    <IntegrationPage
      channel="wildlifenl"
      title="WildlifeNL"
      subtitle="Send animal detections to WildlifeNL, without the photo."
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/wildlifenl-logo.png', alt: 'WildlifeNL' }}
      about={
        <>
          <p>
            WildlifeNL is a Dutch research programme on how people and wild animals share the
            landscape. Its platform collects sightings from many sources, and its apps show them on
            a map and can warn people when an animal is seen in an area they follow.
          </p>
          <p>
            This integration makes the project one of those sources. When a rule on this page
            fires, WildlifeNL receives one detection with the species, the time, the camera's
            location and the confidence. The photo is not sent, it stays here in AddaxAI Connect.
            WildlifeNL shares what it receives as open data, so only send what the project may share.
          </p>
        </>
      }
      sentTerm="detection"
      statusHint={(status) => (status.username ? `Account ${status.username}. ` : '')}
      untestedText="Not checked yet. Check the connection to see that WildlifeNL accepts the login."
      emptyDescription={
        <>
          Ask the WildlifeNL team to give your email address permission to send detections, then
          connect with that address here. The{' '}
          <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline">setup guide</a>{' '}
          walks you through it.
        </>
      }
      notes={{
        notConnected: 'No account is connected, so nothing is sent. The rules below stay as they are and start working again when one is connected.',
        noActiveRules: 'The account is connected, but no rules are active, so nothing is sent yet. Add a detection rule below to start sending detections.',
      }}
      disconnect={{
        title: 'Disconnect WildlifeNL?',
        body: 'The login is forgotten and no more detections are sent. The rules stay and start working again when an account is connected.',
        doneToast: 'WildlifeNL disconnected',
      }}
      namedSpeciesOnly
      connection={({ status, refreshStatus }) => ({
        renderConnectModal: ({ onDone }) => (
          <WildlifeNLConnectModal
            projectId={projectIdNum}
            initialEmail={status?.username ?? ''}
            onDone={onDone}
            onSaved={() => {
              refreshStatus();
              toast.success('Connected. Add a detection rule below to start sending detections.');
            }}
          />
        ),
        testLabel: 'Check connection',
        testModalTitle: 'Check the connection',
        testExplanation: <>This asks WildlifeNL whether it still accepts the login. Nothing is sent.</>,
        testSuccessMessage: 'Connection works. WildlifeNL accepts the login.',
        modalTitle: 'Connect WildlifeNL',
        replaceModalTitle: 'Change the connection',
        replaceLabel: 'Change connection',
      })}
    />
  );
};
