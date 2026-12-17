"""Unit tests for OSRM routing, geocoding, and HTTP client services."""

from unittest.mock import MagicMock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase

from routing.constants import METERS_PER_MILE
from routing.services.geocoding import GeocodedLocation, GeocodingError, geocode_location
from routing.services.http_client import ExternalServiceError, request_json
from routing.services.routing import RoutingError, _build_route_name, fetch_distinct_routes


def _make_osrm_route(
    coords_lon_lat: list[list[float]],
    seg_dists: list[float],
    seg_durs: list[float],
    summary: str = "I-80 E",
    *,
    legs: list[dict] | None = None,
) -> dict:
    if legs is None:
        legs = [
            {
                "summary": summary,
                "annotation": {
                    "distance": seg_dists,
                    "duration": seg_durs,
                },
            }
        ]
    return {
        "distance": sum(seg_dists),
        "duration": sum(seg_durs),
        "geometry": {
            "type": "LineString",
            "coordinates": coords_lon_lat,
        },
        "legs": legs,
    }


class RoutingServiceTests(SimpleTestCase):
    """Verify OSRM route fetching, deduplication, fallback, and alignment."""

    def setUp(self) -> None:
        cache.clear()
        self.origin = GeocodedLocation(
            query="Chicago, IL",
            display_name="Chicago, Illinois, United States",
            lat=41.8781,
            lon=-87.6298,
            timezone="America/Chicago",
        )
        self.destination = GeocodedLocation(
            query="Indianapolis, IN",
            display_name="Indianapolis, Indiana, United States",
            lat=39.7684,
            lon=-86.1581,
            timezone="America/Indiana/Indianapolis",
        )

    @patch("routing.services.routing.request_json")
    def test_three_distinct_routes_returned_from_primary(self, mock_req: MagicMock) -> None:
        r1 = _make_osrm_route(
            [[-87.63, 41.88], [-87.00, 41.00], [-86.16, 39.77]],
            [140000.0, 140000.0],
            [5000.0, 5000.0],
            summary="I-65 S",
        )
        r2 = _make_osrm_route(
            [[-87.63, 41.88], [-86.20, 41.40], [-86.16, 39.77]],
            [150000.0, 150000.0],
            [5500.0, 5500.0],
            summary="US-31 S",
        )
        r3 = _make_osrm_route(
            [[-87.63, 41.88], [-87.90, 40.20], [-86.16, 39.77]],
            [160000.0, 160000.0],
            [6000.0, 6000.0],
            summary="I-57 S / I-74 E",
        )
        mock_req.return_value = {"code": "Ok", "routes": [r1, r2, r3]}

        routes, warnings = fetch_distinct_routes(self.origin, self.destination)

        self.assertEqual(len(routes), 3)
        self.assertEqual([r.name for r in routes], ["I-65 S", "US-31 S", "I-57 S / I-74 E"])
        self.assertTrue(all(not r.is_fallback for r in routes))
        self.assertEqual(mock_req.call_count, 1)
        self.assertTrue(any("truck" in w.lower() for w in warnings))
        self.assertFalse(any("only" in w.lower() for w in warnings))

    @patch("routing.services.routing.request_json")
    def test_duplicate_routes_filtered_and_waypoint_fallback_fills_remaining(
        self, mock_req: MagicMock
    ) -> None:
        # Primary returns 2 nearly identical routes (separated by ~0.0002 deg)
        base_coords = [
            [-87.63 + i * 0.14, 41.88 - i * 0.21] for i in range(11)
        ]
        dup_coords = [[lon + 0.0002, lat + 0.0002] for lon, lat in base_coords]
        segs_d = [28000.0] * 10
        segs_t = [1000.0] * 10

        primary_resp = {
            "code": "Ok",
            "routes": [
                _make_osrm_route(base_coords, segs_d, segs_t, summary="I-65 S"),
                _make_osrm_route(dup_coords, segs_d, segs_t, summary="I-65 S Alt"),
            ],
        }

        # Fallback 1: excessive detour (> 1.65x of 280 km = 462 km) -> rejected
        excessive_route = _make_osrm_route(
            [[-87.63, 41.88], [-84.00, 41.00], [-86.16, 39.77]],
            [260000.0, 260000.0],
            [9000.0, 9000.0],
            summary="Excessive Detour",
        )
        # Fallback 2: valid distinct route
        valid_alt_1 = _make_osrm_route(
            [[-87.63, 41.88], [-86.00, 41.40], [-86.16, 39.77]],
            [160000.0, 160000.0],
            [5800.0, 5800.0],
            summary="East Corridor",
        )
        # Fallback 3: duplicate of primary -> rejected
        dup_fallback = _make_osrm_route(dup_coords, segs_d, segs_t, summary="Dup Fallback")
        # Fallback 4: valid distinct route
        valid_alt_2 = _make_osrm_route(
            [[-87.63, 41.88], [-88.10, 40.20], [-86.16, 39.77]],
            [170000.0, 170000.0],
            [6200.0, 6200.0],
            summary="West Corridor",
        )

        mock_req.side_effect = [
            primary_resp,
            {"code": "Ok", "routes": [excessive_route]},
            {"code": "Ok", "routes": [valid_alt_1]},
            {"code": "Ok", "routes": [dup_fallback]},
            {"code": "Ok", "routes": [valid_alt_2]},
        ]

        routes, warnings = fetch_distinct_routes(self.origin, self.destination)

        self.assertEqual(len(routes), 3)
        self.assertEqual([r.name for r in routes], ["I-65 S", "East Corridor", "West Corridor"])
        self.assertFalse(routes[0].is_fallback)
        self.assertTrue(routes[1].is_fallback)
        self.assertTrue(routes[2].is_fallback)
        self.assertEqual(len(warnings), 1)

    @patch("routing.services.routing.request_json")
    def test_fewer_than_three_distinct_routes_adds_warning(self, mock_req: MagicMock) -> None:
        r1 = _make_osrm_route(
            [[-87.63, 41.88], [-87.00, 41.00], [-86.16, 39.77]],
            [140000.0, 140000.0],
            [5000.0, 5000.0],
            summary="I-65 S",
        )
        mock_req.side_effect = [
            {"code": "Ok", "routes": [r1]},
            {"code": "NoRoute", "routes": []},
            {"code": "NoRoute", "routes": []},
            {"code": "NoRoute", "routes": []},
            {"code": "NoRoute", "routes": []},
        ]

        routes, warnings = fetch_distinct_routes(self.origin, self.destination)

        self.assertEqual(len(routes), 1)
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("1 distinct route" in w for w in warnings))

    @patch("routing.services.routing.request_json")
    def test_multileg_duplicate_junction_vertex_alignment(self, mock_req: MagicMock) -> None:
        # Primary returns 1 route; fallback returns a 2-leg route with duplicated junction
        r1 = _make_osrm_route(
            [[-87.63, 41.88], [-86.16, 39.77]],
            [280000.0],
            [10000.0],
            summary="Direct",
        )
        # Duplicated waypoint [-85.90, 41.20] appears twice in geometry, 4 annotations total
        leg0 = {
            "summary": "Leg A",
            "annotation": {"distance": [80000.0, 70000.0], "duration": [2800.0, 2500.0]},
        }
        leg1 = {
            "summary": "Leg B",
            "annotation": {"distance": [75000.0, 85000.0], "duration": [2600.0, 3000.0]},
        }
        wp_dup_coords = _make_osrm_route(
            [
                [-87.63, 41.88],
                [-86.80, 41.55],
                [-85.90, 41.20],
                [-85.90, 41.20],  # duplicated junction vertex
                [-86.00, 40.40],
                [-86.16, 39.77],
            ],
            [80000.0, 70000.0, 75000.0, 85000.0],
            [2800.0, 2500.0, 2600.0, 3000.0],
            legs=[leg0, leg1],
        )

        # Second fallback: duplicated junction vertex WITH a 0.0 annotation glitch
        leg0_zero = {
            "summary": "Leg C",
            "annotation": {
                "distance": [80000.0, 70000.0, 0.0],
                "duration": [2800.0, 2500.0, 0.0],
            },
        }
        leg1_zero = {
            "summary": "Leg D",
            "annotation": {"distance": [75000.0, 85000.0], "duration": [2600.0, 3000.0]},
        }
        wp_zero_glitch = _make_osrm_route(
            [
                [-87.63, 41.88],
                [-88.20, 41.10],
                [-88.30, 40.50],
                [-88.30, 40.50],
                [-87.20, 40.00],
                [-86.16, 39.77],
            ],
            [80000.0, 70000.0, 0.0, 75000.0, 85000.0],
            [2800.0, 2500.0, 0.0, 2600.0, 3000.0],
            legs=[leg0_zero, leg1_zero],
        )

        mock_req.side_effect = [
            {"code": "Ok", "routes": [r1]},
            {"code": "Ok", "routes": [wp_dup_coords]},
            {"code": "Ok", "routes": [wp_zero_glitch]},
        ]

        routes, _ = fetch_distinct_routes(self.origin, self.destination)

        self.assertEqual(len(routes), 3)
        for route in routes[1:]:
            self.assertEqual(len(route.coordinates) - 1, len(route.segment_distances_m))
            self.assertEqual(len(route.segment_distances_m), len(route.segment_durations_s))
            self.assertEqual(len(route.segment_distances_m), 4)
            self.assertAlmostEqual(
                route.distance_miles, route.distance_meters / METERS_PER_MILE
            )

    @patch("routing.services.routing.request_json")
    def test_osrm_failure_raises_routing_error(self, mock_req: MagicMock) -> None:
        mock_req.side_effect = ExternalServiceError("Connection timed out", status_code=504)
        with self.assertRaises(RoutingError) as ctx:
            fetch_distinct_routes(self.origin, self.destination)
        self.assertEqual(ctx.exception.status_code, 504)

    @patch("routing.services.routing.request_json")
    def test_osrm_no_route_raises_400_routing_error(self, mock_req: MagicMock) -> None:
        mock_req.return_value = {"code": "NoRoute", "routes": []}
        with self.assertRaises(RoutingError) as ctx:
            fetch_distinct_routes(self.origin, self.destination)
        self.assertEqual(ctx.exception.code, "NO_ROUTE")
        self.assertEqual(ctx.exception.status_code, 400)


class GeocodingAndHttpClientTests(SimpleTestCase):
    """Verify geocoding city/state parsing, Nominatim fallback, and HTTP retries."""

    def setUp(self) -> None:
        cache.clear()

    @patch("routing.services.geocoding.request_json")
    def test_chicago_il_splitting_and_timezone_resolution(self, mock_req: MagicMock) -> None:
        mock_req.side_effect = [
            {},  # "Chicago, IL" literal yields empty
            {
                "results": [
                    {
                        "name": "Chicago",
                        "admin1": "Illinois",
                        "country": "United States",
                        "country_code": "US",
                        "latitude": 41.85003,
                        "longitude": -87.65005,
                        "timezone": "America/Chicago",
                    }
                ]
            },
        ]

        loc = geocode_location("Chicago, IL")
        self.assertAlmostEqual(loc.lat, 41.85003)
        self.assertAlmostEqual(loc.lon, -87.65005)
        self.assertEqual(loc.timezone, "America/Chicago")
        self.assertIn("Illinois", loc.display_name)

        # Second call served from cache
        loc_cached = geocode_location("Chicago, IL")
        self.assertEqual(loc_cached, loc)
        self.assertEqual(mock_req.call_count, 2)

    @patch("routing.services.geocoding.request_json")
    def test_coordinate_string_resolves_timezone(self, mock_req: MagicMock) -> None:
        mock_req.return_value = {"timezone": "America/Denver"}
        loc = geocode_location("39.7392, -104.9903")
        self.assertAlmostEqual(loc.lat, 39.7392)
        self.assertAlmostEqual(loc.lon, -104.9903)
        self.assertEqual(loc.timezone, "America/Denver")

    @patch("routing.services.geocoding.request_json")
    def test_nominatim_fallback_when_open_meteo_empty(self, mock_req: MagicMock) -> None:
        mock_req.side_effect = [
            {},  # Open-Meteo primary
            {},  # Open-Meteo split
            [{"lat": "41.8818", "lon": "-87.6231", "display_name": "Willis Tower, Chicago, IL"}],
            {"timezone": "America/Chicago"},
        ]
        loc = geocode_location("233 S Wacker Dr, Chicago, IL")
        self.assertEqual(loc.timezone, "America/Chicago")
        self.assertIn("Willis Tower", loc.display_name)

    @patch("routing.services.geocoding.request_json")
    def test_provider_error_maps_to_502_geocoding_error(self, mock_req: MagicMock) -> None:
        mock_req.side_effect = ExternalServiceError("Upstream failure", status_code=502)
        with self.assertRaises(GeocodingError) as ctx:
            geocode_location("Dallas, TX")
        self.assertEqual(ctx.exception.code, "PROVIDER_ERROR")
        self.assertEqual(ctx.exception.status_code, 502)

    @patch("routing.services.http_client.time.sleep")
    @patch("routing.services.http_client._session.request")
    def test_http_client_retries_503_then_succeeds(
        self, mock_session_req: MagicMock, mock_sleep: MagicMock
    ) -> None:
        bad_resp = MagicMock(status_code=503)
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {"ok": True}
        mock_session_req.side_effect = [bad_resp, ok_resp]

        result = request_json("GET", "https://example.com/api", max_retries=2)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(mock_sleep.call_count, 1)

    @patch("routing.services.http_client.time.sleep")
    @patch("routing.services.http_client._session.request")
    def test_http_client_timeout_raises_external_service_error(
        self, mock_session_req: MagicMock, mock_sleep: MagicMock
    ) -> None:
        mock_session_req.side_effect = requests.Timeout("timed out")
        with self.assertRaises(ExternalServiceError) as ctx:
            request_json("GET", "https://example.com/api", max_retries=1)
        self.assertEqual(ctx.exception.status_code, 504)
        self.assertEqual(mock_session_req.call_count, 2)


class RouteNameTests(SimpleTestCase):
    def test_osrm_summary_is_split_deduplicated_and_signage_formatted(self) -> None:
        legs = [{"summary": "I 90; I 94, I 94"}]
        self.assertEqual(_build_route_name(legs, "Route A"), "I-90 / I-94")

    def test_empty_summary_uses_fallback(self) -> None:
        self.assertEqual(_build_route_name([{"summary": ""}], "Route A"), "Route A")
