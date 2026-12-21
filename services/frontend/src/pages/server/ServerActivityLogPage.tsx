/**
 * The activity log of the whole server, for server admins: the server
 * events and those of every project, also of a project that is gone. The
 * page body is shared with the project page (components/ActivityLog.tsx).
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityLog } from '../../components/ActivityLog';
import { ServerPageLayout } from '../../components/layout/ServerPageLayout';

export const ServerActivityLogPage: React.FC = () => {
  const { t } = useTranslation();

  return (
    <ServerPageLayout
      title={t('activityLog.server.title', 'Server activity log')}
      description={t('activityLog.server.description', 'What users changed, added and deleted on this server and in every project, newest first.')}
    >
      <ActivityLog projectId={null} />
    </ServerPageLayout>
  );
};
