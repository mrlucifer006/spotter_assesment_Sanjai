import { useEffect, useRef } from 'react';
import L from 'leaflet';
import { HeatLayer } from 'leaflet.heat';
import { RISK_COLORS } from '../utils/riskColors';
import { renderCheckpointPopupHtml } from '../components/CheckpointPopup';

const DEFAULT_CENTER = [39.8283, -98.5795];
const DEFAULT_ZOOM = 4;

const HEAT_GRADIENTS = {
  combined: {
    0.2: '#22C55E',
    0.45: '#EAB308',
    0.7: '#F97316',
    0.88: '#EF4444',
    1.0: '#7E22CE',
  },
  wind: {
    0.2: '#38BDF8',
    0.45: '#0EA5E9',
    0.7: '#F59E0B',
    0.9: '#EF4444',
    1.0: '#7E22CE',
  },
  rain: {
    0.2: '#93C5FD',
    0.45: '#3B82F6',
    0.7: '#1D4ED8',
    0.9: '#6366F1',
    1.0: '#7E22CE',
  },
  snow: {
    0.2: '#E0F2FE',
    0.45: '#7DD3FC',
    0.7: '#38BDF8',
    0.9: '#818CF8',
    1.0: '#A855F7',
  },
};

function toLatLng(point) {
  if (!point) return null;
  if (Array.isArray(point)) {
    const lat = Number(point[0]);
    const lon = Number(point[1]);
    return Number.isFinite(lat) && Number.isFinite(lon) ? [lat, lon] : null;
  }
  const lat = Number(point.lat ?? point.latitude);
  const lon = Number(point.lon ?? point.lng ?? point.longitude);
  return Number.isFinite(lat) && Number.isFinite(lon) ? [lat, lon] : null;
}

function normalizeLatLngList(points) {
  if (!points) return [];
  // Handle GeoJSON LineString: coordinates are [lon, lat]
  if (!Array.isArray(points) && points.type === 'LineString' && Array.isArray(points.coordinates)) {
    const list = [];
    for (let i = 0; i < points.coordinates.length; i += 1) {
      const coord = points.coordinates[i];
      if (Array.isArray(coord) && coord.length >= 2) {
        const lon = Number(coord[0]);
        const lat = Number(coord[1]);
        if (Number.isFinite(lat) && Number.isFinite(lon)) {
          list.push([lat, lon]);
        }
      }
    }
    return list;
  }
  if (!Array.isArray(points)) return [];
  const list = [];
  for (let i = 0; i < points.length; i += 1) {
    const ll = toLatLng(points[i]);
    if (ll) list.push(ll);
  }
  return list;
}

function getRouteId(route, index) {
  return route?.route_id ?? route?.id ?? `route-${index}`;
}

function getRouteName(route, index) {
  if (typeof route?.name === 'string' && route.name) return route.name;
  if (typeof route?.summary?.name === 'string' && route.summary.name) return route.summary.name;
  if (typeof route?.summary === 'string' && route.summary) return route.summary;
  if (typeof route?.label === 'string' && route.label) return route.label;
  return `Route ${index + 1}`;
}

function getRoutePolylinePoints(route) {
  const raw = route?.geometry ?? route?.coordinates ?? route?.polyline ?? route?.points;
  const direct = normalizeLatLngList(raw);
  if (direct.length > 0) return direct;

  if (!Array.isArray(route?.segments)) return [];
  const merged = [];
  for (let i = 0; i < route.segments.length; i += 1) {
    const seg = route.segments[i];
    const segPts = getSegmentPoints(seg);
    for (let j = 0; j < segPts.length; j += 1) {
      merged.push(segPts[j]);
    }
  }
  return merged;
}

function getSegmentPoints(segment) {
  if (!segment) return [];
  const raw = segment.coordinates ?? segment.points ?? segment.geometry;
  const parsed = normalizeLatLngList(raw);
  if (parsed.length >= 2) return parsed;

  const start = toLatLng(
    segment.start ??
      (segment.start_lat !== undefined
        ? { lat: segment.start_lat, lon: segment.start_lon }
        : null),
  );
  const end = toLatLng(
    segment.end ??
      (segment.end_lat !== undefined
        ? { lat: segment.end_lat, lon: segment.end_lon }
        : null),
  );
  if (start && end) return [start, end];
  return parsed;
}

function createPinIcon(letter, accentHex) {
  return L.divIcon({
    className: 'spotter-pin-icon',
    iconSize: [32, 38],
    iconAnchor: [16, 36],
    popupAnchor: [0, -34],
    html: `
      <div style="display:flex;flex-direction:column;align-items:center;pointer-events:auto;">
        <div style="width:28px;height:28px;border-radius:9999px;background:${accentHex};border:2.5px solid #fff;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;font-family:var(--font-display);box-shadow:0 3px 10px rgba(27,37,48,0.4);">
          ${letter}
        </div>
        <div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:8px solid ${accentHex};margin-top:-1px;"></div>
      </div>
    `,
  });
}

function collectBounds({ routes, origin, destination }) {
  const bounds = L.latLngBounds([]);

  if (Array.isArray(routes)) {
    for (let i = 0; i < routes.length; i += 1) {
      const pts = getRoutePolylinePoints(routes[i]);
      for (let j = 0; j < pts.length; j += 1) {
        bounds.extend(pts[j]);
      }
      const cps = routes[i]?.checkpoints;
      if (Array.isArray(cps)) {
        for (let k = 0; k < cps.length; k += 1) {
          const ll = toLatLng(cps[k]);
          if (ll) bounds.extend(ll);
        }
      }
    }
  }

  const originLL = toLatLng(origin);
  if (originLL) bounds.extend(originLL);

  const destLL = toLatLng(destination);
  if (destLL) bounds.extend(destLL);

  return bounds;
}

/**
 * Manages Leaflet map instance, routes, checkpoints, markers, and incremental heatmap updates.
 */
export function useMapLayers({
  containerRef,
  routes,
  selectedRouteId,
  onSelectRoute,
  origin,
  destination,
  interpolatedPoints,
  showHeatmap,
  layerMode,
  showCheckpoints,
  fitSignal,
  unitSystem = 'imperial',
}) {
  const mapRef = useRef(null);
  const altRoutesLayerRef = useRef(null);
  const selectedRouteLayerRef = useRef(null);
  const checkpointsLayerRef = useRef(null);
  const markersLayerRef = useRef(null);
  const heatLayerRef = useRef(null);

  const onSelectRouteRef = useRef(onSelectRoute);

  useEffect(() => {
    onSelectRouteRef.current = onSelectRoute;
  }, [onSelectRoute]);

  // Initialize Leaflet map once inside effect (React 19 Strict Mode safe)
  useEffect(() => {
    const container = containerRef.current;
    if (!container || mapRef.current) return undefined;

    const map = L.map(container, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      zoomControl: false,
      preferCanvas: true,
    });

    L.control.zoom({ position: 'bottomright' }).addTo(map);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    const altRoutesLayer = L.layerGroup().addTo(map);
    const selectedRouteLayer = L.layerGroup().addTo(map);
    const checkpointsLayer = L.layerGroup().addTo(map);
    const markersLayer = L.layerGroup().addTo(map);
    const heatLayer = new HeatLayer([], {
      radius: 32,
      blur: 22,
      maxZoom: 10,
      max: 1.0,
      minOpacity: 0.25,
      gradient: HEAT_GRADIENTS.combined,
    });

    mapRef.current = map;
    altRoutesLayerRef.current = altRoutesLayer;
    selectedRouteLayerRef.current = selectedRouteLayer;
    checkpointsLayerRef.current = checkpointsLayer;
    markersLayerRef.current = markersLayer;
    heatLayerRef.current = heatLayer;

    let resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => {
        if (mapRef.current) {
          mapRef.current.invalidateSize({ animate: false });
        }
      });
      resizeObserver.observe(container);
    }

    return () => {
      if (resizeObserver) {
        resizeObserver.disconnect();
      }
      map.remove();
      mapRef.current = null;
      altRoutesLayerRef.current = null;
      selectedRouteLayerRef.current = null;
      checkpointsLayerRef.current = null;
      markersLayerRef.current = null;
      heatLayerRef.current = null;
    };
  }, [containerRef]);

  // Render routes and checkpoints
  useEffect(() => {
    const map = mapRef.current;
    const altGroup = altRoutesLayerRef.current;
    const selectedGroup = selectedRouteLayerRef.current;
    const cpGroup = checkpointsLayerRef.current;
    if (!map || !altGroup || !selectedGroup || !cpGroup) return;

    altGroup.clearLayers();
    selectedGroup.clearLayers();
    cpGroup.clearLayers();

    if (!Array.isArray(routes) || routes.length === 0) return;

    const resolvedSelectedId =
      selectedRouteId ?? getRouteId(routes[0], 0);
    const originTimezone = origin?.timezone || 'UTC';

    const unselectedRoutes = [];
    let selectedEntry = null;

    for (let i = 0; i < routes.length; i += 1) {
      const route = routes[i];
      const id = getRouteId(route, i);
      const name = getRouteName(route, i);
      if (id === resolvedSelectedId && !selectedEntry) {
        selectedEntry = { route, id, name };
      } else {
        unselectedRoutes.push({ route, id, name });
      }
    }

    // 1. Render unselected alternative routes underneath
    for (let i = 0; i < unselectedRoutes.length; i += 1) {
      const { route, id, name } = unselectedRoutes[i];
      const polyPts = getRoutePolylinePoints(route);
      if (polyPts.length < 2) continue;

      const altLine = L.polyline(polyPts, {
        color: '#64748B',
        weight: 5,
        opacity: 0.45,
        lineJoin: 'round',
        lineCap: 'round',
      });

      altLine.on('click', () => {
        onSelectRouteRef.current?.(id);
      });
      altLine.on('mouseover', () => {
        altLine.setStyle({ opacity: 0.78, weight: 6.5 });
      });
      altLine.on('mouseout', () => {
        altLine.setStyle({ opacity: 0.45, weight: 5 });
      });
      altLine.bindTooltip(name, { sticky: true });
      altLine.addTo(altGroup);

      if (showCheckpoints && Array.isArray(route.checkpoints)) {
        const routeTz = route.departure_timezone || originTimezone;
        for (let j = 0; j < route.checkpoints.length; j += 1) {
          const cp = route.checkpoints[j];
          const ll = toLatLng(cp);
          if (!ll) continue;

          const riskLevel = cp?.risk?.risk_level || cp?.risk_level || 'UNKNOWN';
          const fillColor = RISK_COLORS[riskLevel] || RISK_COLORS.UNKNOWN || '#64748B';

          const marker = L.circleMarker(ll, {
            radius: 4,
            color: '#0F172A',
            weight: 1,
            opacity: 0.45,
            fillColor,
            fillOpacity: 0.45,
          });
          marker.bindPopup(
            () => renderCheckpointPopupHtml(cp, name, routeTz, j + 1, unitSystem),
            { maxWidth: 340, minWidth: 260, className: 'spotter-checkpoint-popup' },
          );
          marker.addTo(cpGroup);
        }
      }
    }

    // 2. Render selected route on top with crisp casing and risk-colored segments
    if (selectedEntry) {
      const { route, name } = selectedEntry;
      const fullPts = getRoutePolylinePoints(route);

      if (fullPts.length >= 2) {
        L.polyline(fullPts, {
          color: '#0F172A',
          weight: 9.5,
          opacity: 0.9,
          lineJoin: 'round',
          lineCap: 'round',
          interactive: false,
        }).addTo(selectedGroup);

        L.polyline(fullPts, {
          color: '#F8FAFC',
          weight: 7,
          opacity: 0.3,
          lineJoin: 'round',
          lineCap: 'round',
          interactive: false,
        }).addTo(selectedGroup);
      }

      if (Array.isArray(route.segments) && route.segments.length > 0) {
        for (let i = 0; i < route.segments.length; i += 1) {
          const seg = route.segments[i];
          const segPts = getSegmentPoints(seg);
          if (segPts.length < 2) continue;

          const segRisk = seg?.risk_level || 'UNKNOWN';
          const segColor = RISK_COLORS[segRisk] || RISK_COLORS.UNKNOWN || '#64748B';

          L.polyline(segPts, {
            color: segColor,
            weight: 5.5,
            opacity: 0.98,
            lineJoin: 'round',
            lineCap: 'round',
          }).addTo(selectedGroup);
        }
      } else if (fullPts.length >= 2) {
        const fallbackRisk = route.overall_risk || route.worst_risk || 'UNKNOWN';
        const fallbackColor = RISK_COLORS[fallbackRisk] || RISK_COLORS.UNKNOWN || '#64748B';

        L.polyline(fullPts, {
          color: fallbackColor,
          weight: 5.5,
          opacity: 0.98,
          lineJoin: 'round',
          lineCap: 'round',
        }).addTo(selectedGroup);
      }

      if (showCheckpoints && Array.isArray(route.checkpoints)) {
        const routeTz = route.departure_timezone || originTimezone;
        for (let j = 0; j < route.checkpoints.length; j += 1) {
          const cp = route.checkpoints[j];
          const ll = toLatLng(cp);
          if (!ll) continue;

          const riskLevel = cp?.risk?.risk_level || cp?.risk_level || 'UNKNOWN';
          const fillColor = RISK_COLORS[riskLevel] || RISK_COLORS.UNKNOWN || '#64748B';

          const marker = L.circleMarker(ll, {
            radius: 6.5,
            color: '#0F172A',
            weight: 2,
            opacity: 1,
            fillColor,
            fillOpacity: 0.96,
          });
          marker.bindPopup(
            () => renderCheckpointPopupHtml(cp, name, routeTz, j + 1, unitSystem),
            { maxWidth: 340, minWidth: 260, className: 'spotter-checkpoint-popup' },
          );
          marker.addTo(cpGroup);
          marker.bringToFront();
        }
      }
    }
  }, [routes, selectedRouteId, showCheckpoints, origin?.timezone, unitSystem]);

  // Render Origin ("A") and Destination ("B") markers
  useEffect(() => {
    const markersGroup = markersLayerRef.current;
    if (!markersGroup) return;

    markersGroup.clearLayers();

    const originLL = toLatLng(origin);
    if (originLL) {
      const originLabel =
        origin?.formatted_address ||
        origin?.display_name ||
        origin?.label ||
        origin?.name ||
        origin?.query ||
        'Origin';
      const markerA = L.marker(originLL, {
        icon: createPinIcon('A', '#1E4F8C'),
        zIndexOffset: 500,
      });
      markerA.bindTooltip(`Origin: ${originLabel}`, { direction: 'top', offset: [0, -34] });
      markerA.addTo(markersGroup);
    }

    const destLL = toLatLng(destination);
    if (destLL) {
      const destLabel =
        destination?.formatted_address ||
        destination?.display_name ||
        destination?.label ||
        destination?.name ||
        destination?.query ||
        'Destination';
      const markerB = L.marker(destLL, {
        icon: createPinIcon('B', '#1B2530'),
        zIndexOffset: 500,
      });
      markerB.bindTooltip(`Destination: ${destLabel}`, { direction: 'top', offset: [0, -34] });
      markerB.addTo(markersGroup);
    }
  }, [origin, destination]);

  // Toggle heatmap visibility and gradient options without recreating the layer
  useEffect(() => {
    const map = mapRef.current;
    const heatLayer = heatLayerRef.current;
    if (!map || !heatLayer) return;

    heatLayer.setOptions({
      gradient: HEAT_GRADIENTS[layerMode] || HEAT_GRADIENTS.combined,
    });

    const isAttached = map.hasLayer(heatLayer);
    if (showHeatmap && !isAttached) {
      heatLayer.addTo(map);
    } else if (!showHeatmap && isAttached) {
      map.removeLayer(heatLayer);
    }
  }, [showHeatmap, layerMode]);

  // Incrementally update heatmap points on slider/playback frame updates
  useEffect(() => {
    const heatLayer = heatLayerRef.current;
    if (!heatLayer) return;

    heatLayer.setLatLngs(Array.isArray(interpolatedPoints) ? interpolatedPoints : []);
  }, [interpolatedPoints]);

  const originLLForFit = toLatLng(origin);
  const destLLForFit = toLatLng(destination);
  const originCoordKey = originLLForFit ? `${originLLForFit[0]},${originLLForFit[1]}` : '';
  const destCoordKey = destLLForFit ? `${destLLForFit[0]},${destLLForFit[1]}` : '';

  const latestFitInputsRef = useRef({ routes, origin, destination });

  useEffect(() => {
    latestFitInputsRef.current = { routes, origin, destination };
  }, [routes, origin, destination]);

  // Auto-fit map bounds when routes/coordinates change or fitSignal increments
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const bounds = collectBounds(latestFitInputsRef.current);
    if (bounds.isValid()) {
      map.invalidateSize({ animate: false });
      map.fitBounds(bounds, { padding: [56, 56], maxZoom: 12, animate: true });
    }
  }, [routes, fitSignal, originCoordKey, destCoordKey]);
}
