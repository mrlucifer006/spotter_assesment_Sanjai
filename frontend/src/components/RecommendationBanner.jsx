import { CloudOff, Info, OctagonAlert, RouteOff } from 'lucide-react';
import { formatDistance, formatDuration } from '../utils/formatting';

const BLOCKED_STATUS = {
  ALL_NO_TRAVEL: {
    icon: OctagonAlert,
    title: 'Don’t leave at this time',
    className: 'border-purple-300 bg-purple-50 text-purple-950',
    iconClass: 'text-purple-700',
  },
  MIXED_UNSAFE_AND_INCOMPLETE: {
    icon: OctagonAlert,
    title: 'No route is safe to recommend',
    className: 'border-red-200 bg-red-50 text-red-950',
    iconClass: 'text-red-600',
  },
  INCOMPLETE_COVERAGE: {
    icon: CloudOff,
    title: 'Not enough forecast data to recommend a route',
    className: 'border-amber-200 bg-amber-50 text-amber-950',
    iconClass: 'text-amber-700',
  },
  NO_ROUTES: {
    icon: RouteOff,
    title: 'No drivable route found',
    className: 'border-rule bg-white text-ink',
    iconClass: 'text-ink-soft',
  },
};

function SignStat({ label, value }) {
  return (
    <div>
      <dt className="text-[11px] text-white/70">{label}</dt>
      <dd className="font-display text-lg font-semibold leading-tight tabular-nums">{value}</dd>
    </div>
  );
}

/**
 * The route decision. A recommended route is shown as a green guide sign;
 * any other outcome explains why no route was picked and what to change.
 */
export default function RecommendationBanner({
  recommendation,
  routes = [],
  warnings = [],
  unitSystem = 'imperial',
}) {
  if (!recommendation && warnings.length === 0) {
    return null;
  }

  const status = recommendation?.status;
  const best = routes.find((r) => r.route_id === recommendation?.recommended_route_id);
  const bestSummary = best?.summary || best;

  return (
    <div className="space-y-2">
      {status === 'RECOMMENDED' && bestSummary ? (
        <section
          role="status"
          aria-live="polite"
          aria-label="Recommended route"
          className="rounded-lg bg-sign p-1 text-white shadow-[0_6px_18px_-8px_rgb(14_107_66/0.7)]"
        >
          {/* Inner hairline border echoes the white border on a guide sign */}
          <div className="rounded-md border-2 border-white/85 px-4 pb-4 pt-3">
            <p className="text-xs font-medium text-white/80">Recommended route</p>
            <h2 className="mt-0.5 font-display text-[2rem] font-bold leading-none tracking-tight">
              {bestSummary.name}
            </h2>
            <p className="mt-2.5 text-[13px] leading-relaxed text-white/90">
              {recommendation.explanation}
            </p>
            <dl className="mt-3 grid grid-cols-3 gap-3 border-t border-white/25 pt-3">
              <SignStat label="Drive time" value={formatDuration(bestSummary.total_duration_seconds)} />
              <SignStat
                label="Severe miles"
                value={formatDistance(bestSummary.severe_miles, unitSystem)}
              />
              <SignStat label="High miles" value={formatDistance(bestSummary.high_miles, unitSystem)} />
            </dl>
          </div>
        </section>
      ) : null}

      {status && status !== 'RECOMMENDED' ? <BlockedNotice status={status} recommendation={recommendation} /> : null}

      {warnings.length > 0 ? (
        <div className="flex gap-2 px-1 text-xs leading-relaxed text-ink-soft">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
          <ul className="space-y-1">
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function BlockedNotice({ status, recommendation }) {
  const config = BLOCKED_STATUS[status] || BLOCKED_STATUS.INCOMPLETE_COVERAGE;
  const Icon = config.icon;
  return (
    <section role="status" aria-live="polite" className={`rounded-lg border p-4 ${config.className}`}>
      <div className="flex items-start gap-2.5">
        <Icon className={`mt-0.5 h-5 w-5 shrink-0 ${config.iconClass}`} aria-hidden="true" />
        <div>
          <h2 className="font-display text-xl font-semibold leading-tight">{config.title}</h2>
          <p className="mt-1 text-[13px] leading-relaxed opacity-90">{recommendation.explanation}</p>
        </div>
      </div>
    </section>
  );
}
