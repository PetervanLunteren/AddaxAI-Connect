/**
 * Hexbin grid utilities for aggregating sites on the detection-rate map.
 *
 * The grid is made in screen pixels, with Leaflet's project and unproject,
 * the same way as in AddaxAI. So a hexagon is as large on screen at every
 * zoom level and every latitude, and the grid is fixed to the world: it does
 * not move when the map is panned.
 */
import { pointsWithinPolygon } from '@turf/points-within-polygon';
import { point, polygon, featureCollection } from '@turf/helpers';
import type { Feature, FeatureCollection, Polygon, Point } from 'geojson';
import type { LatLngBounds, Map as LeafletMap } from 'leaflet';
import type { SiteFeature, SiteFeatureProperties } from '../api/types';

export interface HexCell {
  hex: Feature<Polygon>;
  sites: SiteFeature[];
  trap_nights: number;
  detection_count: number;
  detection_rate: number;
  detection_rate_per_100: number;
  site_count: number;
}

// The radius of a hexagon on screen, centre to corner, in pixels.
const HEX_RADIUS_PX = 30;

/**
 * The hexagons that cover the given bounds at the given zoom level.
 *
 * @param map - The Leaflet map, for its projection
 * @param bounds - The bounds to cover, the viewport
 * @param zoom - The zoom level the bounds are shown at
 */
export function generateHexGrid(
  map: LeafletMap,
  bounds: LatLngBounds,
  zoom: number,
): FeatureCollection<Polygon> {
  // Flat-top hexagons: columns are 1.5 r apart and rows sqrt(3) r, and every
  // odd column sits half a row lower.
  const r = HEX_RADIUS_PX;
  const xStep = 1.5 * r;
  const yStep = Math.sqrt(3) * r;

  const nw = map.project(bounds.getNorthWest(), zoom);
  const se = map.project(bounds.getSouthEast(), zoom);

  // Columns and rows are counted from the pixel origin of the world, which
  // is what keeps the grid in place. One extra on each side, for the
  // hexagons that the edge of the bounds cuts through.
  const firstCol = Math.floor(nw.x / xStep) - 1;
  const lastCol = Math.ceil(se.x / xStep) + 1;
  const firstRow = Math.floor(nw.y / yStep) - 1;
  const lastRow = Math.ceil(se.y / yStep) + 1;

  const hexes: Feature<Polygon>[] = [];
  for (let col = firstCol; col <= lastCol; col++) {
    const cx = col * xStep;
    const isOdd = ((col % 2) + 2) % 2 === 1;
    for (let row = firstRow; row <= lastRow; row++) {
      const cy = row * yStep + (isOdd ? yStep / 2 : 0);

      const ring: [number, number][] = [];
      for (let i = 0; i < 6; i++) {
        const angle = (Math.PI / 3) * i;
        const corner = map.unproject([cx + r * Math.cos(angle), cy + r * Math.sin(angle)], zoom);
        ring.push([corner.lng, corner.lat]);
      }
      ring.push(ring[0]);

      hexes.push(polygon([ring]));
    }
  }

  return featureCollection(hexes);
}

/**
 * Aggregate sites into hex cells.
 *
 * For each hex that contains at least one site:
 * - Sum trap nights across the sites in it
 * - Sum detection counts across the sites in it
 * - Calculate the aggregated detection rate
 *
 * @param sites - Array of site features from the API
 * @param hexGridCollection - FeatureCollection of hexagon polygons
 * @returns Array of hex cells with aggregated metrics
 */
export function aggregateSitesToHexes(
  sites: SiteFeature[],
  hexGridCollection: FeatureCollection<Polygon>
): HexCell[] {
  // Convert site features to GeoJSON points for the spatial join.
  const sitePoints = featureCollection(
    sites.map((site) => {
      const [lon, lat] = site.geometry.coordinates;
      return point([lon, lat], site.properties);
    })
  );

  const hexCells: HexCell[] = [];

  // For each hex, find the sites within it and aggregate their metrics.
  for (const hex of hexGridCollection.features) {
    const sitesInHex = pointsWithinPolygon(sitePoints, hex);

    if (sitesInHex.features.length === 0) {
      continue;
    }

    // Rebuild the original site features (with full properties).
    const siteFeaturesInHex: SiteFeature[] = sitesInHex.features.map((pt) => {
      const props = pt.properties as SiteFeatureProperties;
      const [lon, lat] = (pt.geometry as Point).coordinates;
      return {
        type: 'Feature' as const, // eslint-disable-line i18next/no-literal-string
        id: `site-${props.site_id}`,
        geometry: {
          type: 'Point' as const, // eslint-disable-line i18next/no-literal-string
          coordinates: [lon, lat],
        },
        properties: props,
      };
    });

    let totalTrapNights = 0;
    let totalDetections = 0;
    const uniqueSites = new Set<number>();

    for (const site of siteFeaturesInHex) {
      totalTrapNights += site.properties.trap_nights;
      totalDetections += site.properties.detection_count;
      uniqueSites.add(site.properties.site_id);
    }

    const detectionRate = totalTrapNights > 0 ? totalDetections / totalTrapNights : 0;
    const detectionRatePer100 = detectionRate * 100;

    hexCells.push({
      hex,
      sites: siteFeaturesInHex,
      trap_nights: totalTrapNights,
      detection_count: totalDetections,
      detection_rate: detectionRate,
      detection_rate_per_100: detectionRatePer100,
      site_count: uniqueSites.size,
    });
  }

  return hexCells;
}
