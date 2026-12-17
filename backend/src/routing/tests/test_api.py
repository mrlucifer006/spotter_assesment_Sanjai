"""End-to-end API integration tests for health, route analysis, validation, DST, forecast horizon, and provider errors."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import Client, SimpleTestCase

from routing.constants import METERS_PER_MILE, SLIDER_HOURS
from routing.services.heatmap import HEATMAP_LABEL
from routing.services.geocoding import GeocodedLocation, GeocodingError
from routing.services.routing import RouteOption, RoutingError
from routing.services.weather import HourlyWeatherGrid, WeatherError


def _make_route(
    route_id: str,
    name: str,
    coords: list[list[float]],
    distance_miles: float,
    duration_seconds: float,
) -> RouteOption:
    n_segs = len(coords) - 1
    total_meters = distance_miles * METERS_PER_MILE
    return RouteOption(
        route_id=route_id,
        name=name,
        coordinates=coords,
        distance_meters=total_meters,
        distance_miles=distance_miles,
        duration_seconds=duration_seconds,
        segment_distances_m=[total_meters / n_segs] * n_segs,
        segment_durations_s=[duration_seconds / n_segs] * n_segs,
        is_fallback=False,
    )


def _future_iso_local(hours_ahead: int = 2) -> str:
    dt = (datetime.now(timezone.utc) + timedelta(hours=hours_ahead)).replace(
        minute=0, second=0, microsecond=0
    )
    return dt.strftime("%Y-%m-%dT%H:%M")


def _build_grid(
    start_utc: datetime,
    end_utc: datetime,
) -> HourlyWeatherGrid:
    return HourlyWeatherGrid(
        coords=[],
        timestamps_utc=[start_utc],
        wind_mph=[],
        rain_in_hr=[],
        snow_in_hr=[],
        forecast_start_utc=start_utc,
        forecast_end_utc=end_utc,
    )


class HealthEndpointTests(SimpleTestCase):
    """Tests for GET /api/health/."""

    def setUp(self):
        self.client = Client()

    def test_health_returns_ok(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_health_rejects_post(self):
        response = self.client.post("/api/health/")
        self.assertEqual(response.status_code, 405)

    @patch("routing.views.suggest_locations")
    def test_suggest_locations_returns_suggestions(self, mock_suggest):
        mock_suggest.return_value = [
            {
                "label": "Chicago, Illinois, United States",
                "city": "Chicago",
                "state": "Illinois",
                "country": "United States",
                "country_code": "US",
                "lat": 41.85,
                "lon": -87.65,
                "timezone": "America/Chicago",
            }
        ]
        response = self.client.get("/api/locations/suggest/?q=Chicago")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["suggestions"]), 1)
        mock_suggest.assert_called_once_with("Chicago", limit=8)


class AnalyzeRoutesApiTests(SimpleTestCase):
    """End-to-end Django Client tests for POST /api/routes/analyze/."""

    def setUp(self):
        self.client = Client()
        self.chicago = GeocodedLocation(
            query="Chicago, IL",
            display_name="Chicago, Illinois, United States",
            lat=41.8781,
            lon=-87.6298,
            timezone="America/Chicago",
        )
        self.indianapolis = GeocodedLocation(
            query="Indianapolis, IN",
            display_name="Indianapolis, Indiana, United States",
            lat=39.7684,
            lon=-86.1581,
            timezone="America/Indiana/Indianapolis",
        )
        self.routes = [
            _make_route(
                "route_1",
                "I-65 S (Fastest)",
                [[41.8781, -87.6298], [41.10, -87.10], [40.40, -86.60], [39.7684, -86.1581]],
                distance_miles=180.0,
                duration_seconds=10800.0,
            ),
            _make_route(
                "route_2",
                "US-41 S / I-74 E",
                [[41.8781, -87.6298], [40.90, -87.45], [40.10, -86.85], [39.7684, -86.1581]],
                distance_miles=195.0,
                duration_seconds=12000.0,
            ),
            _make_route(
                "route_3",
                "I-94 E / I-69 S",
                [[41.8781, -87.6298], [41.65, -86.25], [40.70, -85.90], [39.7684, -86.1581]],
                distance_miles=215.0,
                duration_seconds=13800.0,
            ),
        ]

    def _post_analyze(self, payload: dict):
        return self.client.post(
            "/api/routes/analyze/",
            data=payload,
            content_type="application/json",
        )

    @patch("routing.services.heatmap.lookup_weather_at_time")
    @patch("routing.services.analysis.lookup_weather_at_time")
    @patch("routing.services.analysis.fetch_weather_for_points")
    @patch("routing.services.analysis.fetch_distinct_routes")
    @patch("routing.services.analysis.geocode_location")
    def test_analyze_routes_success_three_routes_and_49_heatmap_frames(
        self,
        mock_geocode,
        mock_fetch_routes,
        mock_fetch_weather,
        mock_analysis_lookup,
        mock_heatmap_lookup,
    ):
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        mock_fetch_routes.return_value = (
            self.routes,
            ["Route geometry uses standard OSRM driving profiles."],
        )

        now_utc = datetime.now(timezone.utc)
        grid = _build_grid(now_utc - timedelta(hours=2), now_utc + timedelta(days=7))
        mock_fetch_weather.return_value = grid

        def weather_lookup(g, lat, lon, target_utc):
            # Route 1 passes near (41.10, -87.10) -> 48 mph wind (NO_TRAVEL when load > 30,000 lb)
            if abs(lat - 41.10) < 0.35 and abs(lon - (-87.10)) < 0.35:
                return {
                    "available": True,
                    "wind_speed_mph": 48.0,
                    "rain_in_hr": 0.0,
                    "snow_in_hr": 0.0,
                    "matched_time_utc": target_utc.isoformat(),
                }
            # Route 3 corridor has moderate wind (28 mph)
            if lon > -86.30 and lat > 40.50:
                return {
                    "available": True,
                    "wind_speed_mph": 28.0,
                    "rain_in_hr": 0.05,
                    "snow_in_hr": 0.0,
                    "matched_time_utc": target_utc.isoformat(),
                }
            # Route 2 has calm weather
            return {
                "available": True,
                "wind_speed_mph": 10.0,
                "rain_in_hr": 0.02,
                "snow_in_hr": 0.0,
                "matched_time_utc": target_utc.isoformat(),
            }

        mock_analysis_lookup.side_effect = weather_lookup
        mock_heatmap_lookup.side_effect = weather_lookup

        response = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": _future_iso_local(2),
                "load_weight": 35000,
                "interval_miles": 50,
            }
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["origin"]["display_name"], self.chicago.display_name)
        self.assertEqual(data["destination"]["display_name"], self.indianapolis.display_name)
        self.assertEqual(data["departure"]["origin_timezone"], "America/Chicago")

        self.assertEqual(len(data["routes"]), 3)
        self.assertEqual(data["recommendation"]["status"], "RECOMMENDED")
        self.assertEqual(data["recommendation"]["recommended_route_id"], "route_2")

        routes_by_id = {r["route_id"]: r for r in data["routes"]}
        self.assertTrue(routes_by_id["route_1"]["has_no_travel"])
        self.assertFalse(routes_by_id["route_1"]["eligible"])
        self.assertTrue(routes_by_id["route_2"]["recommended"])
        self.assertFalse(routes_by_id["route_2"]["has_no_travel"])

        for route_data in data["routes"]:
            self.assertGreaterEqual(len(route_data["checkpoints"]), 2)
            self.assertEqual(len(route_data["segments"]), len(route_data["checkpoints"]) - 1)
            for cp in route_data["checkpoints"]:
                self.assertIn("eta_utc", cp)
                self.assertIn("eta_origin", cp)
                self.assertIn("weather", cp)
                self.assertIn("risk", cp)
            for seg in route_data["segments"]:
                self.assertIn("coordinates", seg)
                self.assertIn("risk_level", seg)
                self.assertIn("risk_score", seg)

        heatmap = data["heatmap"]
        self.assertEqual(heatmap["label"], HEATMAP_LABEL)
        self.assertEqual(len(heatmap["frames"]), SLIDER_HOURS)
        self.assertEqual(heatmap["available_hours"], SLIDER_HOURS)
        self.assertEqual(heatmap["frames"][0]["hour"], 0)
        self.assertEqual(heatmap["frames"][48]["hour"], 48)
        self.assertTrue(all(f["available"] for f in heatmap["frames"]))
        self.assertEqual(mock_fetch_weather.call_count, 1)

    def test_validation_errors(self):
        bad_json = self.client.post(
            "/api/routes/analyze/",
            data="{not-json",
            content_type="application/json",
        )
        self.assertEqual(bad_json.status_code, 400)

        valid_dep = _future_iso_local(2)
        past_dep = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()

        invalid_cases = [
            {"origin": "", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": 20000},
            {"origin": "Chicago, IL", "destination": "   ", "departure_time": valid_dep, "load_weight": 20000},
            {"origin": "Chicago, IL", "destination": "  chicago,   il ", "departure_time": valid_dep, "load_weight": 20000},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": "", "load_weight": 20000},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": "invalid-date", "load_weight": 20000},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": -1},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": 200001},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": True},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": 20000, "interval_miles": 15},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": valid_dep, "load_weight": 20000, "interval_miles": True},
            {"origin": "Chicago, IL", "destination": "Indianapolis, IN", "departure_time": past_dep, "load_weight": 20000},
        ]

        for payload in invalid_cases:
            with self.subTest(payload=payload):
                resp = self._post_analyze(payload)
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.json()["code"], "VALIDATION_ERROR")

    @patch("routing.services.analysis.geocode_location")
    def test_identical_resolved_coordinates_rejected(self, mock_geocode):
        mock_geocode.side_effect = [
            self.chicago,
            GeocodedLocation(
                query="Downtown Chicago",
                display_name="Downtown Chicago, IL",
                lat=41.8782,
                lon=-87.6299,
                timezone="America/Chicago",
            ),
        ]
        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Downtown Chicago",
                "departure_time": _future_iso_local(2),
                "load_weight": 25000,
            }
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["code"], "VALIDATION_ERROR")
        self.assertEqual(resp.json()["field"], "destination")

    @patch("routing.services.analysis.geocode_location")
    def test_past_naive_departure_rejected_after_timezone_resolution(self, mock_geocode):
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        past_naive = (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M")
        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": past_naive,
                "load_weight": 25000,
            }
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["code"], "VALIDATION_ERROR")
        self.assertEqual(resp.json()["field"], "departure_time")

    @patch("routing.services.analysis.geocode_location")
    @patch("routing.validators.datetime")
    def test_nonexistent_spring_forward_dst_rejected(self, mock_datetime, mock_geocode):
        mock_datetime.fromisoformat = datetime.fromisoformat
        mock_datetime.now.return_value = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
        mock_geocode.side_effect = [self.chicago, self.indianapolis]

        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": "2026-03-08T02:30",
                "load_weight": 25000,
            }
        )
        self.assertEqual(resp.status_code, 400)
        body = resp.json()
        self.assertEqual(body["field"], "departure_time")
        self.assertIn("Daylight Saving Time", body["error"])

    @patch("routing.services.heatmap.lookup_weather_at_time")
    @patch("routing.services.analysis.lookup_weather_at_time")
    @patch("routing.services.analysis.fetch_weather_for_points")
    @patch("routing.services.analysis.fetch_distinct_routes")
    @patch("routing.services.analysis.geocode_location")
    @patch("routing.validators.datetime")
    def test_ambiguous_fall_back_dst_uses_fold_zero_with_warning(
        self,
        mock_datetime,
        mock_geocode,
        mock_fetch_routes,
        mock_fetch_weather,
        mock_analysis_lookup,
        mock_heatmap_lookup,
    ):
        mock_datetime.fromisoformat = datetime.fromisoformat
        mock_datetime.now.return_value = datetime(2026, 10, 25, 12, 0, tzinfo=timezone.utc)
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        mock_fetch_routes.return_value = ([self.routes[0]], [])

        forecast_start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
        forecast_end = forecast_start + timedelta(days=7)
        mock_fetch_weather.return_value = _build_grid(forecast_start, forecast_end)

        calm = {
            "available": True,
            "wind_speed_mph": 8.0,
            "rain_in_hr": 0.0,
            "snow_in_hr": 0.0,
            "matched_time_utc": "2026-11-01T06:30:00Z",
        }
        mock_analysis_lookup.return_value = calm
        mock_heatmap_lookup.return_value = calm

        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": "2026-11-01T01:30",
                "load_weight": 20000,
            }
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # 01:30 CDT (fold=0) = 06:30 UTC
        self.assertEqual(data["departure"]["utc"], "2026-11-01T06:30:00Z")
        self.assertTrue(any("ambiguous" in w.lower() for w in data["warnings"]))

    @patch("routing.services.heatmap.lookup_weather_at_time")
    @patch("routing.services.analysis.lookup_weather_at_time")
    @patch("routing.services.analysis.fetch_weather_for_points")
    @patch("routing.services.analysis.fetch_distinct_routes")
    @patch("routing.services.analysis.geocode_location")
    def test_partial_forecast_horizon_marks_unavailable_hours_and_unknown_segments(
        self,
        mock_geocode,
        mock_fetch_routes,
        mock_fetch_weather,
        mock_analysis_lookup,
        mock_heatmap_lookup,
    ):
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        # Long 30-hour route so final checkpoints exceed forecast_end (+24h)
        long_route = _make_route(
            "route_long",
            "Long Corridor",
            [[41.8781, -87.6298], [40.80, -86.90], [39.7684, -86.1581]],
            distance_miles=200.0,
            duration_seconds=30 * 3600.0,
        )
        mock_fetch_routes.return_value = ([long_route], [])

        dep_str = _future_iso_local(2)
        dep_naive = datetime.fromisoformat(dep_str)
        from zoneinfo import ZoneInfo

        dep_utc = dep_naive.replace(tzinfo=ZoneInfo("America/Chicago")).astimezone(timezone.utc)
        grid = _build_grid(dep_utc - timedelta(hours=1), dep_utc + timedelta(hours=24))
        mock_fetch_weather.return_value = grid

        calm = {
            "available": True,
            "wind_speed_mph": 12.0,
            "rain_in_hr": 0.0,
            "snow_in_hr": 0.0,
            "matched_time_utc": dep_utc.isoformat(),
        }
        mock_analysis_lookup.return_value = calm
        mock_heatmap_lookup.return_value = calm

        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": dep_str,
                "load_weight": 20000,
                "interval_miles": 50,
            }
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        heatmap = data["heatmap"]
        self.assertEqual(len(heatmap["frames"]), SLIDER_HOURS)
        self.assertEqual(heatmap["available_hours"], 25)
        for frame in heatmap["frames"][:25]:
            self.assertTrue(frame["available"])
            self.assertTrue(all(v is not None for v in frame["combined"]))
        for frame in heatmap["frames"][25:]:
            self.assertFalse(frame["available"])
            self.assertTrue(all(v is None for v in frame["combined"]))
            self.assertTrue(all(v is None for v in frame["wind"]))
            self.assertTrue(all(v is None for v in frame["rain"]))
            self.assertTrue(all(v is None for v in frame["snow"]))

        route_data = data["routes"][0]
        self.assertTrue(route_data["has_incomplete_coverage"])
        self.assertIsNone(route_data["average_risk"])
        self.assertEqual(route_data["checkpoints"][-1]["risk"]["risk_level"], "UNKNOWN")
        self.assertEqual(route_data["segments"][-1]["risk_level"], "UNKNOWN")
        self.assertEqual(data["recommendation"]["status"], "INCOMPLETE_COVERAGE")
        self.assertTrue(any("25 of 49 hours" in w for w in data["warnings"]))

    @patch("routing.services.analysis.fetch_weather_for_points")
    @patch("routing.services.analysis.fetch_distinct_routes")
    @patch("routing.services.analysis.geocode_location")
    def test_external_provider_failures_return_graceful_http_errors(
        self,
        mock_geocode,
        mock_fetch_routes,
        mock_fetch_weather,
    ):
        payload = {
            "origin": "Chicago, IL",
            "destination": "Indianapolis, IN",
            "departure_time": _future_iso_local(2),
            "load_weight": 25000,
        }

        # 1. Geocoding not found -> 404
        mock_geocode.side_effect = GeocodingError("Location not found", code="NOT_FOUND", status_code=404)
        res_404 = self._post_analyze(payload)
        self.assertEqual(res_404.status_code, 404)
        self.assertNotIn("routes", res_404.json())

        # 2. Geocoding provider failure -> 502
        mock_geocode.side_effect = GeocodingError("Geocoder unreachable", code="PROVIDER_ERROR", status_code=502)
        res_502 = self._post_analyze(payload)
        self.assertEqual(res_502.status_code, 502)
        self.assertEqual(res_502.json()["code"], "PROVIDER_ERROR")

        # 3. Routing provider failure -> 503
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        mock_fetch_routes.side_effect = RoutingError("OSRM service unavailable", code="PROVIDER_ERROR", status_code=503)
        res_503 = self._post_analyze(payload)
        self.assertEqual(res_503.status_code, 503)
        self.assertNotIn("routes", res_503.json())

        # 4. Weather provider timeout -> 504
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        mock_fetch_routes.side_effect = None
        mock_fetch_routes.return_value = ([self.routes[0]], [])
        mock_fetch_weather.side_effect = WeatherError("Weather upstream timed out", status_code=504)
        res_504 = self._post_analyze(payload)
        self.assertEqual(res_504.status_code, 504)
        self.assertEqual(res_504.json()["code"], "WEATHER_ERROR")
        self.assertNotIn("routes", res_504.json())

    @patch("routing.services.analysis.fetch_weather_for_points")
    @patch("routing.services.analysis.fetch_distinct_routes")
    @patch("routing.services.analysis.geocode_location")
    def test_end_to_end_with_real_weather_grid_lookup(
        self,
        mock_geocode,
        mock_fetch_routes,
        mock_fetch_weather,
    ):
        mock_geocode.side_effect = [self.chicago, self.indianapolis]
        mock_fetch_routes.return_value = ([self.routes[0]], [])

        dep_str = _future_iso_local(2)
        from zoneinfo import ZoneInfo

        dep_utc = (
            datetime.fromisoformat(dep_str)
            .replace(tzinfo=ZoneInfo("America/Chicago"))
            .astimezone(timezone.utc)
        )
        timestamps = [dep_utc + timedelta(hours=h) for h in range(SLIDER_HOURS + 6)]

        def build_real_grid(points):
            rounded_coords = [
                (round(float(lat), 3) + 0.0, round(float(lon), 3) + 0.0)
                for lat, lon in points
            ]
            n_pts = len(rounded_coords)
            n_hrs = len(timestamps)
            return HourlyWeatherGrid(
                coords=rounded_coords,
                timestamps_utc=timestamps,
                wind_mph=[[15.0] * n_hrs for _ in range(n_pts)],
                rain_in_hr=[[0.0] * n_hrs for _ in range(n_pts)],
                snow_in_hr=[[0.0] * n_hrs for _ in range(n_pts)],
                forecast_start_utc=timestamps[0],
                forecast_end_utc=timestamps[-1],
            )

        mock_fetch_weather.side_effect = build_real_grid

        resp = self._post_analyze(
            {
                "origin": "Chicago, IL",
                "destination": "Indianapolis, IN",
                "departure_time": dep_str,
                "load_weight": 25000,
                "interval_miles": 50,
            }
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["recommendation"]["status"], "RECOMMENDED")
        self.assertEqual(data["heatmap"]["available_hours"], SLIDER_HOURS)
        self.assertEqual(len(data["heatmap"]["frames"]), SLIDER_HOURS)
        self.assertTrue(all(f["available"] for f in data["heatmap"]["frames"]))
        self.assertTrue(
            all(v is not None for v in data["heatmap"]["frames"][0]["combined"])
        )
