/**
 * EarthRanger integration page (project admins).
 *
 * When a rule on this page fires, one event with the photo is posted to the
 * ranger map through Gundi. The connection is the Gundi API key, saved with
 * the default fields form of the connection row. The rest of the page is
 * the shared IntegrationPage.
 */
import React from 'react';
import { useParams } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { IntegrationPage } from '../../components/IntegrationPage';
import { useToast } from '../../components/ui/Toaster';
import { integrationsApi } from '../../api/integrations';
import { errorDetail } from '../../utils/integrationStatus';

const DOCS_URL = 'https://connect.addaxai.com/integrations/earthranger/';
// The connections list, not the portal root: the host serves the SPA under
// a 404 for this path so it still boots, and it lands one step from the key.
const GUNDI_PORTAL_URL = 'https://gundiservice.org/connections/';

export const EarthRangerPage: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const toast = useToast();

  const configureMutation = useMutation({
    mutationFn: (apiKey: string) => integrationsApi.configureEarthRanger(projectIdNum, apiKey),
    onError: (error: any) => toast.error(`Could not save the key: ${errorDetail(error)}`),
  });

  return (
    <IntegrationPage
      channel="earthranger"
      title="EarthRanger"
      subtitle="Send detections and camera alerts to an EarthRanger site as events on the ranger map."
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/earthranger-logo.svg', alt: 'EarthRanger, a product of Ai2' }}
      about={
        <>
          <p>
            EarthRanger is a free operations platform for protected areas, used by hundreds of
            parks and reserves worldwide. It gives ranger teams one live map of their area, with
            tracked animals, patrols, vehicles, and reported incidents, so they can see what is
            happening and decide where to act.
          </p>
          <p>
            This integration makes the project one of those report sources. When a rule on this
            page fires, the alert lands on the ranger map as an event with the annotated photo,
            placed at the camera's location, within seconds of the image arriving. Rangers handle
            it there like any other incident, while the full image record stays here in AddaxAI
            Connect.
          </p>
        </>
      }
      sentTerm="event"
      statusHint={(status) => (status.api_key_hint ? `Key ending ${status.api_key_hint}. ` : '')}
      untestedText="Not tested yet. Send a test event to check the key and the route."
      emptyDescription={
        <>
          Set this up in the{' '}
          <a href={GUNDI_PORTAL_URL} target="_blank" rel="noreferrer" className="underline">Gundi portal</a>,
          then paste the connection's API key here. The{' '}
          <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline">setup guide</a>{' '}
          walks you through it, including the EarthRanger event types your site needs.
        </>
      }
      notes={{
        notConnected: 'No API key is saved, so nothing is sent. The rules below stay as they are and start working again when a key is saved.',
        noActiveRules: 'The key is saved, but no rules are active, so nothing is sent yet. Add a detection, camera or theft watch rule below to start posting events.',
      }}
      disconnect={{
        title: 'Disconnect EarthRanger?',
        body: 'The API key is forgotten and no more events are sent. The rules stay and start working again when a key is saved.',
        doneToast: 'EarthRanger disconnected',
      }}
      connection={({ refreshStatus }) => ({
        fields: [{ name: 'api_key', label: 'Gundi API key', placeholder: 'Gundi API key', secret: true }],
        onSave: async (values) => {
          await configureMutation.mutateAsync(values.api_key);
          refreshStatus();
          toast.success('API key saved. Send a test event to check the connection.');
        },
        testExplanation: <>This posts a real event to your EarthRanger map, titled "Test from AddaxAI Connect", to check that your key and route work. Resolve it on the ranger map afterwards.</>,
        testSuccessMessage: 'Test passed. The event should appear on your EarthRanger map within a minute.',
        modalTitle: 'Connect EarthRanger',
        replaceModalTitle: 'Replace the Gundi API key',
        saveLabel: 'Save key',
        modalHelp: (
          <>Open your connection in the{' '}
            <a href={GUNDI_PORTAL_URL} target="_blank" rel="noreferrer" className="underline">Gundi portal</a>,
            then its API key section, and paste it here.</>
        ),
      })}
    />
  );
};
