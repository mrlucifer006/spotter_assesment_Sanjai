import { useState } from 'react';
import {
  ArrowLeftRight,
  ArrowUpDown,
  Clock,
  Loader2,
  Navigation,
  Scale,
  SlidersHorizontal,
} from 'lucide-react';
import { kgToLbs, lbsToKg, milesToKm } from '../utils/formatting';
import LocationInput from './LocationInput';

const SAMPLE_INTERVALS = [10, 25, 50];

function getLoadThresholdHint(weightValueLbs, unitSystem) {
  const weightLbs = Number(weightValueLbs);
  if (!Number.isFinite(weightLbs) || weightLbs <= 0) {
    return unitSystem === 'metric'
      ? 'Enter cargo load weight in kilograms'
      : 'Enter cargo load weight in pounds';
  }
  if (unitSystem === 'metric') {
    if (weightLbs > 40000) {
      return 'Over 18,144 kg: 56–71 km/h wind is Severe, 72 km/h or more is No Travel';
    }
    if (weightLbs > 30000) {
      return 'Over 13,608 kg: 72 km/h wind or more is No Travel';
    }
    return '13,608 kg or less: standard wind limits';
  }
  if (weightLbs > 40000) {
    return 'Over 40,000 lb: 35–44 mph wind is Severe, 45 mph or more is No Travel';
  }
  if (weightLbs > 30000) {
    return 'Over 30,000 lb: 45 mph wind or more is No Travel';
  }
  return '30,000 lb or less: standard wind limits';
}

/**
 * Freight corridor input form for origin/destination city-state selection,
 * departure time, load weight, sampling interval, and Imperial/Metric unit toggle.
 */
export default function RouteForm({
  values,
  onChange,
  onSubmit,
  isLoading = false,
  resolvedOrigin = null,
  resolvedDestination = null,
  unitSystem = 'imperial',
  onToggleUnitSystem,
  onCancel = null,
}) {
  const [validationErrors, setValidationErrors] = useState({});
  const isMetric = unitSystem === 'metric';

  const displayedLoadWeight =
    values.load_weight === '' || values.load_weight == null
      ? ''
      : isMetric
        ? lbsToKg(values.load_weight)
        : values.load_weight;

  const updateField = (field, nextValue) => {
    setValidationErrors((prev) => {
      if (!prev[field] && !prev.form) {
        return prev;
      }
      const copy = { ...prev };
      delete copy[field];
      delete copy.form;
      return copy;
    });
    onChange({ ...values, [field]: nextValue });
  };

  const handleLoadWeightChange = (rawValue) => {
    if (rawValue === '') {
      updateField('load_weight', '');
      return;
    }
    const numeric = Number(rawValue);
    if (!Number.isFinite(numeric)) {
      updateField('load_weight', rawValue);
      return;
    }
    updateField('load_weight', isMetric ? kgToLbs(numeric) : numeric);
  };

  const handleSwapLocations = () => {
    setValidationErrors((prev) => {
      const copy = { ...prev };
      delete copy.origin;
      delete copy.destination;
      delete copy.form;
      return copy;
    });
    onChange({
      ...values,
      origin: values.destination,
      destination: values.origin,
    });
  };

  const handleQuickExample = () => {
    setValidationErrors({});
    onChange({
      ...values,
      origin: 'Chicago, Illinois, United States',
      destination: 'Minneapolis, Minnesota, United States',
    });
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const nextErrors = {};
    const trimmedOrigin = values.origin.trim();
    const trimmedDest = values.destination.trim();
    const loadWeightLbs = Number(values.load_weight);

    if (!trimmedOrigin) {
      nextErrors.origin = 'Origin city or state is required.';
    }
    if (!trimmedDest) {
      nextErrors.destination = 'Destination city or state is required.';
    }
    if (
      trimmedOrigin &&
      trimmedDest &&
      trimmedOrigin.toLowerCase() === trimmedDest.toLowerCase()
    ) {
      nextErrors.destination = 'Destination must differ from origin.';
    }
    if (!values.departure_time) {
      nextErrors.departure_time = 'Departure date and time are required.';
    }
    if (!Number.isFinite(loadWeightLbs) || loadWeightLbs < 0 || loadWeightLbs > 200000) {
      nextErrors.load_weight = isMetric
        ? 'Enter a valid load weight between 0 and 90,718 kg.'
        : 'Enter a valid load weight between 0 and 200,000 lb.';
    }

    if (Object.keys(nextErrors).length > 0) {
      setValidationErrors(nextErrors);
      return;
    }

    onSubmit({
      origin: trimmedOrigin,
      destination: trimmedDest,
      departure_time: values.departure_time,
      load_weight: loadWeightLbs,
      interval_miles: Number(values.interval_miles),
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-lg font-semibold leading-none text-ink">Plan a trip</h2>

        <div className="flex items-center gap-2">
          {!values.origin && !values.destination ? (
            <button
              type="button"
              onClick={handleQuickExample}
              disabled={isLoading}
              className="text-xs font-medium text-interstate hover:text-interstate-dark hover:underline disabled:opacity-50"
            >
              Try Chicago to Minneapolis
            </button>
          ) : null}

          <button
            type="button"
            onClick={onToggleUnitSystem}
            title={`Switch to ${isMetric ? 'Imperial (mi, lb, mph)' : 'Metric (km, kg, km/h)'}`}
            aria-label={`Switch units to ${isMetric ? 'Imperial' : 'Metric'}`}
            className="inline-flex items-center gap-1 rounded-md border border-rule bg-white px-2 py-1 text-[11px] font-semibold text-ink-soft transition-colors hover:border-ink-faint hover:text-ink"
          >
            <ArrowLeftRight className="h-3 w-3 text-ink-soft" />
            <span>{isMetric ? 'km, kg' : 'mi, lb'}</span>
          </button>
        </div>
      </div>

      {/* Origin + Swap + Destination */}
      <div className="relative space-y-2.5">
        <LocationInput
          id="route-origin"
          label="From"
          value={values.origin}
          onChange={(val) => updateField('origin', val)}
          placeholder="City, state"
          variant="origin"
          disabled={isLoading}
          error={validationErrors.origin}
          resolvedName={resolvedOrigin?.display_name || ''}
        />

        <div className="-my-1 flex justify-end">
          <button
            type="button"
            onClick={handleSwapLocations}
            disabled={isLoading}
            title="Swap origin and destination"
            aria-label="Swap origin and destination"
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-interstate hover:bg-interstate/5 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ArrowUpDown className="h-3 w-3" />
            Swap from and to
          </button>
        </div>

        <LocationInput
          id="route-destination"
          label="To"
          value={values.destination}
          onChange={(val) => updateField('destination', val)}
          placeholder="City, state"
          variant="destination"
          disabled={isLoading}
          error={validationErrors.destination}
          resolvedName={resolvedDestination?.display_name || ''}
        />
      </div>

      {/* Departure Date & Time */}
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor="route-departure"
            className="flex items-center gap-1.5 text-xs font-semibold text-ink"
          >
            <Clock className="h-3.5 w-3.5 text-ink-faint" />
            Departure
          </label>
          {resolvedOrigin?.timezone ? (
            <span className="text-[11px] text-ink-soft">
              {resolvedOrigin.timezone}
            </span>
          ) : null}
        </div>
        <input
          id="route-departure"
          type="datetime-local"
          value={values.departure_time}
          onChange={(e) => updateField('departure_time', e.target.value)}
          disabled={isLoading}
          aria-invalid={Boolean(validationErrors.departure_time)}
          className={`w-full rounded-md border bg-white px-3 py-2 text-sm text-ink transition-colors focus:outline-none focus:ring-2 disabled:cursor-not-allowed disabled:bg-paper ${
            validationErrors.departure_time
              ? 'border-red-400 focus:border-red-500 focus:ring-red-500/20'
              : 'border-rule hover:border-ink-faint focus:border-interstate focus:ring-interstate/15'
          }`}
        />
        <p className="text-[11px] text-ink-soft">
          Local time at the origin. Forecasts reach 7 days out.
        </p>
        {validationErrors.departure_time ? (
          <p className="text-xs font-medium text-red-600" role="alert">
            {validationErrors.departure_time}
          </p>
        ) : null}
      </div>

      {/* Load Weight & Sampling Interval */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <label
            htmlFor="route-load-weight"
            className="flex items-center gap-1.5 text-xs font-semibold text-ink"
          >
            <Scale className="h-3.5 w-3.5 text-ink-faint" />
            Load ({isMetric ? 'kg' : 'lb'})
          </label>
          <input
            id="route-load-weight"
            type="number"
            min={0}
            max={isMetric ? 90718 : 200000}
            step={isMetric ? 250 : 500}
            value={displayedLoadWeight}
            onChange={(e) => handleLoadWeightChange(e.target.value)}
            disabled={isLoading}
            aria-invalid={Boolean(validationErrors.load_weight)}
            className={`w-full rounded-md border bg-white px-3 py-2 text-sm text-ink tabular-nums transition-colors focus:outline-none focus:ring-2 disabled:cursor-not-allowed disabled:bg-paper ${
              validationErrors.load_weight
                ? 'border-red-400 focus:border-red-500 focus:ring-red-500/20'
                : 'border-rule hover:border-ink-faint focus:border-interstate focus:ring-interstate/15'
            }`}
          />
          {validationErrors.load_weight ? (
            <p className="text-xs font-medium text-red-600" role="alert">
              {validationErrors.load_weight}
            </p>
          ) : null}
        </div>

        <div className="space-y-1">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-ink">
            <SlidersHorizontal className="h-3.5 w-3.5 text-ink-faint" />
            Check weather every
          </span>
          <div
            role="radiogroup"
            aria-label="Sampling interval"
            className="grid grid-cols-3 rounded-md border border-rule bg-paper p-0.5"
          >
            {SAMPLE_INTERVALS.map((miles) => {
              const active = Number(values.interval_miles) === miles;
              const labelText = isMetric ? `${Math.round(milesToKm(miles))} km` : `${miles} mi`;
              return (
                <button
                  key={miles}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={isLoading}
                  onClick={() => updateField('interval_miles', miles)}
                  className={`rounded-md py-1.5 text-xs font-semibold transition-all disabled:cursor-not-allowed ${
                    active
                      ? 'bg-white text-ink shadow-[0_1px_2px_rgb(27_37_48/0.15)]'
                      : 'text-ink-soft hover:text-ink'
                  }`}
                >
                  {labelText}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <p className="text-[11px] text-ink-soft">
        {getLoadThresholdHint(values.load_weight, unitSystem)}
      </p>

      <button
        type="submit"
        disabled={isLoading}
        className="flex w-full items-center justify-center gap-2 rounded-md bg-interstate px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-interstate-dark disabled:cursor-not-allowed disabled:opacity-70"
      >
        {isLoading ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" />
            Checking routes and forecast…
          </>
        ) : (
          <>
            <Navigation className="h-4 w-4" />
            Compare routes
          </>
        )}
      </button>

      {onCancel ? (
        <button
          type="button"
          onClick={onCancel}
          disabled={isLoading}
          className="w-full text-center text-xs font-medium text-ink-soft hover:text-ink disabled:opacity-50"
        >
          Keep current results
        </button>
      ) : null}
    </form>
  );
}
