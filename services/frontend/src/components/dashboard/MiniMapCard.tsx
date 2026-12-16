/**
 * Coarse detection map for the Explore tab. Prototype, built to decide
 * whether a small spatial overview earns its place here (TODO.md).
 *
 * Every site is a soft colored blob, darker means more detections per 100
 * trap nights. Data and colors come from the same endpoint and scale as the
 * insights map, so the two views can never disagree. The map is deliberately
 * dead as an instrument, no zoom, no pan, no popups, no legend. The whole
 * card is one link that opens the insights map with the same species, date
 * and site filters in its URL, where the real spatial exploration lives.
 *
 * react-leaflet treats bounds as mount-only, so the map re-mounts (key on
 * the feature set) whenever a filter changes the sites, to re-fit the view.
 *
 * The tile attribution is left off at this size; the identical tiles are
 * attributed one click away on the full map. Revisit if the card stays.
 */
import React, { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { HOVER_PILL } from './hover-pill';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { MapContainer, CircleMarker } from 'react-leaflet';
import { latLngBounds } from 'leaflet';
import { Card, CardHeader, CardTitle, CardContent } from '../ui/Card';
import { CardCaption } from '../ui/CardCaption';
import { noSiteSentence, useNoSiteText } from '../sites/NoSiteNote';
import { statisticsApi } from '../../api/statistics';
import type { LabelSource } from '../../api/types';
import { calculateRateDomain, getRateColor } from '../../lib/heat-color-scale';
import { LightBaseLayer, MapAttribution, MAP_MAX_ZOOM } from '../map/BaseLayersControl';
import 'leaflet/dist/leaflet.css';

interface MiniMapCardProps {
  projectId?: number;
  /** Comma-separated site ids, or undefined for all sites. */
  siteIds?: string;
  /** One species, or undefined for all species. */
  species?: string;
  startDate?: string;
  endDate?: string;
  /** Which labels to count. Undefined is the default, verified where available, else AI. */
  source?: LabelSource;
  /** Insights map URL carrying the current filters. */
  mapHref: string;
  /** Grid placement from the page. The card does not choose its own size. */
  className?: string;
}

export const MiniMapCard: React.FC<MiniMapCardProps> = ({
  projectId,
  siteIds,
  species,
  startDate,
  endDate,
  source,
  mapHref,
  className = '',
}) => {
  const { t } = useTranslation();
  // Photos without a site are not on the map. No link: the whole card is
  // one link to the full map, which has it.
  const noSite = useNoSiteText(
    projectId, noSiteSentence.onMap, siteIds !== undefined, false,
  );
  // Same query key shape as the insights map page, so navigating there after
  // an unfiltered look is served from cache.
  const filters = useMemo(
    () => ({
      species,
      start_date: startDate,
      end_date: endDate,
      site_ids: siteIds,
      source,
    }),
    [species, startDate, endDate, siteIds, source],
  );

  const { data, isLoading } = useQuery({
    queryKey: ['detection-rate-map', projectId, filters],
    queryFn: () => statisticsApi.getDetectionRateMap(projectId, filters),
    enabled: projectId !== undefined,
  });

  const features = data?.features ?? [];

  const domain = useMemo(
    () =>
      calculateRateDomain(features.map((f) => f.properties.detection_rate_per_100)),
    [features],
  );

  const bounds = useMemo(() => {
    if (features.length === 0) return null;
    return latLngBounds(
      features.map(
        (f) =>
          [f.geometry.coordinates[1], f.geometry.coordinates[0]] as [
            number,
            number,
          ],
      ),
    );
  }, [features]);

  // Re-mount the map when the visible sites change so the bounds re-fit.
  const mapKey = features.map((f) => f.id).join(',');

  return (
    <Card className={`group relative flex flex-col ${className}`}>
      <CardHeader className="pb-2">
        <CardTitle className="text-lg">{t('dashboard.map.title', 'Detection map')}</CardTitle>
        <p className="text-sm text-muted-foreground">
          {species
            ? t('dashboard.map.species', 'Darker sites have more detections of this species per 100 trap nights')
            : t('dashboard.map.all', 'Darker sites have more detections per 100 trap nights')}
        </p>
      </CardHeader>
      {/* A column: the map takes what is left after the info line, so the
          line stays inside the card. */}
      <CardContent className="flex flex-1 flex-col pb-6">
        <div className="relative min-h-[200px] flex-1 overflow-hidden rounded-md border">
          {isLoading ? (
            <div className="h-full animate-pulse bg-muted" />
          ) : !bounds ? (
            <p className="flex h-full items-center justify-center px-4 text-center text-sm text-muted-foreground">
              {t('dashboard.map.none', 'No sites with a location in this selection')}
            </p>
          ) : (
            <MapContainer
              key={mapKey}
              bounds={bounds}
              maxZoom={MAP_MAX_ZOOM}
              boundsOptions={{ padding: [24, 24], maxZoom: 12 }}
              style={{ height: '100%', width: '100%', zIndex: 0 }}
              zoomControl={false}
              attributionControl={false}
              dragging={false}
              scrollWheelZoom={false}
              doubleClickZoom={false}
              touchZoom={false}
              boxZoom={false}
              keyboard={false}
            >
              {/* Light base layer always, the blobs are the message and they
                  read best on the quietest background. The user's stored
                  base-layer choice applies to the real maps, not here. */}
              <MapAttribution />
              <LightBaseLayer />
              {features.map((feature) => {
                const [lon, lat] = feature.geometry.coordinates;
                // The same ramp and cap as the Insights map's default.
                const color = getRateColor(feature.properties.detection_rate_per_100, domain.cap);
                // Two stacked circles per site, a wide translucent halo and a
                // solid core, which reads as a coarse heat surface without a
                // heatmap library.
                return (
                  <React.Fragment key={feature.id}>
                    <CircleMarker
                      center={[lat, lon]}
                      radius={16}
                      pathOptions={{ stroke: false, fillColor: color, fillOpacity: 0.3 }}
                      interactive={false}
                    />
                    <CircleMarker
                      center={[lat, lon]}
                      radius={5}
                      pathOptions={{ stroke: false, fillColor: color, fillOpacity: 0.85 }}
                      interactive={false}
                    />
                  </React.Fragment>
                );
              })}
            </MapContainer>
          )}
        </div>
        <CardCaption className="mt-3" parts={[noSite]} />
      </CardContent>

      {/* One link over the whole card. The map ignores pointer events itself
          (every interaction is disabled), so this wins every click. */}
      <Link
        to={mapHref}
        aria-label={t('dashboard.map.openHint', 'Open the full map with these filters')}
        className="absolute inset-0 z-10 flex items-end justify-end p-4"
      >
        <span className={`pointer-events-none ${HOVER_PILL}`}>
          {t('dashboard.map.open', 'Open the full map')}
        </span>
      </Link>
    </Card>
  );
};
