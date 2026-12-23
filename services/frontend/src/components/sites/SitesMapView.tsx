/**
 * Sites map view.
 *
 * Plots each site as one marker. In "none" mode every marker is the plain brand colour
 * place colour. In a health mode (status, battery, signal) the marker takes the
 * colour of the worst camera at that site, with a legend, so a dead or low
 * camera is visible without opening anything. Mirrors the old cameras map (same
 * base layers, fit-to-bounds, fullscreen control, marker style). Clicking a
 * marker opens the site detail panel. Pins stay at their real spot; zoom in
 * to tell close sites apart.
 */
import { useMemo, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { t } from 'i18next';
import { MapContainer, useMap } from 'react-leaflet';
import L from 'leaflet';
import type { SiteListItem } from '../../api/sites';
import { FullscreenControl } from '../map/FullscreenControl';
import { FitBounds } from '../map/FitBounds';
import { BaseLayersControl, MapAttribution, MAP_MAX_ZOOM } from '../map/BaseLayersControl';
import { SiteMarkersLayer, SITE_COLOR } from './SiteMarkersLayer';
import { dotStyle } from '../map/marker-style';
import { getLegendItems, type ColorByMetric } from '../../utils/camera-colors';
import { getSiteColor, type SiteColorMode, type SiteHealth } from '../../utils/site-health';
import 'leaflet/dist/leaflet.css';

const LEGEND_TITLES: Record<ColorByMetric, string> = {
  status: t('sites.colour.status', 'Status'),
  battery: t('sites.colour.battery', 'Battery'),
  signal: t('sites.colour.signal', 'Signal'),
};

interface SitesMapViewProps {
  sites: SiteListItem[];
  onSiteClick: (siteId: number) => void;
  colorMode: SiteColorMode;
  siteHealth: Map<number, SiteHealth>;
}

// Bottom-right legend, added only while a health mode is active. Same Leaflet
// control pattern the cameras map used, so it sits inside the map pane with no
// z-index conflict with the filter bar above.
/* eslint-disable i18next/no-literal-string -- markup and styles for Leaflet, the words come in as variables */
function SiteMapLegend({ colorMode }: { colorMode: ColorByMetric }) {
  const map = useMap();
  useEffect(() => {
    const legend = new L.Control({ position: 'bottomright' });
    legend.onAdd = () => {
      const div = L.DomUtil.create('div', 'info legend');
      div.style.backgroundColor = 'white';
      div.style.padding = '10px';
      div.style.borderRadius = '4px';
      div.style.boxShadow = '0 2px 4px rgba(0,0,0,0.1)';
      const items = getLegendItems(colorMode);
      div.innerHTML = `
        <div style="font-size: 12px; font-weight: 600; margin-bottom: 8px;">
          ${LEGEND_TITLES[colorMode]}
        </div>
        ${items
          .map(
            (item) => `
          <div style="display: flex; align-items: center; margin-bottom: 4px;">
            <span style="${dotStyle(item.color, 14)}; margin-right: 8px; flex-shrink: 0;"></span>
            <span style="font-size: 11px;">${item.label}</span>
          </div>
        `,
          )
          .join('')}
      `;
      return div;
    };
    legend.addTo(map);
    return () => {
      legend.remove();
    };
  }, [map, colorMode]);
  return null;
}
/* eslint-enable i18next/no-literal-string */

export function SitesMapView({ sites, onSiteClick, colorMode, siteHealth }: SitesMapViewProps) {
  const { t } = useTranslation();
  const sitesWithLocation = useMemo(
    () => sites.filter((s) => s.latitude != null && s.longitude != null),
    [sites],
  );

  const points = useMemo<[number, number][]>(
    () => sitesWithLocation.map((s) => [s.latitude as number, s.longitude as number]),
    [sitesWithLocation],
  );

  const center = useMemo<[number, number]>(() => {
    if (points.length === 0) return [52.0, 5.0];
    const lat = points.reduce((a, p) => a + p[0], 0) / points.length;
    const lon = points.reduce((a, p) => a + p[1], 0) / points.length;
    return [lat, lon];
  }, [points]);

  if (sitesWithLocation.length === 0) {
    return (
      <div className="flex items-center justify-center h-[500px] bg-gray-50 rounded-lg border border-gray-200">
        <p className="text-muted-foreground">{t('sites.map.empty', 'No sites with location data to display.')}</p>
      </div>
    );
  }

  return (
    <div className="relative">
      <MapContainer
        center={center}
        zoom={12}
        maxZoom={MAP_MAX_ZOOM}
        style={{ height: '500px', width: '100%', zIndex: 0 }}
        attributionControl={false}
        className="rounded-lg border border-gray-200"
      >
        <MapAttribution />
        <BaseLayersControl />
        <FitBounds points={points} />
        <SiteMarkersLayer
          sites={sitesWithLocation}
          colorFor={(s) => getSiteColor(siteHealth.get(s.id), colorMode, SITE_COLOR)}
          onSiteClick={onSiteClick}
        />
        {colorMode !== 'none' && <SiteMapLegend colorMode={colorMode} />}
        <FullscreenControl />
      </MapContainer>
    </div>
  );
}
