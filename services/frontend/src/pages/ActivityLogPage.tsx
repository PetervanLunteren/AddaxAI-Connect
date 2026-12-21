/**
 * The activity log of a project, for its admins: who did what, and when.
 * The page body is shared with the server page (components/ActivityLog.tsx).
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { ActivityLog } from '../components/ActivityLog';
import { PageHeader } from '../components/layout/PageHeader';

export const ActivityLogPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();

  return (
    <div>
      <PageHeader
        title={t('activityLog.page.title', 'Activity log')}
        caption={t('activityLog.page.description', 'What the users of this project changed, added and deleted, newest first.')}
      />
      <ActivityLog projectId={Number(projectId)} />
    </div>
  );
};
