"""Unit tests for route checkpoint sampling and segment-based ETA interpolation."""

from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing.constants import METERS_PER_MILE
from routing.services.checkpoints import haversine_miles, sample_route_checkpoints
from routing.services.routing import RouteOption


def _build_route(
    coords: list[list[float]],
    seg_miles: list[float],
    seg_secs: list[float],
    *,
    summary_dist_scale: float = 1.0,
    summary_dur_scale: float = 1.0,
) -> RouteOption:
    seg_dists_m = [m * METERS_PER_MILE for m in seg_miles]
    dist_m = sum(seg_dists_m) * summary_dist_scale
    dur_s = sum(seg_secs) * summary_dur_scale
    return RouteOption(
        route_id="route-1",
        name="Test Corridor",
        coordinates=coords,
        distance_meters=dist_m,
        distance_miles=dist_m / METERS_PER_MILE,
        duration_seconds=dur_s,
        segment_distances_m=seg_dists_m,
        segment_durations_s=seg_secs,
    )


class CheckpointSamplingTests(SimpleTestCase):
    """Verify milepost intervals, destination inclusion, rescaling, and variable-speed ETAs."""

    def setUp(self) -> None:
        self.departure = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)

    def test_113_mile_route_at_25_mile_interval_includes_destination(self) -> None:
        route = _build_route(
            [[40.0, -88.0], [40.5, -87.5], [41.0, -87.0]],
            [50.0, 63.0],
            [3600.0, 3600.0],
        )

        checkpoints = sample_route_checkpoints(route, 25, self.departure)

        self.assertEqual([c["mile"] for c in checkpoints], [0.0, 25.0, 50.0, 75.0, 100.0, 113.0])
        self.assertEqual([c["index"] for c in checkpoints], [0, 1, 2, 3, 4, 5])
        self.assertEqual(checkpoints[0]["eta_utc"], self.departure)
        self.assertEqual(
            checkpoints[-1]["eta_utc"],
            self.departure + timedelta(seconds=7200.0),
        )

    def test_10_25_50_mile_intervals_without_duplicate_exact_multiple(self) -> None:
        route = _build_route(
            [[40.0, -88.0], [41.0, -87.0]],
            [100.0],
            [6000.0],
        )

        cases = [
            (10, [float(m) for m in range(0, 101, 10)]),
            (25, [0.0, 25.0, 50.0, 75.0, 100.0]),
            (50, [0.0, 50.0, 100.0]),
        ]
        for interval, expected_miles in cases:
            with self.subTest(interval=interval):
                cps = sample_route_checkpoints(route, interval, self.departure)
                self.assertEqual([c["mile"] for c in cps], expected_miles)

    def test_variable_speed_segment_eta_interpolation_differs_from_constant_speed(self) -> None:
        # Segment 0: 50 miles at 25 mph -> 7200s (slow urban/mountain pass)
        # Segment 1: 50 miles at 100 mph -> 1800s (fast open highway)
        # Total: 100 miles in 9000s (constant average speed would say 2250s at mile 25, 4500s at mile 50)
        route = _build_route(
            [[40.0, -90.0], [40.0, -89.0], [40.0, -88.0]],
            [50.0, 50.0],
            [7200.0, 1800.0],
        )

        cps = sample_route_checkpoints(route, 25, self.departure)

        # Mile 25: halfway through slow segment -> 3600s (NOT constant-speed 2250s)
        self.assertAlmostEqual(cps[1]["elapsed_seconds"], 3600.0)
        self.assertNotAlmostEqual(cps[1]["elapsed_seconds"], 2250.0)
        self.assertAlmostEqual(cps[1]["lon"], -89.5)

        # Mile 50: end of slow segment -> 7200s (NOT constant-speed 4500s)
        self.assertAlmostEqual(cps[2]["elapsed_seconds"], 7200.0)
        self.assertNotAlmostEqual(cps[2]["elapsed_seconds"], 4500.0)
        self.assertAlmostEqual(cps[2]["lon"], -89.0)

        # Mile 75: halfway through fast segment -> 7200 + 900 = 8100s
        self.assertAlmostEqual(cps[3]["elapsed_seconds"], 8100.0)
        self.assertAlmostEqual(cps[3]["lon"], -88.5)

        # Mile 100: destination -> 9000s
        self.assertAlmostEqual(cps[4]["elapsed_seconds"], 9000.0)

    def test_rescaling_aligns_checkpoints_with_route_summary(self) -> None:
        # Segment sums are 90 mi and 5400s, while route summary is 100 mi and 6000s
        route = _build_route(
            [[40.0, -89.0], [40.5, -88.5], [41.0, -88.0]],
            [45.0, 45.0],
            [2700.0, 2700.0],
            summary_dist_scale=100.0 / 90.0,
            summary_dur_scale=6000.0 / 5400.0,
        )

        cps = sample_route_checkpoints(route, 50, self.departure)
        self.assertEqual([round(c["mile"], 4) for c in cps], [0.0, 50.0, 100.0])
        self.assertAlmostEqual(cps[1]["elapsed_seconds"], 3000.0)
        self.assertAlmostEqual(cps[2]["elapsed_seconds"], 6000.0)

    def test_haversine_miles_reasonable_accuracy(self) -> None:
        # Chicago (41.8781, -87.6298) to Milwaukee (43.0389, -87.9065) ~ 81.5 miles
        dist = haversine_miles(41.8781, -87.6298, 43.0389, -87.9065)
        self.assertGreater(dist, 80.0)
        self.assertLess(dist, 84.0)
