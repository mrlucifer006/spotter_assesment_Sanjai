/**
 * Shared duration, distance, ETA, and datetime formatting helpers.
 */

export const MILES_TO_KM = 1.609344;
export const LBS_TO_KG = 0.45359237;
export const MPH_TO_KMH = 1.609344;
export const INCH_TO_MM = 25.4;

export function lbsToKg(lbs) {
  return Math.round(Number(lbs) * LBS_TO_KG);
}

export function kgToLbs(kg) {
  return Math.round(Number(kg) / LBS_TO_KG);
}

export function milesToKm(miles) {
  return Number(miles) * MILES_TO_KM;
}

export function convertDistance(miles, unitSystem = 'imperial') {
  const num = Number(miles);
  if (!Number.isFinite(num)) return null;
  return unitSystem === 'metric' ? num * MILES_TO_KM : num;
}

/**
 * Format duration in seconds into compact hours/minutes (e.g. "6 hr 12 min").
 *
 * @param {number | null | undefined} seconds
 * @returns {string}
 */
export function formatDuration(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) {
    return '—';
  }
  const totalMinutes = Math.max(0, Math.round(Number(seconds) / 60));
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;

  if (hours === 0) {
    return `${mins} min`;
  }
  if (mins === 0) {
    return `${hours} hr`;
  }
  return `${hours} hr ${mins} min`;
}

/**
 * Format distance in miles or kilometers (e.g. "408.5 mi" or "657.4 km").
 *
 * @param {number | null | undefined} miles
 * @param {'imperial' | 'metric'} [unitSystem]
 * @returns {string}
 */
export function formatDistance(miles, unitSystem = 'imperial') {
  if (miles == null || !Number.isFinite(Number(miles))) {
    return '—';
  }
  const value = unitSystem === 'metric' ? Number(miles) * MILES_TO_KM : Number(miles);
  const unit = unitSystem === 'metric' ? 'km' : 'mi';
  return `${value.toLocaleString('en-US', {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} ${unit}`;
}

export function formatWind(mph, unitSystem = 'imperial') {
  if (mph == null || !Number.isFinite(Number(mph))) {
    return 'N/A';
  }
  const value = unitSystem === 'metric' ? Number(mph) * MPH_TO_KMH : Number(mph);
  const unit = unitSystem === 'metric' ? 'km/h' : 'mph';
  return `${value.toFixed(1)} ${unit}`;
}

export function formatPrecip(inHr, unitSystem = 'imperial') {
  if (inHr == null || !Number.isFinite(Number(inHr))) {
    return 'N/A';
  }
  if (unitSystem === 'metric') {
    const mmHr = Number(inHr) * INCH_TO_MM;
    return `${mmHr.toFixed(1)} mm/hr`;
  }
  return `${Number(inHr).toFixed(2)} in/hr`;
}

/**
 * Format delta vs fastest route duration (e.g. "+25 min" or "Fastest").
 *
 * @param {number | null | undefined} seconds
 * @returns {string}
 */
export function formatDeltaDuration(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) {
    return '—';
  }
  const totalMinutes = Math.round(Number(seconds) / 60);
  if (totalMinutes <= 0) {
    return 'Fastest';
  }
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;

  if (hours === 0) {
    return `+${mins} min`;
  }
  if (mins === 0) {
    return `+${hours} hr`;
  }
  return `+${hours} hr ${mins} min`;
}

/**
 * Format an ISO timestamp in the given IANA timezone with short TZ name.
 * Falls back cleanly if the timezone is omitted or unsupported.
 *
 * @param {string | null | undefined} isoString
 * @param {string | null | undefined} timeZone
 * @returns {string}
 */
export function formatEta(isoString, timeZone) {
  if (!isoString) {
    return '—';
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return '—';
  }

  const baseOptions = {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  };

  if (timeZone) {
    try {
      return new Intl.DateTimeFormat('en-US', {
        ...baseOptions,
        timeZone,
        timeZoneName: 'short',
      }).format(date);
    } catch {
      // Fall through to local/default timezone formatting
    }
  }

  try {
    return new Intl.DateTimeFormat('en-US', {
      ...baseOptions,
      timeZoneName: 'short',
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

/**
 * Return a "YYYY-MM-DDTHH:mm" string ~1 hour from now for datetime-local inputs.
 *
 * @returns {string}
 */
export function formatDefaultDepartureLocal() {
  const target = new Date(Date.now() + 60 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  const year = target.getFullYear();
  const month = pad(target.getMonth() + 1);
  const day = pad(target.getDate());
  const hours = pad(target.getHours());
  const minutes = pad(target.getMinutes());
  return `${year}-${month}-${day}T${hours}:${minutes}`;
}

/**
 * Compute an ISO UTC ETA string from departure UTC + duration seconds when
 * an explicit checkpoint ETA is unavailable.
 *
 * @param {string | null | undefined} departureUtcIso
 * @param {number | null | undefined} durationSeconds
 * @returns {string | null}
 */
export function computeEtaIso(departureUtcIso, durationSeconds) {
  if (!departureUtcIso || !Number.isFinite(Number(durationSeconds))) {
    return null;
  }
  const baseMs = Date.parse(departureUtcIso);
  if (Number.isNaN(baseMs)) {
    return null;
  }
  return new Date(baseMs + Number(durationSeconds) * 1000).toISOString();
}
