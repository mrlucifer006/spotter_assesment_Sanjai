"""Unit tests for Open-Meteo weather fetching, deduplication, and lookup semantics."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase

from routing.constants import WEATHER_BATCH_SIZE
from routing.services.http_client import ExternalServiceError
from routing.services.weather import (
    WeatherError,
    fetch_weather_for_points,
    lookup_weather_at_time,
)


def _open_meteo_entry(
    times: list[str],
    wind: list[float | None],
    rain: list[float | None],
    snow: list[float | None],
    *,
    wind_unit: str = "mp/h",
    rain_unit: str = "inch",
    snow_unit: str = "inch",
) -> dict:
    return {
        "hourly_units": {
            "time": "iso8601",
            "wind_speed_10m": wind_unit,
            "rain": rain_unit,
            "snowfall": snow_unit,
        },
        "hourly": {
            "time": times,
            "wind_speed_10m": wind,
            "rain": rain,
            "snowfall": snow,
        },
    }


class WeatherServiceTests(SimpleTestCase):
    """Verify single/batch Open-Meteo parsing, unit validation, and lookup rules."""

    def setUp(self) -> None:
        cache.clear()
        self.times = [
            "2026-12-15T12:00",
            "2026-12-15T13:00",
            "2026-12-15T14:00",
        ]

    @patch("routing.services.weather.request_json")
    def test_single_location_dict_response_and_cache(self, mock_req: MagicMock) -> None:
        mock_req.return_value = _open_meteo_entry(
            self.times,
            [12.0, 28.0, 42.0],
            [0.0, 0.15, 0.40],
            [0.0, 0.0, 0.8],
            wind_unit="mph",
        )

        grid = fetch_weather_for_points([(41.87811, -87.62988)])
        self.assertEqual(grid.coords, [(41.88, -87.63)])
        self.assertEqual(grid.forecast_start_utc, datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(grid.forecast_end_utc, datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc))
        self.assertEqual(mock_req.call_count, 1)

        # Cache hit on rounded coordinate batch
        grid_cached = fetch_weather_for_points([(41.87822, -87.62977)])
        self.assertEqual(grid_cached.wind_mph, grid.wind_mph)
        self.assertEqual(mock_req.call_count, 1)

    @patch("routing.services.weather.request_json")
    def test_batch_list_response_and_coordinate_deduplication(
        self, mock_req: MagicMock
    ) -> None:
        # Three input points, two of which round to (41.878, -87.630)
        pts = [
            (41.8781, -87.6298),
            (41.8784, -87.6302),  # deduplicated with first
            (39.7684, -86.1581),
        ]
        mock_req.return_value = [
            _open_meteo_entry(self.times, [10.0, 15.0, 20.0], [0.0, 0.0, 0.1], [0.0, 0.0, 0.0]),
            _open_meteo_entry(self.times, [30.0, 35.0, 40.0], [0.2, 0.3, 0.4], [0.0, 0.5, 1.0]),
        ]

        grid = fetch_weather_for_points(pts)
        self.assertEqual(len(grid.coords), 2)
        self.assertEqual(grid.coords, [(41.88, -87.63), (39.77, -86.16)])

        params = mock_req.call_args.kwargs["params"]
        self.assertEqual(params["latitude"], "41.88,39.77")
        self.assertEqual(params["longitude"], "-87.63,-86.16")

    @patch("routing.services.weather.request_json")
    def test_multi_chunk_batching_exceeding_batch_size(self, mock_req: MagicMock) -> None:
        total_pts = WEATHER_BATCH_SIZE + 2
        pts = [(40.0 + i * 0.01, -88.0) for i in range(total_pts)]

        chunk1 = [
            _open_meteo_entry(self.times, [10.0, 10.0, 10.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
            for _ in range(WEATHER_BATCH_SIZE)
        ]
        chunk2 = [
            _open_meteo_entry(self.times, [20.0, 20.0, 20.0], [0.1, 0.1, 0.1], [0.0, 0.0, 0.0])
            for _ in range(2)
        ]
        mock_req.side_effect = [chunk1, chunk2]

        grid = fetch_weather_for_points(pts)
        self.assertEqual(mock_req.call_count, 2)
        self.assertEqual(len(grid.coords), total_pts)
        self.assertEqual(grid.wind_mph[-1], [20.0, 20.0, 20.0])

    @patch("routing.services.weather.request_json")
    def test_unit_validation_rejects_non_imperial_units(self, mock_req: MagicMock) -> None:
        bad_cases = [
            {"wind_unit": "km/h", "rain_unit": "inch", "snow_unit": "inch"},
            {"wind_unit": "mp/h", "rain_unit": "mm", "snow_unit": "inch"},
            {"wind_unit": "mp/h", "rain_unit": "inch", "snow_unit": "cm"},
        ]
        for idx, kwargs in enumerate(bad_cases):
            with self.subTest(**kwargs):
                cache.clear()
                mock_req.return_value = _open_meteo_entry(
                    self.times,
                    [10.0, 10.0, 10.0],
                    [0.0, 0.0, 0.0],
                    [0.0, 0.0, 0.0],
                    **kwargs,
                )
                with self.assertRaises(WeatherError):
                    fetch_weather_for_points([(41.0 + idx * 0.1, -87.0)])

    @patch("routing.services.weather.request_json")
    def test_preceding_hour_precipitation_semantics(self, mock_req: MagicMock) -> None:
        # 12:00 -> wind=10, rain=0.00, snow=0.0
        # 13:00 -> wind=20, rain=0.30 (rain during 12:00..13:00), snow=1.2 (snow during 12:00..13:00)
        # 14:00 -> wind=30, rain=0.60, snow=2.4
        mock_req.return_value = _open_meteo_entry(
            self.times,
            [10.0, 20.0, 30.0],
            [0.0, 0.30, 0.60],
            [0.0, 1.2, 2.4],
        )
        grid = fetch_weather_for_points([(41.878, -87.630)])

        # Exact top of hour 12:00 -> uses 12:00 for both wind and precip
        exact = lookup_weather_at_time(
            grid, 41.878, -87.630, datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        )
        self.assertTrue(exact["available"])
        self.assertEqual(exact["wind_speed_mph"], 10.0)
        self.assertEqual(exact["rain_in_hr"], 0.0)
        self.assertEqual(exact["snow_in_hr"], 0.0)

        # 12:20 -> wind uses 12:00 (floor/nearest), rain & snow use 13:00 (end of 12:00-13:00 hour)
        mid_early = lookup_weather_at_time(
            grid, 41.878, -87.630, datetime(2026, 12, 15, 12, 20, tzinfo=timezone.utc)
        )
        self.assertTrue(mid_early["available"])
        self.assertEqual(mid_early["wind_speed_mph"], 10.0)
        self.assertEqual(mid_early["rain_in_hr"], 0.30)
        self.assertEqual(mid_early["snow_in_hr"], 1.2)
        self.assertEqual(mid_early["matched_time_utc"], "2026-12-15T12:00:00+00:00")

        # 13:45 -> wind uses 14:00 (nearest), rain & snow use 14:00 (end of 13:00-14:00 hour)
        mid_late = lookup_weather_at_time(
            grid, 41.878, -87.630, datetime(2026, 12, 15, 13, 45, tzinfo=timezone.utc)
        )
        self.assertTrue(mid_late["available"])
        self.assertEqual(mid_late["wind_speed_mph"], 30.0)
        self.assertEqual(mid_late["rain_in_hr"], 0.60)
        self.assertEqual(mid_late["snow_in_hr"], 2.4)

    @patch("routing.services.weather.request_json")
    def test_missing_values_and_out_of_range_forecast_horizon(
        self, mock_req: MagicMock
    ) -> None:
        mock_req.return_value = _open_meteo_entry(
            self.times,
            [15.0, None, None],
            [0.0, 0.25, None],
            [0.0, None, None],
        )
        grid = fetch_weather_for_points([(41.878, -87.630)])

        # Partial missing values at 13:00 (wind=None, rain=0.25, snow=None) -> available=True with Nones preserved
        partial = lookup_weather_at_time(
            grid, 41.878, -87.630, datetime(2026, 12, 15, 13, 0, tzinfo=timezone.utc)
        )
        self.assertTrue(partial["available"])
        self.assertIsNone(partial["wind_speed_mph"])
        self.assertEqual(partial["rain_in_hr"], 0.25)
        self.assertIsNone(partial["snow_in_hr"])

        # All missing at 14:00 -> available=False
        all_missing = lookup_weather_at_time(
            grid, 41.878, -87.630, datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc)
        )
        self.assertFalse(all_missing["available"])

        # Out-of-range before start and after end
        for out_dt in (
            datetime(2026, 12, 15, 11, 59, tzinfo=timezone.utc),
            datetime(2026, 12, 15, 14, 1, tzinfo=timezone.utc),
        ):
            res = lookup_weather_at_time(grid, 41.878, -87.630, out_dt)
            self.assertFalse(res["available"])
            self.assertIsNone(res["wind_speed_mph"])
            self.assertIsNone(res["rain_in_hr"])
            self.assertIsNone(res["snow_in_hr"])
            self.assertIsNone(res["matched_time_utc"])

    @patch("routing.services.weather.request_json")
    def test_open_meteo_429_falls_back_to_metno_with_unit_conversion(
        self, mock_req: MagicMock
    ) -> None:
        metno_payload = {
            "properties": {
                "timeseries": [
                    {
                        "time": "2026-12-15T12:00:00Z",
                        "data": {
                            "instant": {"details": {"wind_speed": 10.0, "air_temperature": 12.0}},
                            "next_1_hours": {
                                "summary": {"symbol_code": "heavyrain"},
                                "details": {"precipitation_amount": 25.4},
                            },
                        },
                    },
                    {
                        "time": "2026-12-15T13:00:00Z",
                        "data": {
                            "instant": {"details": {"wind_speed": 15.0, "air_temperature": -2.0}},
                            "next_1_hours": {
                                "summary": {"symbol_code": "snow"},
                                "details": {"precipitation_amount": 2.54},
                            },
                        },
                    },
                ]
            }
        }
        mock_req.side_effect = [
            ExternalServiceError("Daily limit exceeded", status_code=429, provider="api.open-meteo.com"),
            metno_payload,
        ]

        grid = fetch_weather_for_points([(11.01, 76.97)])
        self.assertEqual(grid.provider, "met-no")
        self.assertFalse(grid.preceding_hour_precip)

        # At 12:15 UTC -> forward-hour precip uses 12:00 entry (25.4 mm = 1.0 in/hr rain, 10 m/s ~= 22.37 mph)
        res_1215 = lookup_weather_at_time(
            grid, 11.01, 76.97, datetime(2026, 12, 15, 12, 15, tzinfo=timezone.utc)
        )
        self.assertTrue(res_1215["available"])
        self.assertAlmostEqual(res_1215["wind_speed_mph"], 22.369, places=2)
        self.assertAlmostEqual(res_1215["rain_in_hr"], 1.0, places=3)
        self.assertAlmostEqual(res_1215["snow_in_hr"], 0.0, places=3)

        # At 13:00 UTC -> 2.54 mm liquid = 0.1 in * 10 = 1.0 in/hr snow
        res_1300 = lookup_weather_at_time(
            grid, 11.01, 76.97, datetime(2026, 12, 15, 13, 0, tzinfo=timezone.utc)
        )
        self.assertAlmostEqual(res_1300["snow_in_hr"], 1.0, places=3)
