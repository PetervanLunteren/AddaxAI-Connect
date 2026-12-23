/**
 * Site merge target-picker.
 *
 * Merging fixes GPS-noise duplicates (two pins that are really the same place),
 * so the choice is spatial. The map (SitePickMap, shared with Set site) shows
 * every site: the source (the site being removed) in red, the picked target
 * (the survivor) in magenta, the other sites in the site colour. Click a site to pick it as
 * the target. Seeing
 * how close two pins sit is the clearest confirmation that they are one place.
 *
 * Selection only; the parent owns the chosen target id and runs the merge.
 */
import { useMemo } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import type { SiteListItem } from '../../api/sites';
import { ALERT_COLOR } from '../../lib/colors';
import { FOCUS_COLOR, SITE_COLOR, dotCss } from '../map/marker-style';
import { SitePickMap } from './SitePickMap';
import { formatNumber } from '../../utils/numbers';

// The shared map colours (marker-style.ts): the site a merge removes is
// the alert red, the one it keeps the focus magenta, the rest plain sites.
const REMOVED_COLOR = ALERT_COLOR;
const KEPT_COLOR = FOCUS_COLOR;
const OTHER_COLOR = SITE_COLOR;

interface Props {
  sites: SiteListItem[];
  // The site being merged away (fixed, not selectable).
  sourceSiteId: number;
  selectedTargetId: number | null;
  onSelectTarget: (siteId: number) => void;
  height?: number;
}

function LegendDot({ color }: { color: string }) {
  return <span className="inline-block align-middle" style={dotCss(color, 12)} />;
}

export function SiteMergePicker({
  sites,
  sourceSiteId,
  selectedTargetId,
  onSelectTarget,
  height = 420,
}: Props) {
  const { t } = useTranslation();
  // Every site has a NOT NULL location, so this filter is defensive only.
  const located = useMemo(
    () => sites.filter((s) => s.latitude != null && s.longitude != null),
    [sites],
  );
  const source = located.find((s) => s.id === sourceSiteId) ?? null;
  const others = useMemo(
    () => located.filter((s) => s.id !== sourceSiteId),
    [located, sourceSiteId],
  );
  const target =
    selectedTargetId != null
      ? others.find((s) => s.id === selectedTargetId) ?? null
      : null;

  const sourceName = <span className="font-medium">{source?.name}</span>;

  if (others.length === 0) {
    return (
      <p className="text-sm text-muted-foreground py-6 text-center">
        {t('sites.merge.noOther', 'There is no other site to merge into.')}
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <SitePickMap
        sites={sites}
        selectedId={selectedTargetId}
        onSelect={onSelectTarget}
        fixed={{ id: sourceSiteId, color: REMOVED_COLOR }}
        height={height}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <LegendDot color={REMOVED_COLOR} /> {t('sites.merge.removed', 'Removed')}
        </span>
        <span className="flex items-center gap-1.5">
          <LegendDot color={KEPT_COLOR} /> {t('sites.merge.destination', 'Destination')}
        </span>
        <span className="flex items-center gap-1.5">
          <LegendDot color={OTHER_COLOR} /> {t('sites.merge.otherSites', 'Other sites')}
        </span>
      </div>

      {/* Live summary of the merge that will run. Updates as the target is
          picked, so the action is explicit before confirming. */}
      <div className="rounded-md border bg-muted/40 p-3 text-sm">
        {target ? (
          <p>
            {/* The two counts are texts of their own: one sentence can hold
                only one plural. The names go in as elements, so a name is
                never read as markup. */}
            <Trans
              i18nKey="sites.merge.summary"
              defaults="<source/> will be merged into <target/>. Its {{deployments}} and {{images}} move to <target/>, then <source/> is removed. This cannot be undone."
              values={{
                deployments: t('sites.merge.deployments', {
                  count: source?.deployment_count ?? 0,
                  shown: formatNumber(source?.deployment_count ?? 0),
                  defaultValue_one: '{{shown}} deployment',
                  defaultValue_other: '{{shown}} deployments',
                }),
                images: t('sites.merge.images', {
                  count: source?.image_count ?? 0,
                  shown: formatNumber(source?.image_count ?? 0),
                  defaultValue_one: '{{shown}} image',
                  defaultValue_other: '{{shown}} images',
                }),
              }}
              components={{ source: sourceName, target: <span className="font-medium">{target.name}</span> }}
            />
          </p>
        ) : (
          <p className="text-muted-foreground">
            <Trans
              i18nKey="sites.merge.pick"
              defaults="Pick a site on the map to merge <source/> into."
              components={{ source: sourceName }}
            />
          </p>
        )}
      </div>
    </div>
  );
}
