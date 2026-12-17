import { RISK_COLORS, RISK_LABELS, getRiskStyle } from '../utils/riskColors';
import { formatDistance, formatEta, formatPrecip, formatWind } from '../utils/formatting';

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function resolveCheckpointNumber(checkpoint, fallbackIndex) {
  const candidate =
    checkpoint?.index ??
    checkpoint?.checkpoint_index ??
    checkpoint?.checkpoint_number ??
    checkpoint?.number ??
    checkpoint?.seq;
  if (Number.isFinite(Number(candidate))) {
    return Number(candidate);
  }
  return fallbackIndex ?? 1;
}

/**
 * Builds an escaped HTML string for a Leaflet checkpoint popup.
 */
export function renderCheckpointPopupHtml(
  checkpoint,
  routeName = 'Selected Route',
  originTimezone = 'UTC',
  fallbackIndex = 1,
  unitSystem = 'imperial',
) {
  const cp = checkpoint || {};
  const weather = cp.weather || cp;
  const risk = cp.risk || {};

  const riskLevel = risk.risk_level || cp.risk_level || 'UNKNOWN';
  const riskStyle = getRiskStyle(riskLevel);
  const riskColor = RISK_COLORS[riskLevel] || riskStyle?.color || RISK_COLORS.UNKNOWN || '#64748B';
  const riskLabel = RISK_LABELS[riskLevel] || riskStyle?.label || riskLevel;
  const badgeBg = `${riskColor}24`;
  const badgeBorder = `${riskColor}66`;

  const cpNumber = resolveCheckpointNumber(cp, fallbackIndex);
  const miles =
    cp.mile ??
    cp.mile_from_origin ??
    cp.miles_from_origin ??
    cp.distance_miles ??
    cp.distance_from_origin_miles;
  const distanceText =
    miles !== null && miles !== undefined && Number.isFinite(Number(miles))
      ? formatDistance(Number(miles), unitSystem)
      : 'N/A';

  const etaIso = cp.eta_utc || cp.eta || cp.timestamp_utc;
  const tz = originTimezone || 'UTC';
  const etaOriginText = etaIso ? formatEta(etaIso, tz) : 'N/A';
  const etaUtcText = etaIso ? formatEta(etaIso, 'UTC') : 'N/A';

  const windText = formatWind(weather.wind_speed_mph ?? weather.wind_mph, unitSystem);
  const rainText = formatPrecip(weather.rain_in_hr, unitSystem);
  const snowText = formatPrecip(weather.snow_in_hr, unitSystem);

  const loadAdjusted = Boolean(risk.load_adjusted);
  const reasons = Array.isArray(risk.risk_reasons) ? risk.risk_reasons : [];

  const reasonsHtml =
    reasons.length > 0
      ? `<ul style="margin:8px 0 0;padding-left:16px;font-size:12px;line-height:1.45;color:#4a5563;">
          ${reasons.map((r) => `<li style="margin-bottom:2px;">${escapeHtml(r)}</li>`).join('')}
        </ul>`
      : '';

  const loadBadgeHtml = loadAdjusted
    ? `<div style="margin-top:8px;padding:5px 8px;border-radius:5px;background:#fff4e8;border:1px solid #f9c48a;color:#9a3d06;font-size:11px;font-weight:600;">
         Heavy load raised the wind risk at this point
       </div>`
    : '';

  const stat = (label, value) => `
    <div style="background:#f2f3ef;border-radius:5px;padding:6px 4px;">
      <div style="font-size:10px;color:#7a8491;">${label}</div>
      <div style="font-family:var(--font-display);font-size:15px;font-weight:600;color:#1b2530;margin-top:1px;">${escapeHtml(value)}</div>
    </div>`;

  return `
    <div style="font-family:var(--font-sans);min-width:240px;max-width:300px;color:#1b2530;">
      <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;margin-bottom:8px;">
        <div>
          <div style="font-size:11px;color:#7a8491;">${escapeHtml(routeName)}</div>
          <div style="font-family:var(--font-display);font-size:18px;font-weight:600;line-height:1.15;">
            Checkpoint ${escapeHtml(cpNumber)} at ${escapeHtml(distanceText)}
          </div>
        </div>
        <span style="display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;white-space:nowrap;background:${escapeHtml(badgeBg)};color:#1b2530;border:1px solid ${escapeHtml(badgeBorder)};">
          <span style="width:8px;height:8px;border-radius:2px;background:${escapeHtml(riskColor)};display:inline-block;"></span>
          ${escapeHtml(riskLabel)}
        </span>
      </div>

      <div style="font-size:12px;margin-bottom:8px;">
        <div style="display:flex;justify-content:space-between;gap:8px;">
          <span style="color:#7a8491;">Truck arrives</span>
          <span style="font-weight:600;">${escapeHtml(etaOriginText)}</span>
        </div>
        <div style="display:flex;justify-content:space-between;gap:8px;margin-top:2px;">
          <span style="color:#7a8491;">In UTC</span>
          <span style="color:#4a5563;">${escapeHtml(etaUtcText)}</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;text-align:center;">
        ${stat('Wind', windText)}
        ${stat('Rain', rainText)}
        ${stat('Snow', snowText)}
      </div>

      ${loadBadgeHtml}
      ${reasonsHtml}
    </div>
  `;
}
