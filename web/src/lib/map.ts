import * as maplibregl from 'maplibre-gl'
import type { ErrorEvent, MapOptions, StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

// Point MapLibre at its worker explicitly: Vite's dependency pre-bundling breaks the relative URL it uses by default.
maplibregl.setWorkerUrl(workerUrl)

export const AHSA_CENTER: [number, number] = [49.62, 25.43]

/**
 * Same look as the Al-Ahsa Amana's "مستكشف الأحساء الجغرافي": Esri World Imagery underneath, and the Amana's own
 * published layers drawn on top straight from its ArcGIS server (land use parcels, streets, district boundaries).
 */
const AMANA = 'https://gis-2025.alhasa.gov.sa/server/rest/services/AlhasaGeographicalExplorer'
const AMANA_ATTR = '<a href="https://gis-2026.alhasa.gov.sa/portal/apps/webappviewer/index.html?id=56d562327701419887f54d61407b1f31" target="_blank" rel="noopener">© أمانة الأحساء</a>'

/** One raster tile from an ArcGIS MapServer "export" (MapLibre fills in {bbox-epsg-3857}). */
function amanaTiles(service: string, extra: Record<string, string> = {}, size = 512): string[] {
  const q = new URLSearchParams({ bboxSR: '3857', imageSR: '3857', size: `${size},${size}`, format: 'png32',
    transparent: 'true', f: 'image', ...extra })
  return [`${AMANA}/${service}/MapServer/export?bbox={bbox-epsg-3857}&${q}`]
}

/** District and municipality outlines only (the Amana's default fill would hide the imagery). */
const OUTLINES = JSON.stringify([
  { id: 4, source: { type: 'mapLayer', mapLayerId: 4 }, drawingInfo: { renderer: { type: 'simple', symbol: {
    type: 'esriSFS', style: 'esriSFSNull', outline: { type: 'esriSLS', style: 'esriSLSSolid', color: [255, 255, 255, 255], width: 2.2 } } } } },
  { id: 3, source: { type: 'mapLayer', mapLayerId: 3 }, drawingInfo: { renderer: { type: 'simple', symbol: {
    type: 'esriSFS', style: 'esriSFSNull', outline: { type: 'esriSLS', style: 'esriSLSDash', color: [255, 255, 255, 200], width: 1.2 } } } } },
])

export const AMANA_STYLE: StyleSpecification = {
  version: 8,
  glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  sources: {
    imagery: {
      type: 'raster', tileSize: 256, maxzoom: 19,
      tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
      attribution: 'صور فضائية: Esri, Maxar, Earthstar Geographics',
    },
    'amana-admin': { type: 'raster', tileSize: 512, tiles: amanaTiles('Administrative', { dynamicLayers: OUTLINES }), attribution: AMANA_ATTR },
    'amana-parcels': { type: 'raster', tileSize: 512, tiles: amanaTiles('AlhasaSubDivisionParcelS', { layers: 'show:0' }) },
    'amana-roads': { type: 'raster', tileSize: 512, tiles: amanaTiles('Roads_and_Streets', { layers: 'show:0,1' }) },
  },
  layers: [
    { id: 'imagery', type: 'raster', source: 'imagery' },
    // scale ranges follow the Amana web map: parcels from ~1:12,000, streets from ~1:60,000, districts from ~1:570,000
    { id: 'amana-parcels', type: 'raster', source: 'amana-parcels', minzoom: 15, paint: { 'raster-opacity': 0.55 } },
    { id: 'amana-admin', type: 'raster', source: 'amana-admin', minzoom: 9.5, paint: { 'raster-opacity': 0.85 } },
    { id: 'amana-roads', type: 'raster', source: 'amana-roads', minzoom: 13, paint: { 'raster-opacity': 0.95 } },
  ],
}

/** Override with VITE_MAP_STYLE (a style URL) to use another basemap. */
const STYLE_URL: string | StyleSpecification = import.meta.env.VITE_MAP_STYLE || AMANA_STYLE

/** Fallback if the vector style can't load: OSM raster tiles (light use only, per OSM tile policy). */
const RASTER_STYLE: StyleSpecification = {
  version: 8,
  glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  sources: {
    osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap' },
  },
  layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
}

export function createMap(container: HTMLElement, opts: Partial<MapOptions> = {}) {
  const map = new maplibregl.Map({
    container, style: STYLE_URL, center: AHSA_CENTER, zoom: 10.3, pitch: 35, bearing: -10,
    attributionControl: { compact: true }, ...opts,
  })
  let fellBack = false
  map.on('error', (e: ErrorEvent) => {
    const msg = String(e.error?.message || '')
    if (typeof STYLE_URL === 'string' && !fellBack && !map.isStyleLoaded() && /style|fetch|Failed/i.test(msg)) {
      fellBack = true
      map.setStyle(RASTER_STYLE)
    }
  })
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-left')
  return map
}

/** Diamond icon drawn on a canvas, used by a symbol layer so story nodes can render above it. */
export function addDiamondImage(map: maplibregl.Map) {
  if (map.hasImage('unesco-diamond')) return
  const s = 22, c = document.createElement('canvas')
  c.width = c.height = s
  const g = c.getContext('2d')!
  g.translate(s / 2, s / 2); g.rotate(Math.PI / 4)
  g.fillStyle = '#f6e3bd'; g.fillRect(-7.5, -7.5, 15, 15)
  g.fillStyle = '#1f4d3a'; g.fillRect(-5.5, -5.5, 11, 11)
  map.addImage('unesco-diamond', g.getImageData(0, 0, s, s), { pixelRatio: 1.4 })
}

/** Escape user-supplied text before it goes into popup HTML. */
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

export { maplibregl }
