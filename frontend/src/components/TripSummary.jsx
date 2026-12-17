import { Pencil } from 'lucide-react';
import { formatEta, lbsToKg, milesToKm } from '../utils/formatting';

function shortPlace(location, fallback) {
  const name = location?.display_name || fallback || '';
  return name.split(',')[0].trim() || '—';
}

/**
 * One-line recap of the analyzed trip, shown in place of the form once
 * results exist so the recommendation stays above the fold.
 */
export default function TripSummary({ trip, origin, destination, departure, unitSystem, onEdit }) {
  if (!trip) {
    return null;
  }

  const isMetric = unitSystem === 'metric';
  const load = isMetric
    ? `${Math.round(lbsToKg(trip.load_weight)).toLocaleString()} kg`
    : `${Math.round(trip.load_weight).toLocaleString()} lb`;
  const interval = isMetric
    ? `${Math.round(milesToKm(trip.interval_miles))} km`
    : `${trip.interval_miles} mi`;
  const departs = formatEta(departure?.utc, departure?.timezone || origin?.timezone);

  return (
    <div className="flex items-start justify-between gap-3 border-b border-rule bg-white px-4 py-3">
      <div className="min-w-0">
        <p className="truncate font-display text-xl font-semibold leading-tight text-ink">
          {shortPlace(origin, trip.origin)}
          <span className="mx-1.5 text-ink-faint" aria-label="to">
            –
          </span>
          {shortPlace(destination, trip.destination)}
        </p>
        <p className="mt-0.5 text-xs text-ink-soft">
          Leaves {departs}, {load}, weather every {interval}
        </p>
      </div>
      <button
        type="button"
        onClick={onEdit}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-rule px-2.5 py-1.5 text-xs font-semibold text-interstate hover:border-interstate/40 hover:bg-interstate/5"
      >
        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
        Edit trip
      </button>
    </div>
  );
}
