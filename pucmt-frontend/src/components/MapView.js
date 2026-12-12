import React, { useEffect, useRef, useCallback } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

export function scoreColor(score) {
  if (score >= 70) return '#22c55e';
  if (score >= 40) return '#eab308';
  return '#ef4444';
}

function scoreLabel(score) {
  if (score >= 70) return 'HIGH';
  if (score >= 40) return 'MED';
  return 'LOW';
}

function makeIcon(score) {
  const color = scoreColor(score);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 28 28">
    <circle cx="14" cy="14" r="10" fill="${color}" fill-opacity="0.25"/>
    <circle cx="14" cy="14" r="6"  fill="${color}" fill-opacity="0.85"/>
    <circle cx="14" cy="14" r="3"  fill="white"   fill-opacity="0.9"/>
  </svg>`;
  return L.divIcon({ html: svg, className: '', iconSize: [28,28], iconAnchor: [14,14], tooltipAnchor: [14,0] });
}

async function addHeatLayer(map, heatData) {
  try {
    await import('leaflet.heat');
    const points = heatData.map((p) => [p.lat, p.lng, p.intensity ?? 1]);
    const layer = L.heatLayer(points, {
      radius: 35, blur: 25, maxZoom: 10,
      gradient: { 0.3: '#1e3a5f', 0.6: '#f5a623', 1.0: '#ef4444' },
    });
    layer.addTo(map);
    return layer;
  } catch {
    console.warn('leaflet.heat not available');
    return null;
  }
}

export default function MapView({
  clusters,
  heatmapData,
  showHeatmap,
  selectedId,
  onSelectCluster,
  mapCenter,
  mapZoom,
  mapLevel,
}) {
  const containerRef = useRef(null);
  const mapRef       = useRef(null);
  const layerRef     = useRef(null);
  const heatRef      = useRef(null);
  const markerMapRef = useRef({});

  const defaultCenter = mapCenter || [0, 20];
  const defaultZoom   = mapZoom   || 4;

  /* ── Init map ──────────────────────────────────────────── */
  useEffect(() => {
    if (mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: defaultCenter,
      zoom:   defaultZoom,
      zoomControl: true,
    });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap contributors', maxZoom: 18,
    }).addTo(map);
    mapRef.current = map;
    return () => { map.remove(); mapRef.current = null; };
  }, []); // eslint-disable-line

  /* ── Fly to new country when mapCenter prop changes ─────── */
  /* Skip when viewing community clusters — fitBounds handles zoom there */
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapCenter) return;
    if (mapLevel === 'community') return;
    map.flyTo(mapCenter, mapZoom || 6, { duration: 1.2 });
  }, [mapCenter, mapZoom, mapLevel]);

  /* ── Return to country view when mapLevel switches to 'state' */
  useEffect(() => {
    if (mapLevel === 'state') {
      const map = mapRef.current;
      if (!map || !mapCenter) return;
      map.flyTo(mapCenter, mapZoom || 5, { duration: 1.0 });
    }
    // 'community' — fitBounds effect below handles zoom once clusters arrive
  }, [mapLevel]); // eslint-disable-line

  /* ── Fit bounds to community clusters once they load ──────── */
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !clusters?.features?.length) return;
    if (mapLevel !== 'community') return;

    const timer = setTimeout(() => {
      if (layerRef.current) {
        try {
          const bounds = layerRef.current.getBounds();
          if (bounds.isValid()) {
            map.fitBounds(bounds, {
              padding: [60, 60],
              maxZoom: 12,
              animate: true,
              duration: 1.0,
            });
          }
        } catch (e) {}
      }
    }, 300);

    return () => clearTimeout(timer);
  }, [clusters, mapLevel]);

  /* ── Render GeoJSON ────────────────────────────────────── */
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !clusters?.features) return;
    if (layerRef.current) layerRef.current.remove();
    markerMapRef.current = {};

    // Capture mapLevel in closure so style/hover handlers never go stale
    const currentMapLevel = mapLevel;

    const isLargeDataset = (clusters?.features?.length || 0) > 200;
    const renderer = isLargeDataset ? L.canvas({ padding: 0.5 }) : L.svg();

    const geoLayer = L.geoJSON(clusters, {
      renderer: renderer,
      pointToLayer(feature, latlng) {
        const score = feature.properties?.final_score
                   ?? feature.properties?.score
                   ?? 0;
        const marker = L.marker(latlng, { icon: makeIcon(score) });
        markerMapRef.current[feature.properties?.id] = marker;
        return marker;
      },
      style(feature) {
        const score = feature.properties?.final_score
                   ?? feature.properties?.score
                   ?? 0;
        const color = scoreColor(score);
        const isCommunity = currentMapLevel === 'community';
        return {
          fillColor:   color,
          fillOpacity: isCommunity ? 0.6  : 0.25,
          color:       color,
          weight:      isCommunity ? 2.5  : 1.5,
          opacity:     1.0,
        };
      },
      onEachFeature(feature, layer) {
        const p = feature.properties ?? {};
        const score = p.final_score ?? p.score ?? 0;
        const color = scoreColor(score);
        const label = scoreLabel(score);
        layer.bindTooltip(
          `<div class="custom-tooltip">
            <div class="tooltip-name">${p.name || 'Unnamed'}</div>
            <div class="tooltip-score">
              Score: <span style="color:${color}">${Number(score).toFixed(1)}</span>
              &nbsp;·&nbsp;
              <span style="color:${color}">${label}</span>
            </div>
            ${p.region  ? `<div class="tooltip-score" style="margin-top:2px">${p.region}</div>`  : ''}
            ${p.country ? `<div class="tooltip-score" style="margin-top:2px">${p.country}</div>` : ''}
          </div>`,
          { sticky: true, opacity: 1, className: 'no-shadow' }
        );
        layer.on('click', () => onSelectCluster?.(p.id));
        layer.on('mouseover', () => {
          if (layer.setStyle) {
            const isCommunity = currentMapLevel === 'community';
            layer.setStyle({
              fillOpacity: isCommunity ? 0.75 : 0.45,
              weight:      isCommunity ? 2.5  : 2.5,
            });
          }
        });
        layer.on('mouseout', () => {
          if (layer.setStyle) {
            const isCommunity = currentMapLevel === 'community';
            layer.setStyle({
              fillOpacity: isCommunity ? 0.6  : 0.25,
              weight:      isCommunity ? 2.5  : 1.5,
            });
          }
        });
      },
    });

    geoLayer.addTo(map);
    layerRef.current = geoLayer;

    // Deferred fitBounds so Leaflet finishes rendering geometries first
    try {
      const bounds = geoLayer.getBounds();
      if (bounds.isValid()) {
        setTimeout(() => {
          map.fitBounds(bounds, {
            padding: [40, 40],
            maxZoom:  currentMapLevel === 'community' ? 12 : 8,
            animate:  true,
            duration: 0.8,
          });
        }, 100);
      }
    } catch (e) {}
  }, [clusters, onSelectCluster, mapLevel]);

  /* ── Highlight selected ────────────────────────────────── */
  useEffect(() => {
    Object.entries(markerMapRef.current).forEach(([id, marker]) => {
      const score = marker?.feature?.properties?.final_score
                 ?? marker?.feature?.properties?.score
                 ?? 0;
      const isSelected = String(id) === String(selectedId);
      if (isSelected) {
        const color = scoreColor(score);
        const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="38" height="38" viewBox="0 0 38 38">
          <circle cx="19" cy="19" r="17" fill="${color}" fill-opacity="0.15"/>
          <circle cx="19" cy="19" r="10" fill="${color}" fill-opacity="0.3"/>
          <circle cx="19" cy="19" r="6"  fill="${color}" fill-opacity="0.9"/>
          <circle cx="19" cy="19" r="3"  fill="white"   fill-opacity="0.95"/>
        </svg>`;
        marker.setIcon(L.divIcon({ html: svg, className: '', iconSize: [38,38], iconAnchor: [19,19] }));
      } else {
        marker.setIcon(makeIcon(score));
      }
    });
  }, [selectedId]);

  /* ── Heatmap toggle ────────────────────────────────────── */
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (showHeatmap && heatmapData?.length) {
      if (!heatRef.current) {
        addHeatLayer(map, heatmapData).then((l) => { heatRef.current = l; });
      }
    } else {
      if (heatRef.current) { heatRef.current.remove(); heatRef.current = null; }
    }
  }, [showHeatmap, heatmapData]);

  /* ── Fly to selected cluster ───────────────────────────── */
  const flyToCluster = useCallback((id) => {
    const map = mapRef.current;
    const marker = markerMapRef.current[id];
    if (map && marker) map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 10), { duration: 0.8 });
  }, []);

  useEffect(() => {
    if (selectedId) flyToCluster(selectedId);
  }, [selectedId, flyToCluster]);

  return <div ref={containerRef} style={{ width: '100%', height: '100%' }} aria-label="Cluster map" />;
}
