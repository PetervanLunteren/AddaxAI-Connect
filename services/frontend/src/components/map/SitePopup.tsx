/**
 * Site popup for the detection-rate map. Shows the selected metric for a site
 * plus the fixed context rows (detections, trap nights, coverage). Trap nights
 * always stay visible so effort-sensitive metrics like richness can be judged
 * honestly.
 */
import { t } from 'i18next';
import type { SiteFeatureProperties } from '../../api/types';
import type { MapMetric } from '../../utils/map-metrics';
import { formatDate } from '../../utils/datetime';

interface SitePopupProps {
  properties: SiteFeatureProperties;
  metric: MapMetric;
}

export function SitePopup({ properties, metric }: SitePopupProps) {
  const {
    site_name,
    deployment_count,
    first_date,
    last_date,
    trap_nights,
    detection_count,
  } = properties;
  const from = formatDate(first_date);

  return (
    <div className="p-1 min-w-[200px]">
      <div className="font-semibold text-base mb-2">{site_name}</div>

      <div className="space-y-1 text-sm">
        <div className="flex justify-between border-b pb-1 mb-1">
          <span className="text-muted-foreground">{metric.label}</span>
          <span className="font-semibold">
            {metric.formatValue(metric.siteValue(properties))}
          </span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('map.detections', 'Detections')}</span>
          <span className="font-medium">{detection_count}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('map.trapNights', 'Trap nights')}</span>
          <span className="font-medium">{trap_nights}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('map.deploymentsPooled', 'Deployments pooled')}</span>
          <span className="font-medium">{deployment_count}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('map.covered', 'Covered')}</span>
          <span className="font-medium">
            {last_date
              ? t('map.period', '{{from}} to {{to}}', { from, to: formatDate(last_date) })
              : t('map.periodOpen', '{{from}} to now', { from })}
          </span>
        </div>
      </div>
    </div>
  );
}
