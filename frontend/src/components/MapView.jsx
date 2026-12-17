import { useRef } from 'react';
import 'leaflet/dist/leaflet.css';
import { useMapLayers } from '../hooks/useMapLayers';

/**
 * Interactive Leaflet map container rendering routes, checkpoints, markers, and weather heatmap.
 */
export function MapView({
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
  const containerRef = useRef(null);

  useMapLayers({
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
    unitSystem,
  });

  const isEmpty = (!routes || routes.length === 0) && !origin && !destination;

  return (
    <div className="relative w-full h-full min-h-[360px] bg-paper overflow-hidden">
      <div
        ref={containerRef}
        className="w-full h-full z-0"
        aria-label="Interactive route weather risk map"
      />
      {isEmpty && (
        <div className="pointer-events-none absolute inset-0 z-[400] flex items-center justify-center p-4">
          <div className="max-w-xs rounded-lg border border-rule bg-white/95 px-5 py-4 text-center shadow-md">
            <p className="font-display text-lg font-semibold text-ink">No trip yet</p>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              Enter where you&apos;re leaving from, where you&apos;re headed and your load. Routes and
              forecast risk will appear here.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

export default MapView;
