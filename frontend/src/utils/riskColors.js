/**
 * Shared weather risk color palette, labels, ordering, and Tailwind style helpers.
 */

export const RISK_COLORS = {
  LOW: '#22C55E',
  MODERATE: '#EAB308',
  HIGH: '#F97316',
  SEVERE: '#EF4444',
  NO_TRAVEL: '#7E22CE',
  UNKNOWN: '#64748B',
};

export const RISK_LABELS = {
  LOW: 'Low',
  MODERATE: 'Moderate',
  HIGH: 'High',
  SEVERE: 'Severe',
  NO_TRAVEL: 'No Travel',
  UNKNOWN: 'Unknown',
};

export const RISK_ORDER = [
  'LOW',
  'MODERATE',
  'HIGH',
  'SEVERE',
  'NO_TRAVEL',
  'UNKNOWN',
];

const RISK_STYLE_MAP = {
  LOW: {
    color: RISK_COLORS.LOW,
    label: RISK_LABELS.LOW,
    bgClass: 'bg-emerald-50',
    textClass: 'text-emerald-700',
    borderClass: 'border-emerald-200',
    badgeClass: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
  },
  MODERATE: {
    color: RISK_COLORS.MODERATE,
    label: RISK_LABELS.MODERATE,
    bgClass: 'bg-amber-50',
    textClass: 'text-amber-800',
    borderClass: 'border-amber-200',
    badgeClass: 'bg-amber-50 text-amber-800 border border-amber-200',
  },
  HIGH: {
    color: RISK_COLORS.HIGH,
    label: RISK_LABELS.HIGH,
    bgClass: 'bg-orange-50',
    textClass: 'text-orange-800',
    borderClass: 'border-orange-200',
    badgeClass: 'bg-orange-50 text-orange-800 border border-orange-200',
  },
  SEVERE: {
    color: RISK_COLORS.SEVERE,
    label: RISK_LABELS.SEVERE,
    bgClass: 'bg-red-50',
    textClass: 'text-red-700',
    borderClass: 'border-red-200',
    badgeClass: 'bg-red-50 text-red-700 border border-red-200',
  },
  NO_TRAVEL: {
    color: RISK_COLORS.NO_TRAVEL,
    label: RISK_LABELS.NO_TRAVEL,
    bgClass: 'bg-purple-50',
    textClass: 'text-purple-800',
    borderClass: 'border-purple-200',
    badgeClass: 'bg-purple-50 text-purple-800 border border-purple-200',
  },
  UNKNOWN: {
    color: RISK_COLORS.UNKNOWN,
    label: RISK_LABELS.UNKNOWN,
    bgClass: 'bg-slate-100',
    textClass: 'text-slate-700',
    borderClass: 'border-slate-300',
    badgeClass: 'bg-slate-100 text-slate-700 border border-slate-300',
  },
};

/**
 * Resolve color and Tailwind classes for a given risk level.
 *
 * @param {string} level
 * @returns {{ color: string, bgClass: string, textClass: string, borderClass: string, badgeClass: string, label: string }}
 */
export function getRiskStyle(level) {
  const normalized = typeof level === 'string' ? level.toUpperCase() : 'UNKNOWN';
  return RISK_STYLE_MAP[normalized] || RISK_STYLE_MAP.UNKNOWN;
}
