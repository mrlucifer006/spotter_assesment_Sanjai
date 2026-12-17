import {
  computeEtaIso,
  formatDeltaDuration,
  formatDistance,
  formatDuration,
  formatEta,
} from '../utils/formatting';
import { RISK_COLORS, RISK_LABELS, RISK_ORDER, getRiskStyle } from '../utils/riskColors';

const MILE_FIELD_BY_RISK = {
  LOW: 'low_miles',
  MODERATE: 'moderate_miles',
  HIGH: 'high_miles',
  SEVERE: 'severe_miles',
  NO_TRAVEL: 'no_travel_miles',
  UNKNOWN: 'unknown_miles',
};

function Figure({ label, value, tone = 'text-ink' }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] text-ink-faint">{label}</div>
      <div className={`font-display text-base font-semibold leading-tight tabular-nums ${tone}`}>
        {value}
      </div>
    </div>
  );
}

/**
 * One candidate route: drive time, risk mileage by level, and arrival time.
 * Selecting it highlights the route and its checkpoints on the map.
 */
export default function RouteCard({
  route,
  isSelected,
  onSelect,
  departure,
  origin,
  destination,
  unitSystem = 'imperial',
}) {
  const summary = route.summary || route;
  const totalMiles = Number(summary.total_distance_miles) || 0;
  const maxRisk = getRiskStyle(summary.max_risk_level);

  const lastCheckpoint = route.checkpoints?.length ? route.checkpoints.at(-1) : null;
  const etaIso = lastCheckpoint?.eta_utc || computeEtaIso(departure?.utc, summary.total_duration_seconds);
  const eta = formatEta(etaIso, destination?.timezone || origin?.timezone || departure?.timezone);

  const delta = formatDeltaDuration(summary.delta_fastest_seconds);
  const severeMiles = Number(summary.severe_miles) || 0;
  const highMiles = Number(summary.high_miles) || 0;
  const noTravelMiles = Number(summary.no_travel_miles) || 0;
  const coveragePct = Number(summary.weather_coverage_pct);

  return (
    <button
      type="button"
      onClick={() => onSelect(route.route_id)}
      aria-pressed={isSelected}
      className={`w-full rounded-lg border bg-white p-3.5 text-left transition-[border-color,box-shadow] ${
        isSelected
          ? 'border-interstate shadow-[0_0_0_1px_var(--color-interstate)]'
          : 'border-rule hover:border-ink-faint/60'
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate font-display text-lg font-semibold leading-tight text-ink">
            {summary.name || route.name}
          </h3>
          <p className="mt-0.5 text-xs text-ink-soft">
            {summary.recommended ? (
              <span className="font-semibold text-sign">Recommended. </span>
            ) : null}
            Worst conditions:{' '}
            <span className={`font-semibold ${maxRisk.textClass}`}>{maxRisk.label}</span>
          </p>
        </div>
        <span
          className={`shrink-0 rounded px-1.5 py-0.5 text-[11px] font-semibold tabular-nums ${
            delta === 'Fastest' ? 'bg-interstate/10 text-interstate' : 'bg-paper text-ink-soft'
          }`}
        >
          {delta}
        </span>
      </div>

      <div
        className="mt-3 flex h-2 w-full overflow-hidden rounded-sm bg-paper"
        role="img"
        aria-label={`Risk by distance: ${RISK_ORDER.map((level) => {
          const miles = Number(summary[MILE_FIELD_BY_RISK[level]]) || 0;
          return miles > 0 ? `${RISK_LABELS[level]} ${formatDistance(miles, unitSystem)}` : null;
        })
          .filter(Boolean)
          .join(', ')}`}
      >
        {totalMiles > 0
          ? RISK_ORDER.map((level) => {
              const miles = Number(summary[MILE_FIELD_BY_RISK[level]]) || 0;
              if (miles <= 0) return null;
              const pct = (miles / totalMiles) * 100;
              return (
                <div
                  key={level}
                  style={{ width: `${pct}%`, backgroundColor: RISK_COLORS[level] }}
                  title={`${RISK_LABELS[level]}: ${formatDistance(miles, unitSystem)} (${pct.toFixed(0)}%)`}
                />
              );
            })
          : null}
      </div>

      <div className="mt-3 grid grid-cols-4 gap-2">
        <Figure label="Drive time" value={formatDuration(summary.total_duration_seconds)} />
        <Figure label="Distance" value={formatDistance(summary.total_distance_miles, unitSystem)} />
        <Figure
          label="Severe"
          value={formatDistance(severeMiles, unitSystem)}
          tone={severeMiles > 0 ? 'text-red-700' : 'text-ink'}
        />
        <Figure
          label="High"
          value={formatDistance(highMiles, unitSystem)}
          tone={highMiles > 0 ? 'text-orange-700' : 'text-ink'}
        />
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-rule pt-2.5 text-xs text-ink-soft">
        <span>
          Arrives <span className="font-semibold text-ink">{eta}</span>
        </span>
        <span className="tabular-nums">
          Avg risk{' '}
          <span className="font-semibold text-ink">
            {summary.average_risk != null ? Number(summary.average_risk).toFixed(2) : 'n/a'}
          </span>
          {Number.isFinite(coveragePct) && coveragePct < 100 ? `, ${coveragePct.toFixed(0)}% forecast` : ''}
        </span>
      </div>

      {noTravelMiles > 0 ? (
        <p className="mt-2 rounded bg-purple-50 px-2 py-1 text-xs font-semibold text-purple-800">
          {formatDistance(noTravelMiles, unitSystem)} in No Travel conditions
        </p>
      ) : null}
    </button>
  );
}
