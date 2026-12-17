import RouteCard from './RouteCard';

/**
 * Side-by-side comparison of every analyzed route, recommended first.
 */
export default function RouteSummaryList({
  routes = [],
  selectedRouteId,
  onSelectRoute,
  departure,
  origin,
  destination,
  unitSystem = 'imperial',
}) {
  if (!routes.length) {
    return null;
  }

  const ordered = [...routes].sort(
    (a, b) => Number(Boolean((b.summary || b).recommended)) - Number(Boolean((a.summary || a).recommended)),
  );

  return (
    <section aria-labelledby="route-list-heading" className="space-y-2">
      <h2 id="route-list-heading" className="px-1 font-display text-base font-semibold text-ink-soft">
        Compare {routes.length} route{routes.length === 1 ? '' : 's'}
      </h2>
      <div className="space-y-2">
        {ordered.map((route) => (
          <RouteCard
            key={route.route_id}
            route={route}
            isSelected={route.route_id === selectedRouteId}
            onSelect={onSelectRoute}
            departure={departure}
            origin={origin}
            destination={destination}
            unitSystem={unitSystem}
          />
        ))}
      </div>
    </section>
  );
}
