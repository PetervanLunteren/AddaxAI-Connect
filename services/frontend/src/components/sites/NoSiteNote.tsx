/**
 * Says that a view leaves out photos without a site. Maps, occupancy, the
 * timeline, the trend per trap night and three exports need a place, and
 * a photo of a camera without GPS has none until a person sets its site.
 * They are left out there (never given a made-up place), and the view
 * says how many, so a number that differs from the dashboard has its
 * reason next to it.
 *
 * Quiet on purpose: the nudge to fix it is in Needs attention. A project
 * admin gets a link to the cameras with such photos; others only the
 * sentence, they cannot set a site.
 *
 * - noSiteSentence has the sentence for each view.
 * - useNoSiteText gives the sentence as one part of a card's info line
 *   (CardCaption), null when there is nothing to say. Always inside the
 *   card it explains, never a line of its own.
 * - The Exports page asks with ConfirmDialog before a download that
 *   leaves photos out, with NoSiteText as the body.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { useProject } from '../../contexts/ProjectContext';
import { useUnplacedPhotos } from '../../hooks/useUnplacedPhotos';
import { formatNumber } from '../../utils/numbers';

/**
 * The whole sentence per view. count picks the plural form, shown is the
 * same number written for people.
 */
export const noSiteSentence = {
  onMap: (count: number): string =>
    t('sites.noSite.onMap', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is not on this map.',
      defaultValue_other: '{{shown}} photos have no site yet and are not on this map.',
    }),
  onTimeline: (count: number): string =>
    t('sites.noSite.onTimeline', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is not on this timeline.',
      defaultValue_other: '{{shown}} photos have no site yet and are not on this timeline.',
    }),
  inTrapNightRate: (count: number): string =>
    t('sites.noSite.inTrapNightRate', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is not in this rate per 100 trap nights.',
      defaultValue_other: '{{shown}} photos have no site yet and are not in this rate per 100 trap nights.',
    }),
  inRates: (count: number): string =>
    t('sites.noSite.inRates', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is not in these rates.',
      defaultValue_other: '{{shown}} photos have no site yet and are not in these rates.',
    }),
  inOccupancy: (count: number): string =>
    t('sites.noSite.inOccupancy', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is not in these occupancy figures.',
      defaultValue_other: '{{shown}} photos have no site yet and are not in these occupancy figures.',
    }),
  inExport: (count: number): string =>
    t('sites.noSite.inExport', {
      count,
      shown: formatNumber(count),
      defaultValue_one: '{{shown}} photo has no site yet and is left out of this export.',
      defaultValue_other: '{{shown}} photos have no site yet and are left out of this export.',
    }),
};

type Sentence = (count: number) => string;

/**
 * The sentence and, for a project admin, the link to fix it. link=false
 * leaves the link out, for a card that is itself one link (the Dashboard
 * mini map): a link inside a link cannot be clicked.
 */
export const NoSiteText: React.FC<{ projectId: number; count: number; sentence: Sentence; link?: boolean }> = ({
  projectId, count, sentence, link = true,
}) => {
  const { isProjectAdmin } = useProject();
  const { t } = useTranslation();
  return (
    <span>
      {sentence(count)}
      {link && isProjectAdmin && (
        <>
          {' '}
          <Link to={`/projects/${projectId}/cameras?unplaced=yes`} className="underline hover:text-foreground">
            {t('sites.noSite.link', 'Set their site')}
          </Link>
        </>
      )}
    </span>
  );
};

/**
 * The sentence for a card's info line, or null: no such photos, a viewer
 * who never sees them, or a page with a site filter (hidden; the user
 * chose places, so these photos are out of every view anyway).
 */
export function useNoSiteText(
  projectId: number | undefined,
  sentence: Sentence,
  hidden = false,
  link = true,
): React.ReactNode | null {
  const count = useUnplacedPhotos(projectId);
  if (hidden || !count || projectId === undefined) return null;
  return <NoSiteText projectId={projectId} count={count} sentence={sentence} link={link} />;
}
