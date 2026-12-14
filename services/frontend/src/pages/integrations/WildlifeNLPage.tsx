/**
 * WildlifeNL integration page (project admins).
 *
 * When a detection rule on this page fires, one detection is sent to
 * WildlifeNL with the facts only: species, time, place and confidence,
 * without the photo or a link. WildlifeNL has no place for camera or theft
 * alerts, so the page offers detection rules only. It refuses a species
 * that is not on its own list, so a rule picks from the project's labels
 * WildlifeNL knows, read from WildlifeNL with the saved login. The connection is a WildlifeNL login,
 * made in the two-step WildlifeNLConnectModal. The test only checks that
 * the login still works: a test detection would stay in WildlifeNL's open
 * data for good. The rest of the page is the shared IntegrationPage.
 */
import React from 'react';
import { useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Trans, useTranslation } from 'react-i18next';
import { IntegrationPage } from '../../components/IntegrationPage';
import { WildlifeNLConnectModal } from '../../components/WildlifeNLConnectModal';
import { useToast } from '../../components/ui/Toaster';
import { integrationsApi } from '../../api/integrations';
import { normalizeLabel } from '../../utils/labels';

const DOCS_URL = 'https://connect.addaxai.com/integrations/wildlifenl/';

export const WildlifeNLPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();
  const projectIdNum = projectId ? Number(projectId) : 0;
  const toast = useToast();
  const queryClient = useQueryClient();

  // Empty until the project is connected: the list is read with its login
  const speciesKey = ['wildlifenl-species', projectIdNum];
  const { data: knownSpecies } = useQuery({
    queryKey: speciesKey,
    queryFn: () => integrationsApi.wildlifeNLSpecies(projectIdNum),
    enabled: projectIdNum > 0,
    retry: false,
  });
  const species = (knownSpecies ?? []).map((label) => ({ label: normalizeLabel(label), value: label }));

  return (
    <IntegrationPage
      channel="wildlifenl"
      title="WildlifeNL"
      subtitle={t('integrations.wildlifenl.subtitle', 'Send animal detections to WildlifeNL, without the photo.')}
      docsUrl={DOCS_URL}
      logo={{ src: '/integrations/wildlifenl-logo.png', alt: 'WildlifeNL' }}
      about={
        <>
          <p>
            {t('integrations.wildlifenl.about', 'WildlifeNL is a Dutch research programme on how people and wild animals share the landscape. Its platform collects sightings from many sources, and its apps show them on a map and can warn people when an animal is seen in an area they follow.')}
          </p>
          <p>
            {t('integrations.wildlifenl.aboutProject', 'This integration makes the project one of those sources. When a rule on this page fires, WildlifeNL receives one detection with the species, the time, the camera\'s location and the confidence, marked as an AI prediction of the project\'s model. The photo is not sent, it stays here in AddaxAI Connect. WildlifeNL shares what it receives as open data, so only send what the project may share.')}
          </p>
        </>
      }
      statusHint={(status) => (status.username ? `${t('integrations.wildlifenl.accountHint', 'Account {{username}}.', { username: status.username })} ` : '')}
      untestedText={t('integrations.wildlifenl.untested', 'Not checked yet. Check the connection to see that WildlifeNL accepts the login and that the account may send detections.')}
      emptyDescription={
        <Trans
          i18nKey="integrations.wildlifenl.empty"
          defaults="Ask the WildlifeNL team to give your email address permission to send detections, then connect with that address here. The <guide>setup guide</guide> walks you through it."
          components={{
            guide: <a href={DOCS_URL} target="_blank" rel="noreferrer" className="underline" />,
          }}
        />
      }
      notes={{
        notConnected: t('integrations.account.notConnected', 'No account is connected, so nothing is sent. The rules below stay as they are and start working again when one is connected.'),
        noActiveRules: t('integrations.wildlifenl.noActiveRules', 'The account is connected, but no rules are active, so nothing is sent yet. Add a detection rule below to start sending detections.'),
      }}
      disconnect={{
        title: t('integrations.wildlifenl.disconnectTitle', 'Disconnect WildlifeNL?'),
        body: t('integrations.wildlifenl.disconnectBody', 'The login is forgotten and no more detections are sent. The rules stay and start working again when an account is connected.'),
        doneToast: t('integrations.wildlifenl.disconnected', 'WildlifeNL disconnected'),
      }}
      species={species}
      connection={({ status, refreshStatus }) => ({
        renderConnectModal: ({ onDone }) => (
          <WildlifeNLConnectModal
            projectId={projectIdNum}
            initialEmail={status?.username ?? ''}
            onDone={onDone}
            onSaved={() => {
              refreshStatus();
              queryClient.invalidateQueries({ queryKey: speciesKey });
              toast.success(t('integrations.wildlifenl.connected', 'Connected. Add a detection rule below to start sending detections.'));
            }}
          />
        ),
        testLabel: t('integrations.wildlifenl.testSend', 'Check connection'),
        testModalTitle: t('integrations.wildlifenl.testTitle', 'Check the connection'),
        testExplanation: t('integrations.wildlifenl.testExplanation', 'This asks WildlifeNL whether it still accepts the login and whether the account may send detections. Nothing is sent.'),
        testSuccessMessage: t('integrations.wildlifenl.testPassed', 'Connection works. WildlifeNL accepts the login and the account may send detections.'),
        modalTitle: t('integrations.wildlifenl.connectTitle', 'Connect WildlifeNL'),
        replaceModalTitle: t('integrations.account.changeTitle', 'Change the connection'),
        replaceLabel: t('integrations.account.change', 'Change connection'),
      })}
    />
  );
};
