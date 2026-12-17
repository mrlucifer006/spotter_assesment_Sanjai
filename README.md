# Spotter Weather-Aware Truck Routing

A full-stack **React + Django** logistics and weather intelligence application that helps truck drivers and dispatchers choose the safest, most efficient route based on **hourly weather forecasts**, **cargo load weight**, **segment-interpolated checkpoint ETAs**, and **travel time**.

---

## Table of Contents

- [Overview & Features](#overview--features)
- [Technology Stack](#technology-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Local Installation](#local-installation)
- [Environment Variables](#environment-variables)
- [REST API Documentation](#rest-api-documentation)
- [Weather Risk, Load Rules & Recommendation Algorithm](#weather-risk-load-rules--recommendation-algorithm)
- [Checkpoint ETA & Corridor Heatmap Architecture](#checkpoint-eta--corridor-heatmap-architecture)
- [Performance Optimizations](#performance-optimizations)
- [Assumptions & Limitations](#assumptions--limitations)
- [Third-Party API Attribution](#third-party-api-attribution)
- [Testing](#testing)
- [Deployment](#deployment)
- [Loom Walkthrough Guide & Deterministic Fixtures](#loom-walkthrough-guide--deterministic-fixtures)

---

## Overview & Features

- **3 Geographically Distinct Route Options**: Queries OSRM (`alternatives=2`, full GeoJSON, `duration,distance` annotations) with route-similarity deduplication and perpendicular midpoint waypoint fallbacks when fewer than 3 genuine corridors are returned.
- **Interval Checkpoint Sampling (10 / 25 / 50 miles)**: Samples origin, intermediate interval mileposts, and exact destination (including partial final segments) using piecewise-linear interpolation over OSRM segment-level `distance` and `duration` annotations.
- **Origin-Timezone & DST-Safe Departure Resolution**: Resolves the origin's IANA timezone first, interprets naive `datetime-local` inputs in that timezone, rejects nonexistent spring-forward DST times, and flags ambiguous fall-back DST times.
- **Load-Adjusted Weather Risk Engine**: Evaluates Wind (mph), Rain (in/hr), and Snowfall (in/hr) at each checkpoint's exact ETA using Open-Meteo's batched UTC hourly forecast, applying strict `>30,000 lb` and `>40,000 lb` wind load rules. Missing data is explicitly classified as `UNKNOWN` (never `LOW`).
- **Deterministic Lexicographic Route Recommendation**: Excludes `No Travel` and incomplete-coverage routes, then ranks eligible routes strictly by:
  1. Fewest **Severe** miles
  2. Fewest **High** miles
  3. Lowest distance-weighted **average risk**
  4. Shortest **travel time**
- **Interactive Map & 0–48 Hour Corridor Heatmap**: Built with direct Leaflet + `leaflet.heat` refs in React 19, featuring risk-colored road segments, interactive checkpoint popups, layer switching (`Combined Risk`, `Wind`, `Rain`, `Snow`), and smooth `requestAnimationFrame` 49-frame playback with frame interpolation and explicit handling of out-of-horizon hours.

---

## Technology Stack

- **Backend**: Python >=3.12, Django, `uv`, `requests`, `django-cors-headers`, `python-dotenv`, `tzdata`, Gunicorn, Django `LocMemCache` & `GZipMiddleware`, Django `TestCase`/`SimpleTestCase`.
- **Frontend**: React 19, Vite, Tailwind CSS v4, Leaflet, `leaflet.heat`, Lucide React, `date-fns`, Oxlint.
- **External APIs (Key-Free)**:
  - Open-Meteo Geocoding API & OpenStreetMap Nominatim (rate-limited fallback)
  - OSRM Public Demo Server (`router.project-osrm.org`)
  - Open-Meteo Forecast API (`api.open-meteo.com/v1/forecast`)
  - OpenStreetMap standard map tiles

---

## Architecture

```mermaid
flowchart LR
    U[React 19 + Leaflet UI] -->|POST /api/routes/analyze/| V[Django View + Validator]
    V --> G[Geocoding Service\nOpen-Meteo + Nominatim 1 req/s]
    G --> R[OSRM Routing Service\nalternatives + waypoint fallback]
    R --> C[Checkpoint Sampler\n10 / 25 / 50 mi segment ETAs]
    R --> H[Corridor Grid Sampler\n<=140 deduplicated coords]
    C --> W[Batched Weather Client\nOpen-Meteo 7-day UTC hourly]
    H --> W
    W --> E[Risk & Recommendation Engine\nThresholds + Load Rules + Lexicographic Rank]
    W --> HM[49-Frame Heatmap Builder\n0..48h intensities + availability]
    E --> JSON[GZip JSON Response]
    HM --> JSON
    JSON --> U
```

### Recommendation Workflow

```mermaid
flowchart TD
    A[Candidate Routes] --> B{Any NO_TRAVEL or\nUNKNOWN segment?}
    B -- Yes --> C[Exclude from normal recommendation]
    B -- No --> D[Eligible Route]
    D --> E[Sort by:\n1. Fewest Severe miles\n2. Fewest High miles\n3. Lowest distance-weighted avg risk\n4. Shortest travel duration]
    E --> F[Mark top route Recommended]
    C --> G{Any eligible routes left?}
    G -- No, all NO_TRAVEL --> H[ALL_NO_TRAVEL warning]
    G -- No, mixed / incomplete --> I[Separate No Travel & Incomplete Coverage warning]
```

---

## Project Structure

```text
Spotter_Assesment/
├── render.yaml
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── uv.lock
│   ├── Procfile
│   ├── .env.example
│   └── src/
│       ├── manage.py
│       ├── core/
│       │   ├── settings.py
│       │   ├── urls.py
│       │   ├── asgi.py
│       │   └── wsgi.py
│       └── routing/
│           ├── constants.py
│           ├── validators.py
│           ├── views.py
│           ├── urls.py
│           ├── engine/
│           │   ├── risk.py
│           │   └── recommendation.py
│           ├── services/
│           │   ├── http_client.py
│           │   ├── geocoding.py
│           │   ├── routing.py
│           │   ├── checkpoints.py
│           │   ├── weather.py
│           │   ├── heatmap.py
│           │   └── analysis.py
│           └── tests/
│               ├── test_risk.py
│               ├── test_recommendation.py
│               ├── test_routes.py
│               ├── test_checkpoints.py
│               ├── test_weather.py
│               └── test_api.py
└── frontend/
    ├── package.json
    ├── vite.config.js
    ├── vercel.json
    ├── .env.example
    ├── .oxlintrc.json
    └── src/
        ├── App.jsx
        ├── App.css
        ├── index.css
        ├── services/api.js
        ├── hooks/
        │   ├── useRouteAnalysis.js
        │   ├── useForecast.js
        │   └── useMapLayers.js
        ├── utils/
        │   ├── riskColors.js
        │   └── formatting.js
        └── components/
            ├── RouteForm.jsx
            ├── LocationInput.jsx
            ├── RecommendationBanner.jsx
            ├── RouteSummaryList.jsx
            ├── RouteCard.jsx
            ├── MapView.jsx
            ├── CheckpointPopup.jsx
            ├── RiskLegend.jsx
            ├── ForecastSlider.jsx
            ├── WeatherControls.jsx
            ├── LoadingState.jsx
            └── ErrorState.jsx
```

---

## Local Installation

### Prerequisites
- Python `>=3.12` and `uv`
- Node.js `>=20` and `npm`

### 1. Backend Setup

```bash
cd backend
cp .env.example .env   # Optional for local dev (DEBUG defaults to True when unset)
uv sync
uv run python src/manage.py runserver 8000
```

### 2. Frontend Setup

```bash
cd frontend
cp .env.example .env   # Sets VITE_API_BASE_URL=http://localhost:8000
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Environment Variables

### Backend (`backend/.env.example`)
| Variable | Description | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Django cryptographic secret key | Dev fallback (set in prod) |
| `DEBUG` | Enable debug mode (`True`/`False`) | `True` locally / `False` prod |
| `ALLOWED_HOSTS` | Comma-separated hostnames | `localhost,127.0.0.1` |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `OSRM_BASE_URL` | OSRM server base URL | `https://router.project-osrm.org` |
| `WEATHER_BASE_URL` | Open-Meteo forecast API base URL | `https://api.open-meteo.com/v1` |
| `GEOCODING_BASE_URL` | Open-Meteo geocoding API base URL | `https://geocoding-api.open-meteo.com/v1` |
| `NOMINATIM_BASE_URL` | Nominatim search base URL | `https://nominatim.openstreetmap.org` |
| `NOMINATIM_USER_AGENT` | Identifying User-Agent for Nominatim policy | `SpotterWeatherTruckRouting/1.0 (...)` |

### Frontend (`frontend/.env.example`)
| Variable | Description | Default |
|---|---|---|
| `VITE_API_BASE_URL` | Backend base URL | `http://localhost:8000` |

---

## REST API Documentation

### `GET /api/health/`
Returns `200 OK` with `{"status": "ok"}` for health probes.

### `POST /api/routes/analyze/`

**Request Body:**
```json
{
  "origin": "Chicago, IL",
  "destination": "Minneapolis, MN",
  "departure_time": "2026-12-20T08:00",
  "load_weight": 42000,
  "interval_miles": 25
}
```

**Response (`200 OK`):**
- `origin`, `destination`: resolved coordinates, display names, and IANA timezones.
- `departure`: `utc`, `origin_local`, `origin_timezone`, `load_weight_lbs`, `interval_miles`.
- `routes[]`: up to 3 route objects containing `coordinates`, `checkpoints` (with `eta_utc`, `eta_origin`, `weather`, `risk`), `segments` (with risk-colored geometry slices), and `summary` (distances per risk category, `average_risk`, `weather_coverage_pct`, `delta_fastest_seconds`, `recommended`).
- `recommendation`: `{ "status", "recommended_route_id", "explanation" }`.
- `heatmap`: `{ "label", "coordinates", "frames" (49 frames `0..48`), "available_hours" }`.
- `warnings`: informational warnings (e.g., OSRM passenger-car profile disclaimer, DST ambiguity, partial forecast horizon).

---

## Weather Risk, Load Rules & Recommendation Algorithm

### Thresholds (shared boundary assigned to the higher risk category)

| Condition | Low (0) | Moderate (1) | High (2) | Severe (3) | No Travel (4) |
|---|---|---|---|---|---|
| **Wind (mph)** | `< 25` | `25 <= w < 35` | `35 <= w < 45` | `45 <= w < 55` | `>= 55` |
| **Rain (in/hr)** | `< 0.10` | `0.10 <= r < 0.25` | `0.25 <= r < 0.50` | `0.50 <= r <= 1.00` | `> 1.00` |
| **Snow (in/hr)** | `< 0.5` | `0.5 <= s < 1.0` | `1.0 <= s < 2.0` | `2.0 <= s <= 3.0` | `> 3.0` |

### Load Rules (strict greater-than)
- `wind >= 55 mph` → **No Travel** for any load.
- `45 <= wind < 55 mph` and `load > 30,000 lb` → **No Travel**.
- `35 <= wind < 45 mph` and `load > 40,000 lb` → **Severe**.
- Missing weather data → **Unknown (`-1`)**, never classified as Low.

### Segment Risk & Route Ranking
- Segment risk is conservatively `UNKNOWN` if either endpoint is `UNKNOWN`, otherwise `max(start.risk, end.risk)`.
- Distance-weighted `average_risk = sum(segment_score * segment_distance) / total_distance` (computed only when 100% of segments have valid weather; `null` otherwise).
- Eligible routes (`no_travel_miles == 0` and `unknown_miles == 0`) are ranked lexicographically by: `(severe_miles, high_miles, average_risk, total_duration_seconds)`.

---

## Checkpoint ETA & Corridor Heatmap Architecture

- **Checkpoints**: `sample_route_checkpoints` walks OSRM `segment_distances_m` and `segment_durations_s` (rescaled to match route totals), interpolating both coordinates and elapsed travel time at `0, interval, 2*interval, ..., total_miles`.
- **Preceding-Hour Precipitation Semantics**: Open-Meteo hourly precipitation (`rain`, `snowfall`) represents accumulation during the preceding hour (`T` covers `T-1h..T`). Arrival during `[H:00, H:59]` maps wind to hour `H` and precipitation to `H+1` when `minute > 0` and within forecast horizon.
- **Corridor Heatmap**: Generates up to 140 deduplicated points along all route corridors + lateral offsets, returning **49 preloaded frames** (`hour 0` = departure time through `hour 48`). Combined intensity is `load_adjusted_risk_score / 4.0`, and is explicitly labeled as a **sampled forecast visualization (not continuous weather radar)**. Hours outside Open-Meteo's 7-day forecast horizon are marked `available: false` with `null` intensities.

---

## Performance Optimizations

- Single batched, 3-decimal-deduplicated Open-Meteo request per route analysis covering both checkpoints and heatmap points.
- Django `LocMemCache` for geocoding (24h), routing (30m), and weather (15m) + `GZipMiddleware` response compression.
- Persistent `requests.Session` with timeouts and bounded exponential backoff retries.
- Frontend `AbortController` request cancellation, React `useRef`-managed Leaflet & `leaflet.heat` layers updated incrementally via `setLatLngs()`, and `requestAnimationFrame` playback with linear frame interpolation.

---

## Assumptions & Limitations

1. **OSRM Profile**: Standard OSRM `driving` profiles do not account for commercial truck bridge clearances, weight limits, axle restrictions, or hazmat bans.
2. **Single-Process Cache & Nominatim Limiter**: Django's `LocMemCache` and the in-process `1 req/sec` Nominatim rate limiter assume a single worker process (`gunicorn --workers 1 --threads 4`). Scaling horizontally across multiple workers/instances requires switching to a shared Redis cache and distributed rate limiter.
3. **Forecast Horizon**: Open-Meteo provides 7 days of hourly forecasts; departures near the end of that window will have partial or unavailable `0–48h` heatmap hours and `Unknown` checkpoint segments where out of range.
4. **Corridor Heatmap**: Visualizes sampled hourly forecast intensities along route corridors, not continuous Doppler radar.

---

## Third-Party API Attribution

- Routing data powered by **OSRM** / OpenStreetMap contributors.
- Weather & Geocoding data powered by **Open-Meteo** (`https://open-meteo.com/`).
- Fallback geocoding powered by **Nominatim / OpenStreetMap** (`https://nominatim.openstreetmap.org/`).
- Map tiles `&copy; OpenStreetMap contributors`.

---

## Testing

### Backend Unit & Integration Suite (44 tests)

```bash
cd backend
uv run python src/manage.py check
uv run python src/manage.py test routing -v 2
```

Covers all wind/rain/snow/load boundary conditions, missing weather (`UNKNOWN`), segment `UNKNOWN` handling, distance-weighted average risk, recommendation tie-breakers, `ALL_NO_TRAVEL` / `INCOMPLETE_COVERAGE` / `MIXED_UNSAFE_AND_INCOMPLETE` messaging, OSRM multi-leg annotation alignment, waypoint fallback, `10/25/50` mile checkpoints, variable-speed segment ETAs, DST transitions, preceding-hour precipitation, 49 heatmap frames, and mocked HTTP error responses.

### Frontend Lint & Production Build

```bash
cd frontend
npm run lint
npm run build
```

---

## Deployment

- **Backend (Render)**: Configured via `render.yaml` and `backend/Procfile` running Gunicorn with `--workers 1 --threads 4` and `/api/health/` health check.
- **Frontend (Vercel)**: Configured via `frontend/vercel.json` (`npm run build`, output `dist`, SPA rewrite) with `VITE_API_BASE_URL` pointing to the deployed backend URL.

---

## Loom Walkthrough Guide & Deterministic Fixtures

### Suggested 5–10 Minute Demo Flow
1. **Introduction & Architecture**: Overview of the React 19 + Leaflet frontend and modular Django backend (`engine/` + `services/`).
2. **Live Scenario**: Enter `Chicago, IL` → `Minneapolis, MN`, `42,000 lb`, `25 mi` interval; show 3 distinct routes, segment risk coloring, checkpoint ETA popups, and recommendation banner.
3. **Checkpoint Sampling & ETA**: Switch between `10`, `25`, and `50` mile intervals and inspect segment-interpolated arrival times.
4. **Load & Weather Risk**: Explain strict `>30,000 lb` and `>40,000 lb` load adjustments and deterministic ranking order.
5. **0–48h Corridor Heatmap**: Drag the slider, play `requestAnimationFrame` animation at `1x/2x/4x`, and toggle `Combined Risk`, `Wind`, `Rain`, and `Snow` layers.
6. **Error Handling**: Demonstrate empty/identical inputs, invalid/nonexistent DST departure, and retry UX.
7. **Automated Tests & Limitations**: Show `manage.py test routing` (44 tests) and discuss OSRM car-profile vs commercial truck restriction caveats.

### Deterministic Severe & No-Travel Demo Fixtures (Simulated Data)
When live weather along a corridor is calm, `routing/tests/test_api.py` (`AnalyzeRoutesApiTests.test_analyze_routes_success_three_routes_and_49_heatmap_frames`) demonstrates deterministic mocked weather fixtures triggering `NO_TRAVEL` (`48 mph` wind + `>30,000 lb` load on Route 1) and `MODERATE` vs `LOW` ranking across 3 routes. Any simulated weather used for demo recordings must be clearly labeled as simulated fixture data.
