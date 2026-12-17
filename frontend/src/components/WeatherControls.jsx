import { CloudRain, Layers, MapPin, Maximize2, Snowflake, Thermometer, Wind } from 'lucide-react';

const LAYER_OPTIONS = [
  { id: 'combined', label: 'All risk', Icon: Layers },
  { id: 'wind', label: 'Wind', Icon: Wind },
  { id: 'rain', label: 'Rain', Icon: CloudRain },
  { id: 'snow', label: 'Snow', Icon: Snowflake },
];

const toggleClass = (active) =>
  `inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
    active ? 'bg-interstate text-white' : 'text-ink-soft hover:bg-paper hover:text-ink'
  }`;

// Overlay toggles: on = tinted chip, off = faded.
const overlayClass = (on) =>
  `inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
    on ? 'bg-interstate/10 text-interstate' : 'text-ink-faint hover:bg-paper hover:text-ink'
  }`;

/**
 * Map toolbar: which weather the heatmap shows, overlay toggles, units and fit.
 */
export function WeatherControls({
  layerMode,
  setLayerMode,
  showHeatmap,
  setShowHeatmap,
  showCheckpoints,
  setShowCheckpoints,
  onFitRoutes,
  unitSystem = 'imperial',
  onToggleUnitSystem,
}) {
  return (
    <div
      role="toolbar"
      aria-label="Map layers"
      className="flex flex-wrap items-center gap-1 rounded-lg border border-rule bg-white/95 p-1 shadow-md backdrop-blur"
    >
      <div role="group" aria-label="Heatmap weather" className="flex items-center gap-0.5">
        {LAYER_OPTIONS.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setLayerMode?.(id)}
            aria-pressed={layerMode === id}
            title={`Heatmap: ${label}`}
            className={toggleClass(layerMode === id)}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="hidden sm:inline">{label}</span>
          </button>
        ))}
      </div>

      <span className="mx-0.5 hidden h-5 w-px bg-rule sm:block" aria-hidden="true" />

      <button
        type="button"
        onClick={() => setShowHeatmap?.((prev) => !prev)}
        aria-pressed={Boolean(showHeatmap)}
        aria-label="Heatmap"
        className={overlayClass(showHeatmap)}
      >
        <Thermometer className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span className="hidden sm:inline">Heatmap</span>
      </button>
      <button
        type="button"
        onClick={() => setShowCheckpoints?.((prev) => !prev)}
        aria-pressed={Boolean(showCheckpoints)}
        aria-label="Checkpoints"
        className={overlayClass(showCheckpoints)}
      >
        <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span className="hidden sm:inline">Checkpoints</span>
      </button>
      <button
        type="button"
        onClick={() => onToggleUnitSystem?.()}
        aria-label={`Switch to ${unitSystem === 'metric' ? 'miles and pounds' : 'kilometres and kilograms'}`}
        className={toggleClass(false)}
      >
        {unitSystem === 'metric' ? 'km' : 'mi'}
      </button>
      <button type="button" onClick={() => onFitRoutes?.()} aria-label="Zoom to routes" title="Zoom to routes" className={toggleClass(false)}>
        <Maximize2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      </button>
    </div>
  );
}

export default WeatherControls;
