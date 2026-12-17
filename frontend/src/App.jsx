import { useCallback, useState } from 'react';
import { Map as MapIcon, PanelLeftClose, PanelLeftOpen, SlidersHorizontal, X } from 'lucide-react';
import ErrorState from './components/ErrorState';
import ForecastSlider from './components/ForecastSlider';
import LoadingState from './components/LoadingState';
import MapView from './components/MapView';
import RecommendationBanner from './components/RecommendationBanner';
import RiskLegend from './components/RiskLegend';
import RouteForm from './components/RouteForm';
import RouteSummaryList from './components/RouteSummaryList';
import TripSummary from './components/TripSummary';
import WeatherControls from './components/WeatherControls';
import { useForecast } from './hooks/useForecast';
import { useRouteAnalysis } from './hooks/useRouteAnalysis';
import { formatDefaultDepartureLocal } from './utils/formatting';
import './App.css';

function BrandMark() {
  // Interstate-shield silhouette: the product's one piece of ornament.
  return (
    <svg viewBox="0 0 32 34" className="h-8 w-8 shrink-0" aria-hidden="true">
      <path
        d="M16 1c4 2.2 9 2.6 14 1.4.9 9.6-.6 20.6-14 30.6C2.6 23 1.1 12 2 2.4 7 3.6 12 3.2 16 1z"
        fill="var(--color-interstate)"
      />
      <path d="M3.4 9.5h25.2" stroke="#fff" strokeWidth="1.4" />
      <path
        d="M11 15.5l5 9 5-9"
        fill="none"
        stroke="#fff"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export default function App() {
  const [formValues, setFormValues] = useState(() => ({
    origin: '',
    destination: '',
    departure_time: formatDefaultDepartureLocal(),
    load_weight: 35000,
    interval_miles: 25,
  }));

  const [isDesktopSidebarOpen, setIsDesktopSidebarOpen] = useState(true);
  const [isMobileDrawerOpen, setIsMobileDrawerOpen] = useState(true);
  const [isFormOpen, setIsFormOpen] = useState(true);
  const [submittedTrip, setSubmittedTrip] = useState(null);
  const [showCheckpoints, setShowCheckpoints] = useState(true);
  const [unitSystem, setUnitSystem] = useState('imperial');
  const [fitSignal, setFitSignal] = useState(0);

  const toggleUnitSystem = useCallback(() => {
    setUnitSystem((prev) => (prev === 'imperial' ? 'metric' : 'imperial'));
  }, []);

  const { data, isLoading, error, selectedRouteId, setSelectedRouteId, analyze, retry, clearError } =
    useRouteAnalysis();

  const forecast = useForecast(data?.heatmap || null);

  const handleAnalyzeSubmit = useCallback(
    async (params) => {
      const result = await analyze(params);
      if (result) {
        setSubmittedTrip(params);
        setIsFormOpen(false);
        setFitSignal((n) => n + 1);
      }
    },
    [analyze],
  );

  const handleFitRoutes = useCallback(() => setFitSignal((n) => n + 1), []);

  const handleSelectRoute = useCallback(
    (routeId) => {
      setSelectedRouteId(routeId);
      setIsMobileDrawerOpen(false);
    },
    [setSelectedRouteId],
  );

  const hasHeatmapFrames = Boolean(data?.heatmap?.frames?.length);
  const showResults = !isLoading && !error && data;
  const showForm = isFormOpen || !data;
  const activeResolvedOrigin =
    !error && data?.origin?.query === formValues.origin.trim() ? data.origin : null;
  const activeResolvedDestination =
    !error && data?.destination?.query === formValues.destination.trim() ? data.destination : null;

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-paper font-sans text-ink md:flex-row">
      {/* Mobile header */}
      <header className="flex shrink-0 items-center justify-between border-b border-rule bg-white px-3.5 py-2.5 md:hidden">
        <div className="flex min-w-0 items-center gap-2.5">
          <BrandMark />
          <span className="truncate font-display text-lg font-semibold">Spotter Weather Routing</span>
        </div>
        <button
          type="button"
          onClick={() => setIsMobileDrawerOpen((open) => !open)}
          className="inline-flex items-center gap-1.5 rounded-md border border-rule bg-white px-3 py-1.5 text-xs font-semibold text-ink hover:bg-paper"
        >
          {isMobileDrawerOpen ? (
            <>
              <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
              Show map
            </>
          ) : (
            <>
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Show routes
            </>
          )}
        </button>
      </header>

      {isMobileDrawerOpen ? (
        <div
          className="fixed inset-0 z-[1150] bg-ink/40 md:hidden"
          onClick={() => setIsMobileDrawerOpen(false)}
          aria-hidden="true"
        />
      ) : null}

      <aside
        aria-label="Trip planner"
        className={`fixed inset-y-0 left-0 z-[1200] flex w-full max-w-[420px] flex-col border-r border-rule bg-paper shadow-2xl transition-transform duration-200 md:static md:z-auto md:shadow-none md:transition-none ${
          isMobileDrawerOpen ? 'translate-x-0' : '-translate-x-full'
        } ${isDesktopSidebarOpen ? 'md:w-[400px] md:shrink-0 md:translate-x-0' : 'md:hidden'}`}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-rule bg-white px-4 py-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <BrandMark />
            <div className="min-w-0">
              <h1 className="truncate font-display text-xl font-semibold leading-none">
                Spotter Weather Routing
              </h1>
              <p className="mt-1 truncate text-xs text-ink-soft">
                Safest route for the forecast and your load
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setIsDesktopSidebarOpen(false)}
            aria-label="Hide trip planner"
            title="Hide trip planner"
            className="hidden rounded-md p-1.5 text-ink-faint hover:bg-paper hover:text-ink md:inline-flex"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setIsMobileDrawerOpen(false)}
            aria-label="Close trip planner"
            className="inline-flex rounded-md p-1.5 text-ink-faint hover:bg-paper hover:text-ink md:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {!showForm ? (
          <TripSummary
            trip={submittedTrip}
            origin={data?.origin}
            destination={data?.destination}
            departure={data?.departure}
            unitSystem={unitSystem}
            onEdit={() => setIsFormOpen(true)}
          />
        ) : null}

        <div className="custom-scrollbar flex-1 space-y-4 overflow-y-auto p-4">
          {showForm ? (
            <div className="rounded-lg border border-rule bg-white p-4">
              <RouteForm
                values={formValues}
                onChange={setFormValues}
                onSubmit={handleAnalyzeSubmit}
                onCancel={data ? () => setIsFormOpen(false) : null}
                isLoading={isLoading}
                resolvedOrigin={activeResolvedOrigin}
                resolvedDestination={activeResolvedDestination}
                unitSystem={unitSystem}
                onToggleUnitSystem={toggleUnitSystem}
              />
            </div>
          ) : null}

          {isLoading ? <LoadingState /> : null}

          {!isLoading && error ? (
            <ErrorState error={error} onRetry={retry} onDismiss={clearError} />
          ) : null}

          {showResults ? (
            <>
              <RecommendationBanner
                recommendation={data.recommendation}
                routes={data.routes}
                warnings={data.warnings}
                unitSystem={unitSystem}
              />
              <RouteSummaryList
                routes={data.routes}
                selectedRouteId={selectedRouteId}
                onSelectRoute={handleSelectRoute}
                departure={data.departure}
                origin={data.origin}
                destination={data.destination}
                unitSystem={unitSystem}
              />
              <button
                type="button"
                onClick={() => setIsMobileDrawerOpen(false)}
                className="flex w-full items-center justify-center gap-2 rounded-md border border-rule bg-white py-2 text-xs font-semibold text-ink hover:bg-paper md:hidden"
              >
                <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
                See routes on the map
              </button>
            </>
          ) : null}

          {!isLoading && !error && !data ? (
            <p className="px-1 text-xs leading-relaxed text-ink-soft">
              You&apos;ll get up to three routes. Each one is checked against the hourly wind, rain
              and snow forecast for the time your truck reaches each checkpoint, with the wind limits
              tightened for heavier loads.
            </p>
          ) : null}
        </div>
      </aside>

      <main className="relative h-full min-h-0 min-w-0 flex-1">
        <MapView
          routes={data?.routes || []}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
          origin={data?.origin || null}
          destination={data?.destination || null}
          heatmap={data?.heatmap || null}
          interpolatedPoints={forecast.interpolatedPoints}
          showHeatmap={forecast.showHeatmap}
          layerMode={forecast.layerMode}
          showCheckpoints={showCheckpoints}
          fitSignal={fitSignal}
          unitSystem={unitSystem}
        />

        {!isDesktopSidebarOpen ? (
          <button
            type="button"
            onClick={() => setIsDesktopSidebarOpen(true)}
            aria-label="Show trip planner"
            className="absolute left-14 top-3 z-[1000] hidden items-center gap-1.5 rounded-md border border-rule bg-white px-3 py-2 text-xs font-semibold text-ink shadow-md hover:bg-paper md:inline-flex"
          >
            <PanelLeftOpen className="h-4 w-4 text-interstate" aria-hidden="true" />
            Trip planner
          </button>
        ) : null}

        <div className="pointer-events-none absolute right-3 top-3 z-[1000] max-w-[calc(100%-1.5rem)]">
          <div className="pointer-events-auto">
            <WeatherControls
              layerMode={forecast.layerMode}
              setLayerMode={forecast.setLayerMode}
              showHeatmap={forecast.showHeatmap}
              setShowHeatmap={forecast.setShowHeatmap}
              showCheckpoints={showCheckpoints}
              setShowCheckpoints={setShowCheckpoints}
              onFitRoutes={handleFitRoutes}
              unitSystem={unitSystem}
              onToggleUnitSystem={toggleUnitSystem}
            />
          </div>
        </div>

        {hasHeatmapFrames ? (
          <div className="pointer-events-none absolute bottom-3 left-1/2 z-[1000] w-[calc(100%-1.5rem)] max-w-2xl -translate-x-1/2">
            <div className="pointer-events-auto">
              <ForecastSlider
                forecast={forecast}
                departureTimezone={data?.departure?.timezone || data?.origin?.timezone}
                heatmap={data?.heatmap || null}
              />
            </div>
          </div>
        ) : (
          <div className="pointer-events-none absolute bottom-4 left-3 z-[1000]">
            <div className="pointer-events-auto">
              <RiskLegend variant="panel" />
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
