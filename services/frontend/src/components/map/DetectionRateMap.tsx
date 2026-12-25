/**
 * Detection rate map component
 * Displays sites with detection rates as colored markers, clusters or hexbins
 */
import { apiErrorMessage } from '../../api/client';
import { t } from 'i18next';
import { useState, useMemo, useCallback, useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { MapContainer, useMap, useMapEvents } from 'react-leaflet';
import { latLngBounds } from 'leaflet';
import { useQuery } from '@tanstack/react-query';
import { statisticsApi } from '../../api/statistics';
import { useProject } from '../../contexts/ProjectContext';
import { BaseLayersControl, MapAttribution, MAP_MAX_ZOOM } from './BaseLayersControl';
import type { DetectionRateMapFilters } from '../../api/types';
import { calculateRateDomain, getRateColor, type RateRamp } from '../../lib/heat-color-scale';
import {
  generateHexGrid,
  aggregateSitesToHexes,
} from '../../utils/hex-grid';
import { MAP_METRICS, type MapMetricId } from '../../utils/map-metrics';
import { SiteMarker } from './SiteMarker';
import { HexbinLayer } from './HexbinLayer';
import { ClusterLayer } from './ClusterLayer';
import { MapLegend } from './MapLegend';
import { FullscreenControl } from './FullscreenControl';
import { CardCaption } from '../ui/CardCaption';
import 'leaflet/dist/leaflet.css';

export type ViewMode = 'points' | 'hexbins' | 'clusters';

interface DetectionRateMapProps {
  filters: DetectionRateMapFilters;
  viewMode: ViewMode;
  metric: MapMetricId;
  ramp: RateRamp;
  // One more part for the info line under the map (photos without a site).
  captionExtra?: ReactNode;
}

/**
 * Component to track zoom level and map bounds changes
 */
function MapEventHandler({
  onZoomChange,
  onBoundsChange
}: {
  onZoomChange: (zoom: number) => void;
  onBoundsChange: (bounds: L.LatLngBounds) => void;
}) {
  // React 19 types dropped the zero-argument useRef overload, so the initial
  // value has to be passed explicitly.
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const lastZoomTimeRef = useRef<number>(0);

  const map = useMapEvents({
    zoomend: (e) => {
      const now = Date.now();
      const zoom = e.target.getZoom();

      // Clear any pending updates
      if (debounceRef.current) {
        clearTimeout(debounceRef.current);
      }

      // Mark that a zoom just occurred
      lastZoomTimeRef.current = now;

      // Update both zoom and bounds together
      debounceRef.current = setTimeout(() => {
        const bounds = e.target.getBounds();
        onZoomChange(zoom);
        onBoundsChange(bounds);
      }, 300);
    },
    moveend: (e) => {
      const now = Date.now();
      const timeSinceZoom = now - lastZoomTimeRef.current;

      // Don't respond to moveend if it's within 5000ms of a zoom event
      // Leaflet's zoom animation can take 3+ seconds and fires moveend when complete
      if (timeSinceZoom < 5000) {
        return;
      }

      // Clear any pending updates
      if (debounceRef.current) {
        clearTimeout(debounceRef.current);
      }

      // Only update bounds on pure pan (no zoom)
      debounceRef.current = setTimeout(() => {
        const bounds = e.target.getBounds();
        onBoundsChange(bounds);
      }, 300);
    },
  });

  // Initialize zoom and bounds on mount
  useEffect(() => {
    const zoom = map.getZoom();
    const bounds = map.getBounds();
    onZoomChange(zoom);
    onBoundsChange(bounds);
  }, [map, onZoomChange, onBoundsChange]);

  return null;
}

function FitBounds({ points }: { points: [number, number][] }) {
  const map = useMap();
  const fitted = useRef(false);
  useEffect(() => {
    if (points.length === 0 || fitted.current) return;
    map.fitBounds(latLngBounds(points), { padding: [20, 20] });
    fitted.current = true;
  }, [points, map]);
  return null;
}

export function DetectionRateMap({ filters, viewMode, metric: metricId, ramp, captionExtra }: DetectionRateMapProps) {
  const { selectedProject } = useProject();
  const projectId = selectedProject?.id;
  const metric = MAP_METRICS[metricId];

  const [zoomLevel, setZoomLevel] = useState(12);
  const [mapBounds, setMapBounds] = useState<L.LatLngBounds | null>(null);

  const handleZoomChange = useCallback((zoom: number) => {
    setZoomLevel(zoom);
  }, []);

  const handleBoundsChange = useCallback((bounds: L.LatLngBounds) => {
    setMapBounds(bounds);
  }, []);

  // Fetch detection rate map data
  const { data, isLoading, error } = useQuery({
    queryKey: ['detection-rate-map', projectId, filters],
    throwOnError: false, // shows its own error
    queryFn: () => statisticsApi.getDetectionRateMap(projectId, filters),
    enabled: projectId !== undefined,
  });

  // Filter sites to only those visible in current viewport
  const visibleSites = useMemo(() => {
    if (!data?.features || !mapBounds) return data?.features || [];

    return data.features.filter((feature) => {
      const [lon, lat] = feature.geometry.coordinates;
      return mapBounds.contains([lat, lon]);
    });
  }, [data, mapBounds]);

  // The colour scale over the visible sites only. It ends at their 95th
  // percentile (the cap), so one busy site does not make the rest pale.
  const colorDomain = useMemo(
    () => calculateRateDomain((visibleSites ?? []).map((f) => metric.siteValue(f.properties))),
    [visibleSites, metric],
  );

  // Convert Leaflet bounds to bbox array for hex grid generation
  const bboxBounds = useMemo<[number, number, number, number] | null>(() => {
    if (!mapBounds) return null;
    const sw = mapBounds.getSouthWest();
    const ne = mapBounds.getNorthEast();
    return [sw.lng, sw.lat, ne.lng, ne.lat]; // [minLon, minLat, maxLon, maxLat]
  }, [mapBounds]);

  // Calculate hex cells count for description (only when in hexbins view)
  const hexCellsCount = useMemo(() => {
    if (viewMode !== 'hexbins' || !visibleSites || visibleSites.length === 0 || !bboxBounds) {
      return 0;
    }
    const hexGrid = generateHexGrid(bboxBounds, zoomLevel);
    const cells = aggregateSitesToHexes(visibleSites, hexGrid);
    return cells.length;
  }, [viewMode, visibleSites, bboxBounds, zoomLevel]);

  // Calculate map center (average of all site locations)
  const mapCenter = useMemo<[number, number]>(() => {
    if (!data?.features || data.features.length === 0) {
      return [52.0, 5.0]; // Default center (Netherlands)
    }

    const lats = data.features.map((f) => f.geometry.coordinates[1]);
    const lons = data.features.map((f) => f.geometry.coordinates[0]);

    const avgLat = lats.reduce((sum, lat) => sum + lat, 0) / lats.length;
    const avgLon = lons.reduce((sum, lon) => sum + lon, 0) / lons.length;

    return [avgLat, avgLon];
  }, [data]);

  const fitBoundsPoints = useMemo<[number, number][]>(() => {
    if (!data?.features || data.features.length === 0) return [];
    return data.features.map((f) => [f.geometry.coordinates[1], f.geometry.coordinates[0]] as [number, number]);
  }, [data]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-[600px]">
        <div className="text-muted-foreground">{t('map.loading', 'Loading map data...')}</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center h-[600px]">
        <div className="text-destructive-ink">
          {t('map.failed', 'Failed to load map, {{reason}}', { reason: apiErrorMessage(error) })}
        </div>
      </div>
    );
  }

  // Get description based on view mode
  const getViewDescription = () => {
    switch (viewMode) {
      case 'hexbins':
        return t('map.hexbinsHelp', {
          count: hexCellsCount,
          defaultValue_one: 'Sites are grouped into {{count}} hexagonal cell. Its color shows the value in the legend, over the sites within it.',
          defaultValue_other: "Sites are grouped into {{count}} hexagonal cells. Each hexagon's color shows the value in the legend, over the sites within it.",
        });
      case 'points':
        return t('map.pointsHelp', 'Each point is one site. Its color shows the value in the legend.');
      case 'clusters':
        return t('map.clustersHelp', "Nearby sites are grouped into clusters. Each cluster's color and number show the value in the legend, over the sites within it.");
      default:
        return '';
    }
  };

  return (
    <div className="relative">
      <MapContainer
        center={mapCenter}
        zoom={12}
        maxZoom={MAP_MAX_ZOOM}
        style={{ height: '600px', width: '100%', zIndex: 0 }}
        attributionControl={false}
        className="rounded-lg border border-border"
      >
        <MapAttribution />
        <BaseLayersControl />

        <MapEventHandler onZoomChange={handleZoomChange} onBoundsChange={handleBoundsChange} />
        <FitBounds points={fitBoundsPoints} />

        {/* Render markers, clusters, or hexbin layer based on view mode */}
        {viewMode === 'points' ? (
          visibleSites?.map((feature) => {
            const color = getRateColor(metric.siteValue(feature.properties), colorDomain.cap, ramp);

            return (
              <SiteMarker
                key={feature.id}
                feature={feature}
                color={color}
                metric={metric}
              />
            );
          })
        ) : viewMode === 'clusters' ? (
          visibleSites && (
            <ClusterLayer
              sites={visibleSites}
              metric={metric}
              cap={colorDomain.cap}
              ramp={ramp}
              getMarkerColor={(feature) => getRateColor(metric.siteValue(feature.properties), colorDomain.cap, ramp)}
            />
          )
        ) : (
          visibleSites && bboxBounds && (
            <HexbinLayer
              sites={visibleSites}
              zoomLevel={zoomLevel}
              mapBounds={bboxBounds}
              metric={metric}
              cap={colorDomain.cap}
              ramp={ramp}
            />
          )
        )}

        <MapLegend
          domain={colorDomain}
          ramp={ramp}
          title={metric.legendTitle}
          emptyLabel={metric.emptyLabel}
          formatShort={metric.formatShort}
        />
        <FullscreenControl />
      </MapContainer>

      <CardCaption
        className="mt-3"
        parts={[
          visibleSites && visibleSites.length > 0 && t('map.sitesShown', {
            count: visibleSites.length,
            defaultValue_one: '{{count}} site shown',
            defaultValue_other: '{{count}} sites shown',
          }),
          visibleSites && visibleSites.length > 0 && getViewDescription(),
          captionExtra,
        ]}
      />
    </div>
  );
}
