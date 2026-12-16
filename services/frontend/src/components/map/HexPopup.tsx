/**
 * Popup for a hexbin cell on the detection-rate map. Shows the cell's pooled
 * metric and the sites inside it. Trap nights stay visible on every metric so
 * effort-sensitive numbers like richness can be judged honestly.
 */
import { t } from 'i18next';
import type { HexCell } from '../../utils/hex-grid';
import type { MapMetric } from '../../utils/map-metrics';

interface HexPopupProps {
  hexCell: HexCell;
  metric: MapMetric;
  /** The cell's pooled metric value, computed by the layer. */
  value: number;
}

export function HexPopup({ hexCell, metric, value }: HexPopupProps) {
  const { trap_nights, detection_count, site_count, sites } = hexCell;

  return (
    <div className="p-2 min-w-[280px] max-w-[400px]">
      {/* Pooled metrics for the cell */}
      <div className="mb-3 pb-2 border-b border-gray-200">
        <div className="font-semibold text-gray-900 mb-1">{t('map.thisArea', 'This area')}</div>
        <div className="space-y-1 text-sm">
          <div className="flex justify-between">
            <span className="text-gray-600">{metric.label}</span>
            <span className="font-medium">{metric.formatValue(value)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-gray-600">{t('map.sites', 'Sites')}</span>
            <span className="font-medium">{site_count}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-gray-600">{t('map.trapNights', 'Trap nights')}</span>
            <span className="font-medium">{trap_nights}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-gray-600">{t('map.detections', 'Detections')}</span>
            <span className="font-medium">{detection_count}</span>
          </div>
        </div>
      </div>

      {/* The sites pooled into this cell */}
      <div>
        <div className="font-semibold text-gray-900 mb-2">
          {t('map.sites', 'Sites')} ({sites.length})
        </div>
        <div className="max-h-[200px] overflow-y-auto space-y-2">
          {sites.map((site) => {
            const { site_id, site_name, trap_nights, detection_count } =
              site.properties;
            const isEmpty = metric.isEmpty(site.properties);

            return (
              <div
                key={`site-${site_id}`}
                className="p-2 bg-gray-50 rounded text-xs space-y-1"
              >
                <div className="font-medium text-gray-900">{site_name}</div>
                <div className="flex justify-between text-gray-700">
                  <span>{t('mapMetric.effortValue', { count: trap_nights, defaultValue_one: '{{count}} trap night', defaultValue_other: '{{count}} trap nights' })}</span>
                  <span>
                    {t('map.detectionCount', {
                      count: detection_count,
                      defaultValue_one: '{{count}} detection',
                      defaultValue_other: '{{count}} detections',
                    })}
                  </span>
                </div>
                {!isEmpty && (
                  <div className="text-gray-700">
                    {metric.formatValue(metric.siteValue(site.properties))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
