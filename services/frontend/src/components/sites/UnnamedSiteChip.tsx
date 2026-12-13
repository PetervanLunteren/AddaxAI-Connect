/**
 * "Unnamed" marker for a site that still carries its placeholder name.
 *
 * One chip, used on the Sites page, so the naming to-do stays visible after
 * its update was answered. Renders nothing for a
 * real name.
 */
import React from 'react';
import { useTranslation } from 'react-i18next';
import { isAutoSiteName } from '../../utils/site-names';

export const UnnamedSiteChip: React.FC<{ name: string | null | undefined }> = ({ name }) => {
  const { t } = useTranslation();
  return isAutoSiteName(name) ? (
    <span
      className="inline-flex items-center px-2 py-0.5 text-xs font-medium rounded-full bg-[#0f6064]/10 text-[#0f6064]"
      title={t('sites.unnamed.hint', 'This site still has its automatic name. Give it a real one.')}
    >
      {t('sites.unnamed.chip', 'Unnamed')}
    </span>
  ) : null;
};
