/**
 * The activity log of a project, for its admins: who did what, and when.
 * The page body is shared with the server page (components/ActivityLog.tsx).
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { ActivityLog } from '../components/ActivityLog';

export const ActivityLogPage: React.FC = () => {
  const { t } = useTranslation();
  const { projectId } = useParams<{ projectId: string }>();

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold mb-0">{t('activity.page.title', 'Activity log')}</h1>
        <p className="text-sm text-muted-foreground mt-1">
          {t('activity.page.description', 'What the users of this project changed, added and deleted, newest first.')}
        </p>
      </div>
      <ActivityLog projectId={Number(projectId)} />
    </div>
  );
};
