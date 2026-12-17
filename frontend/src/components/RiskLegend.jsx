import { RISK_COLORS, RISK_LABELS, RISK_ORDER } from '../utils/riskColors';

/**
 * Risk level key. Renders inline (inside the forecast bar) by default,
 * or as its own floating panel with variant="panel".
 */
export function RiskLegend({ variant = 'inline' }) {
  const list = (
    <ul aria-label="Risk levels" className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {RISK_ORDER.map((level) => (
        <li key={level} className="flex items-center gap-1.5 whitespace-nowrap text-[11px] text-ink-soft">
          <span
            aria-hidden="true"
            className="inline-block h-2 w-4 shrink-0 rounded-sm"
            style={{ backgroundColor: RISK_COLORS[level] }}
          />
          {RISK_LABELS[level]}
        </li>
      ))}
    </ul>
  );

  if (variant !== 'panel') {
    return list;
  }

  return (
    <aside
      aria-label="Map key"
      className="rounded-lg border border-rule bg-white/95 px-3 py-2 shadow-md backdrop-blur"
    >
      {list}
    </aside>
  );
}

export default RiskLegend;
