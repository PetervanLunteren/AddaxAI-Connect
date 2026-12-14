/**
 * API keys of the whole server, for server admins: the keys another platform
 * reads every project with. The page body is shared with the project page
 * (components/ApiKeys.tsx).
 */
import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Plus } from 'lucide-react';
import { ApiKeys } from '../../components/ApiKeys';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';
import { Button } from '../../components/ui/Button';

export const ServerApiKeysPage: React.FC = () => {
  const { t } = useTranslation();
  const [createOpen, setCreateOpen] = useState(false);

  return (
    <ServerPageLayout
      title={t('apiKeys.server.title', 'Server API keys')}
      description={t('apiKeys.server.description', 'These keys work in every project on this server. A key for one project is made in that project, under Integrations.')}
      action={
        <Button size="sm" onClick={() => setCreateOpen(true)} className="self-start whitespace-nowrap">
          <Plus className="h-4 w-4 mr-2" />
          {t('apiKeys.create.button', 'Create key')}
        </Button>
      }
    >
      <ApiKeys projectId={null} createOpen={createOpen} onCreateClose={() => setCreateOpen(false)} />
    </ServerPageLayout>
  );
};
