import { AlertTriangle, ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react';
import { formatEta } from '../utils/formatting';
import RiskLegend from './RiskLegend';

const SPEED_OPTIONS = [1, 2, 4];
const TICKS = [0, 12, 24, 36, 48];

const stepButton =
  'inline-flex h-8 w-8 items-center justify-center rounded-md border border-rule bg-white text-ink hover:bg-paper disabled:cursor-not-allowed disabled:opacity-40';

/**
 * 0–48 hour forecast scrubber for the corridor heatmap, with playback and
 * the risk legend underneath so both read as one map key.
 */
export function ForecastSlider({ forecast, departureTimezone = 'UTC', heatmap = null }) {
  const {
    currentHour = 0,
    setCurrentHour,
    isPlaying = false,
    togglePlay,
    stepHour,
    speed = 1,
    setSpeed,
    currentFrame = null,
  } = forecast || {};

  const hour = Math.round(currentHour);
  const tz = departureTimezone || 'UTC';
  const frameTimestamp =
    currentFrame?.timestamp_utc || currentFrame?.timestamp || currentFrame?.forecast_time_utc;
  const when = frameTimestamp ? formatEta(frameTimestamp, tz) : null;
  const isUnavailable = Boolean(currentFrame && currentFrame.available === false);

  return (
    <section
      aria-label="Forecast timeline, 0 to 48 hours"
      className="w-full rounded-lg border border-rule bg-white/95 px-3.5 py-3 text-ink shadow-[0_10px_30px_-12px_rgb(27_37_48/0.45)] backdrop-blur"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <p className="flex items-baseline gap-2">
          <span className="font-display text-2xl font-bold leading-none tabular-nums text-interstate">
            +{hour}h
          </span>
          <span className="text-sm font-semibold">{when || 'Forecast'}</span>
        </p>
        <p className="text-[11px] text-ink-soft">
          {heatmap?.label || 'Forecast risk at sampled points along the routes'}
        </p>
      </div>

      {isUnavailable ? (
        <p role="status" className="mt-1.5 flex items-center gap-1 text-xs font-semibold text-amber-800">
          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
          No forecast for +{hour}h yet
        </p>
      ) : null}

      <div className="mt-2.5 flex items-center gap-2.5">
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => stepHour?.(-1)}
            disabled={hour <= 0}
            aria-label="Back one hour"
            className={stepButton}
          >
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => togglePlay?.()}
            aria-label={isPlaying ? 'Pause forecast' : 'Play forecast'}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md bg-interstate text-white hover:bg-interstate-dark"
          >
            {isPlaying ? (
              <Pause className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Play className="ml-0.5 h-4 w-4" aria-hidden="true" />
            )}
          </button>
          <button
            type="button"
            onClick={() => stepHour?.(1)}
            disabled={hour >= 48}
            aria-label="Forward one hour"
            className={stepButton}
          >
            <ChevronRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="min-w-0 flex-1">
          <input
            type="range"
            min="0"
            max="48"
            step="0.1"
            value={currentHour}
            onChange={(e) => setCurrentHour?.(Number(e.target.value))}
            aria-label="Forecast hour"
            aria-valuetext={`+${hour} hours${isUnavailable ? ', no forecast' : ''}`}
            className="forecast-range w-full"
          />
          <div className="mt-1 flex select-none justify-between px-0.5 text-[10px] tabular-nums text-ink-faint">
            {TICKS.map((t) => (
              <span key={t}>{t}h</span>
            ))}
          </div>
        </div>

        <div role="group" aria-label="Playback speed" className="flex shrink-0 rounded-md border border-rule bg-paper p-0.5">
          {SPEED_OPTIONS.map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => setSpeed?.(opt)}
              aria-pressed={speed === opt}
              className={`rounded px-1.5 py-1 text-xs font-semibold tabular-nums ${
                speed === opt ? 'bg-white text-ink shadow-[0_1px_2px_rgb(27_37_48/0.15)]' : 'text-ink-soft hover:text-ink'
              }`}
            >
              {opt}×
            </button>
          ))}
        </div>
      </div>

      <div className="mt-2.5 border-t border-rule pt-2">
        <RiskLegend />
      </div>
    </section>
  );
}

export default ForecastSlider;
