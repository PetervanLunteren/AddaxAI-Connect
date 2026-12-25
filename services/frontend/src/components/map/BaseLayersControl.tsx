/**
 * Shared base-layer control for every map in the app.
 *
 * Renders Leaflet's native in-map layers control (top-right) with Light /
 * Satellite / Street, and persists the choice to one shared localStorage key
 * so it carries across the sites map, cameras map, insights map and the site
 * location picker. Drop it inside any <MapContainer>; overlays (markers, hex
 * grids, legends) stay as normal MapContainer children and always show.
 *
 * Light is the OpenFreeMap Positron vector style, drawn by MapLibre GL. It
 * replaced the visually identical CARTO Positron raster tiles when CARTO
 * started watermarking keyless requests (August 2026). OpenFreeMap needs no
 * key and has no usage limits. MapLibre needs WebGL2, so devices without it
 * fall back to the Street raster tiles.
 */
import { t } from 'i18next';
import L from 'leaflet';
import { lazy, Suspense } from 'react';
import { AttributionControl, LayersControl, TileLayer, useMapEvents } from 'react-leaflet';
import { isDark } from '../../theme';

// Loaded only when a map actually renders, keeps maplibre-gl out of the
// main bundle.
const MapLibreGLLayer = lazy(() => import('./MapLibreGLLayer'));

const STORAGE_KEY = 'map-baselayer';

/**
 * Zoom limit for every map that uses these base layers. Set it on the
 * MapContainer, not only on a layer: Leaflet takes an unset map limit from
 * the layers that happen to be mounted, and the Light layer loads lazily.
 * A fitBounds on a single point in that window zooms to Infinity and
 * MapLibre crashes in its matrix math on init.
 */
export const MAP_MAX_ZOOM = 18;

// Every outside host on this page is allowed in the Content-Security-Policy
// in services/frontend/nginx.conf. A new or changed layer host must be added
// there too, or the browser blocks it and the map stays blank.
// The quiet street map: light, or dark in the dark look.
const LIGHT_STYLE_URL = `https://tiles.openfreemap.org/styles/${isDark() ? 'dark' : 'positron'}`;

// Hardcoded on purpose, like the two raster layers below. The plugin hands
// this to Leaflet's attribution control, which writes it with innerHTML and
// sanitises nothing, so it must never come from the style server.
//
// Trimmed to what openfreemap.org asks for minus the part they call optional,
// their own name. What is left is required: OpenMapTiles built the tiles and
// OpenStreetMap is the data.
const LIGHT_ATTRIBUTION =
  /* eslint-disable no-restricted-syntax -- the credit the makers ask for, word for word */
  '<a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> ' +
  'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>';

export const SATELLITE_LAYER = {
  url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  // Esri's service hands back a 130-character list of its imagery suppliers.
  // Shortened to the credit itself, which is the common practice and keeps the
  // line quiet. Restore the full list if Esri ever asks for it.
  attribution: 'Tiles &copy; <a href="https://www.esri.com/" target="_blank">Esri</a>',
};

export const STREET_LAYER = {
  url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  attribution:
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
};
/* eslint-enable no-restricted-syntax */

// The 'positron' key predates the OpenFreeMap switch; it stays so stored
// preferences keep working.
const LAYERS = [
  { key: 'positron', name: isDark() ? t('mapLayer.dark', 'Dark') : t('mapLayer.light', 'Light') },
  { key: 'satellite', name: t('mapLayer.satellite', 'Satellite') },
  { key: 'osm', name: t('mapLayer.street', 'Street') },
];

// The zoom buttons Leaflet puts on every map
L.Control.Zoom.mergeOptions({
  zoomInTitle: t('map.zoomIn', 'Zoom in'),
  zoomOutTitle: t('map.zoomOut', 'Zoom out'),
});

let hasWebGL2: boolean | null = null;

function supportsWebGL2(): boolean {
  if (hasWebGL2 === null) {
    try {
      hasWebGL2 = !!document.createElement('canvas').getContext('webgl2');
    } catch {
      hasWebGL2 = false;
    }
  }
  return hasWebGL2;
}

/**
 * The credit line for any map. Bottom left because every map already uses the
 * bottom right for something: the insights legend, and the dashboard card's own
 * "Open the full map" pill. Leaflet's own name is dropped, it is a courtesy
 * credit and not one the tile providers ask for.
 *
 * Give the MapContainer `attributionControl={false}` and render this instead,
 * so all maps agree on the corner and the wording.
 */
export function MapAttribution() {
  return <AttributionControl position="bottomleft" prefix={false} />;
}

/**
 * The Light base layer on its own, for maps without a layer control
 * (dashboard mini map). Vector style when the device can draw it,
 * Street raster tiles when it cannot.
 */
export function LightBaseLayer() {
  if (!supportsWebGL2()) {
    return <TileLayer url={STREET_LAYER.url} attribution={STREET_LAYER.attribution} />;
  }
  return (
    <Suspense fallback={null}>
      <MapLibreGLLayer
        styleUrl={LIGHT_STYLE_URL}
        maxZoom={MAP_MAX_ZOOM}
        attribution={LIGHT_ATTRIBUTION}
      />
    </Suspense>
  );
}

function PersistBaseLayer() {
  useMapEvents({
    baselayerchange(e) {
      const match = LAYERS.find((l) => l.name === e.name);
      if (match) localStorage.setItem(STORAGE_KEY, match.key);
    },
  });
  return null;
}

/**
 * `initial` starts this map on that layer whatever was chosen last, for a
 * map where one layer is the point (satellite in the deployment panel:
 * the landscape shows whether a move is real). Switching still works.
 */
export function BaseLayersControl({ initial }: { initial?: 'positron' | 'satellite' | 'osm' } = {}) {
  const stored = localStorage.getItem(STORAGE_KEY);
  const checkedKey = initial ?? (LAYERS.some((l) => l.key === stored) ? stored : 'positron');
  // The Light layer loads lazily and so registers with the control after the
  // raster layers. Sorting by our own order keeps the menu stable.
  const order = LAYERS.map((l) => l.name);
  return (
    <>
      <LayersControl
        position="topright"
        sortLayers
        sortFunction={(_a, _b, nameA, nameB) => order.indexOf(nameA) - order.indexOf(nameB)}
      >
        <LayersControl.BaseLayer name={LAYERS[0].name} checked={checkedKey === 'positron'}>
          <LightBaseLayer />
        </LayersControl.BaseLayer>
        <LayersControl.BaseLayer name={LAYERS[1].name} checked={checkedKey === 'satellite'}>
          <TileLayer url={SATELLITE_LAYER.url} attribution={SATELLITE_LAYER.attribution} />
        </LayersControl.BaseLayer>
        <LayersControl.BaseLayer name={LAYERS[2].name} checked={checkedKey === 'osm'}>
          <TileLayer url={STREET_LAYER.url} attribution={STREET_LAYER.attribution} />
        </LayersControl.BaseLayer>
      </LayersControl>
      <PersistBaseLayer />
    </>
  );
}
