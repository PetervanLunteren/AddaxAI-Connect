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
import { Trans, useTranslation } from 'react-i18next';
import { IntegrationPage } from '../../components/IntegrationPage';
import { useToast } from '../../components/ui/Toaster';
import { integrationsApi } from '../../api/integrations';
import { apiErrorMessage } from '../../api/client';

const DOCS_URL = 'https://connect.addaxai.com/integrations/earthranger/';
// The connections list, not the portal root: the host serves the SPA under
// a 404 for this path so it still boots, and it lands one step from the key.
const GUNDI_PORTAL_URL = 'https://gundiservice.org/connections/';
// The server writes this title, in English
const TEST_TITLE = 'Test from AddaxAI Connect'; // eslint-disable-line no-restricted-syntax

export const EarthRangerPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const toast = useToast();

  const configureMutation = useMutation({
    mutationFn: (apiKey: string) => integrationsApi.configureEarthRanger(projectIdNum, apiKey),
    onError: (error: any) => toast.error(t('integrations.earthranger.saveFailed', 'Could not save the key, {{reason}}', { reason: apiErrorMessage(error) })),
  });

  return (
    <IntegrationPage
      channel="earthranger"
      title="EarthRanger"
      subtitle={t('integrations.earthranger.subtitle', 'Send detections and camera alerts to an EarthRanger site as events on the ranger map.')}
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/earthranger-logo.svg', alt: t('integrations.earthranger.logo', 'EarthRanger, a product of Ai2') }}
      about={
        <>
          <p>
            {t('integrations.earthranger.about', 'EarthRanger is a free operations platform for protected areas, used by hundreds of parks and reserves worldwide. It gives ranger teams one live map of their area, with tracked animals, patrols, vehicles, and reported incidents, so they can see what is happening and decide where to act.')}
          </p>
          <p>
            {t('integrations.earthranger.aboutProject', 'This integration makes the project one of those report sources. When a rule on this page fires, the alert lands on the ranger map as an event with the annotated photo, placed at the camera\'s location, within seconds of the image arriving. Rangers handle it there like any other incident, while the full image record stays here in AddaxAI Connect.')}
          </p>
        </>
      }
      statusHint={(status) => (status.api_key_hint ? `${t('integrations.earthranger.keyHint', 'Key ending {{hint}}.', { hint: status.api_key_hint })} ` : '')}
      untestedText={t('integrations.earthranger.untested', 'Not tested yet. Send a test event to check the key and the route.')}
      emptyDescription={
        <Trans
          i18nKey="integrations.earthranger.empty"
          defaults="Set this up in the <portal>Gundi portal</portal>, then paste the connection's API key here. The <guide>setup guide</guide> walks you through it, including the EarthRanger event types your site needs."
          components={{
            portal: <a href={GUNDI_PORTAL_URL} target="_blank" rel="noreferrer" className="underline" />,
            guide: <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline" />,
          }}
        />
      }
      notes={{
        notConnected: t('integrations.earthranger.notConnected', 'No API key is saved, so nothing is sent. The rules below stay as they are and start working again when a key is saved.'),
        noActiveRules: t('integrations.earthranger.noActiveRules', 'The key is saved, but no rules are active, so nothing is sent yet. Add a detection, camera or theft watch rule below to start posting events.'),
      }}
      disconnect={{
        title: t('integrations.earthranger.disconnectTitle', 'Disconnect EarthRanger?'),
        body: t('integrations.earthranger.disconnectBody', 'The API key is forgotten and no more events are sent. The rules stay and start working again when a key is saved.'),
        doneToast: t('integrations.earthranger.disconnected', 'EarthRanger disconnected'),
      }}
      connection={({ refreshStatus }) => ({
        fields: [{ name: 'api_key', label: t('integrations.earthranger.keyLabel', 'Gundi API key'), placeholder: t('integrations.earthranger.keyLabel', 'Gundi API key'), secret: true }],
        onSave: async (values) => {
          await configureMutation.mutateAsync(values.api_key);
          refreshStatus();
          toast.success(t('integrations.earthranger.saved', 'API key saved. Send a test event to check the connection.'));
        },
        testExplanation: t('integrations.earthranger.testExplanation', 'This posts a real event to your EarthRanger map, titled "{{title}}", to check that your key and route work. Resolve it on the ranger map afterwards.', { title: TEST_TITLE }),
        testSuccessMessage: t('integrations.earthranger.testPassed', 'Test passed. The event should appear on your EarthRanger map within a minute.'),
        modalTitle: t('integrations.earthranger.connectTitle', 'Connect EarthRanger'),
        replaceModalTitle: t('integrations.earthranger.replaceTitle', 'Replace the Gundi API key'),
        saveLabel: t('integrations.earthranger.saveKey', 'Save key'),
        modalHelp: (
          <Trans
            i18nKey="integrations.earthranger.modalHelp"
            defaults="Open your connection in the <portal>Gundi portal</portal>, then its API key section, and paste it here."
            components={{
              portal: <a href={GUNDI_PORTAL_URL} target="_blank" rel="noreferrer" className="underline" />,
            }}
          />
        ),
      })}
    />
  );
};
