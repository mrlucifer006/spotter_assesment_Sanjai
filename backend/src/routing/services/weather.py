"""Open-Meteo hourly weather fetching, batching, caching, and time-aligned lookup."""

from __future__ import annotations

import hashlib
import json
import math
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from django.conf import settings
from django.core.cache import cache

from routing.constants import (
    FORECAST_DAYS,
    WEATHER_BATCH_SIZE,
    WEATHER_CACHE_TTL_SECONDS,
)
from routing.services.http_client import ExternalServiceError, request_json


_MPS_TO_MPH = 2.2369362920544
_MM_TO_INCH = 1.0 / 25.4
_SNOW_LIQUID_RATIO = 10.0
_METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"


@dataclass(frozen=True)
class HourlyWeatherGrid:
    """In-memory hourly weather grid indexed by rounded coordinates and UTC hours."""

    coords: list[tuple[float, float]]  # rounded keys (lat, lon)
    timestamps_utc: list[datetime]
    wind_mph: list[list[float | None]]  # [point_idx][hour_idx]
    rain_in_hr: list[list[float | None]]
    snow_in_hr: list[list[float | None]]
    forecast_start_utc: datetime
    forecast_end_utc: datetime
    provider: str = "open-meteo"
    preceding_hour_precip: bool = True


class WeatherError(Exception):
    """Raised when weather retrieval or unit/payload validation fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _round_coord(lat: float, lon: float) -> tuple[float, float]:
    # 2 decimal places (~1.1 km) aligns well with Open-Meteo's grid while maximizing
    # deduplication & cache hits across nearby routes and heatmap points.
    return (round(float(lat), 2) + 0.0, round(float(lon), 2) + 0.0)


def _point_cache_key(coord: tuple[float, float]) -> str:
    return f"weather:pt:v2:{FORECAST_DAYS}:{coord[0]:.2f},{coord[1]:.2f}"


def _batch_cache_key(chunk: list[tuple[float, float]]) -> str:
    payload = json.dumps({"days": FORECAST_DAYS, "coords": chunk}, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"weather:v2:{digest}"


def _parse_utc_timestamp(raw: str) -> datetime:
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_numeric_series(
    values: Any, expected_len: int, field_name: str
) -> list[float | None]:
    if not isinstance(values, list) or len(values) != expected_len:
        raise WeatherError(
            f"Open-Meteo hourly series '{field_name}' length mismatch or missing.",
            status_code=502,
        )
    parsed: list[float | None] = []
    for val in values:
        if val is None or isinstance(val, bool):
            parsed.append(None)
        else:
            num = float(val)
            parsed.append(None if math.isnan(num) else num)
    return parsed


def _validate_units(units: Any) -> None:
    if not isinstance(units, dict):
        raise WeatherError("Open-Meteo response missing 'hourly_units'.", status_code=502)

    wind_unit = str(units.get("wind_speed_10m") or "").strip().lower()
    if wind_unit not in ("mp/h", "mph"):
        raise WeatherError(
            f"Unexpected wind speed unit from Open-Meteo: '{units.get('wind_speed_10m')}'",
            status_code=502,
        )

    rain_unit = str(units.get("rain") or "").strip().lower()
    if rain_unit != "inch":
        raise WeatherError(
            f"Unexpected rain unit from Open-Meteo: '{units.get('rain')}'",
            status_code=502,
        )

    if "snowfall" in units:
        snow_unit = str(units.get("snowfall") or "").strip().lower()
        if snow_unit != "inch":
            raise WeatherError(
                f"Unexpected snowfall unit from Open-Meteo: '{units.get('snowfall')}'",
                status_code=502,
            )


def _parse_location_entry(
    entry: dict[str, Any],
) -> tuple[list[datetime], list[float | None], list[float | None], list[float | None]]:
    if entry.get("error"):
        raise WeatherError(
            str(entry.get("reason") or "Open-Meteo returned an error payload."),
            status_code=502,
        )

    _validate_units(entry.get("hourly_units"))

    hourly = entry.get("hourly")
    if not isinstance(hourly, dict):
        raise WeatherError("Open-Meteo response missing 'hourly' block.", status_code=502)

    raw_times = hourly.get("time")
    if not isinstance(raw_times, list) or not raw_times:
        raise WeatherError("Open-Meteo response missing hourly timestamps.", status_code=502)

    timestamps = [_parse_utc_timestamp(str(t)) for t in raw_times]
    n_hours = len(timestamps)

    wind = _parse_numeric_series(hourly.get("wind_speed_10m"), n_hours, "wind_speed_10m")
    rain = _parse_numeric_series(hourly.get("rain"), n_hours, "rain")
    snow = _parse_numeric_series(hourly.get("snowfall"), n_hours, "snowfall")

    return timestamps, wind, rain, snow


def _fetch_weather_chunk(
    chunk: list[tuple[float, float]],
) -> tuple[
    list[datetime],
    list[list[float | None]],
    list[list[float | None]],
    list[list[float | None]],
]:
    key = _batch_cache_key(chunk)
    cached = cache.get(key)
    if isinstance(cached, dict):
        timestamps = [_parse_utc_timestamp(ts) for ts in cached["timestamps"]]
        return timestamps, cached["wind"], cached["rain"], cached["snow"]

    url = f"{settings.WEATHER_BASE_URL}/forecast"
    try:
        data = request_json(
            "GET",
            url,
            params={
                "latitude": ",".join(f"{lat:.2f}" for lat, _ in chunk),
                "longitude": ",".join(f"{lon:.2f}" for _, lon in chunk),
                "hourly": "wind_speed_10m,rain,snowfall",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "timezone": "UTC",
                "forecast_days": FORECAST_DAYS,
            },
        )
    except ExternalServiceError as exc:
        raise WeatherError(
            f"Weather service request failed: {exc.message}",
            status_code=exc.status_code,
        ) from exc

    if isinstance(data, dict):
        if data.get("error"):
            raise WeatherError(
                str(data.get("reason") or "Open-Meteo returned an error."),
                status_code=502,
            )
        entries = [data]
    elif isinstance(data, list):
        entries = data
    else:
        raise WeatherError("Unexpected Open-Meteo response structure.", status_code=502)

    if len(entries) != len(chunk):
        raise WeatherError(
            f"Expected {len(chunk)} Open-Meteo location entries, got {len(entries)}.",
            status_code=502,
        )

    chunk_timestamps: list[datetime] | None = None
    chunk_wind: list[list[float | None]] = []
    chunk_rain: list[list[float | None]] = []
    chunk_snow: list[list[float | None]] = []

    for entry in entries:
        if not isinstance(entry, dict):
            raise WeatherError("Malformed Open-Meteo location entry.", status_code=502)
        ts, wind, rain, snow = _parse_location_entry(entry)
        if chunk_timestamps is None:
            chunk_timestamps = ts
        elif len(ts) != len(chunk_timestamps):
            raise WeatherError(
                "Inconsistent forecast horizon lengths within weather batch.",
                status_code=502,
            )
        chunk_wind.append(wind)
        chunk_rain.append(rain)
        chunk_snow.append(snow)

    assert chunk_timestamps is not None

    ts_strings = [dt.isoformat() for dt in chunk_timestamps]
    cache.set(
        key,
        {
            "timestamps": ts_strings,
            "wind": chunk_wind,
            "rain": chunk_rain,
            "snow": chunk_snow,
        },
        timeout=WEATHER_CACHE_TTL_SECONDS,
    )
    for idx, coord in enumerate(chunk):
        cache.set(
            _point_cache_key(coord),
            {
                "timestamps": ts_strings,
                "wind": chunk_wind[idx],
                "rain": chunk_rain[idx],
                "snow": chunk_snow[idx],
            },
            timeout=WEATHER_CACHE_TTL_SECONDS,
        )
    return chunk_timestamps, chunk_wind, chunk_rain, chunk_snow


def _parse_metno_timeseries(
    payload: dict[str, Any],
) -> tuple[list[datetime], list[float | None], list[float | None], list[float | None]]:
    props = payload.get("properties")
    if not isinstance(props, dict):
        raise WeatherError("MET Norway response missing 'properties'.", status_code=502)
    series = props.get("timeseries")
    if not isinstance(series, list) or not series:
        raise WeatherError("MET Norway response missing 'timeseries'.", status_code=502)

    hourly_map: dict[datetime, tuple[float | None, float | None, float | None]] = {}
    parsed_entries: list[tuple[datetime, float | None, float | None, float | None, int]] = []

    for entry in series:
        if not isinstance(entry, dict):
            continue
        raw_time = entry.get("time")
        if not raw_time:
            continue
        ts = _parse_utc_timestamp(str(raw_time)).replace(minute=0, second=0, microsecond=0)
        data = entry.get("data") or {}
        instant = (data.get("instant") or {}).get("details") or {}
        wind_mps = instant.get("wind_speed")
        wind_mph = float(wind_mps) * _MPS_TO_MPH if wind_mps is not None else None
        air_temp_c = instant.get("air_temperature")

        next_1h = data.get("next_1_hours")
        next_6h = data.get("next_6_hours")
        precip_mm: float | None = None
        symbol = ""
        span_hours = 1

        if isinstance(next_1h, dict):
            details = next_1h.get("details") or {}
            if details.get("precipitation_amount") is not None:
                precip_mm = float(details["precipitation_amount"])
            symbol = str((next_1h.get("summary") or {}).get("symbol_code") or "").lower()
            span_hours = 1
        elif isinstance(next_6h, dict):
            details = next_6h.get("details") or {}
            if details.get("precipitation_amount") is not None:
                precip_mm = float(details["precipitation_amount"]) / 6.0
            symbol = str((next_6h.get("summary") or {}).get("symbol_code") or "").lower()
            span_hours = 6

        rain_in: float | None = None
        snow_in: float | None = None
        if precip_mm is not None:
            precip_in = max(0.0, precip_mm) * _MM_TO_INCH
            is_snow = "snow" in symbol or (air_temp_c is not None and float(air_temp_c) <= 0.0)
            is_sleet = "sleet" in symbol
            if is_sleet:
                rain_in = precip_in * 0.5
                snow_in = (precip_in * 0.5) * _SNOW_LIQUID_RATIO
            elif is_snow:
                rain_in = 0.0
                snow_in = precip_in * _SNOW_LIQUID_RATIO
            else:
                rain_in = precip_in
                snow_in = 0.0

        parsed_entries.append((ts, wind_mph, rain_in, snow_in, span_hours))

    if not parsed_entries:
        raise WeatherError("MET Norway returned no usable forecast timesteps.", status_code=502)

    for ts, wind_mph, rain_in, snow_in, span_hours in parsed_entries:
        for offset in range(span_hours):
            slot = ts + timedelta(hours=offset)
            if slot not in hourly_map:
                hourly_map[slot] = (wind_mph, rain_in, snow_in)

    sorted_times = sorted(hourly_map.keys())
    winds = [hourly_map[t][0] for t in sorted_times]
    rains = [hourly_map[t][1] for t in sorted_times]
    snows = [hourly_map[t][2] for t in sorted_times]
    return sorted_times, winds, rains, snows


def _fetch_metno_cell(
    cell: tuple[float, float],
) -> tuple[list[datetime], list[float | None], list[float | None], list[float | None]]:
    cache_key = f"weather:metno:v1:{cell[0]:.1f},{cell[1]:.1f}"
    cached = cache.get(cache_key)
    if isinstance(cached, dict):
        timestamps = [_parse_utc_timestamp(t) for t in cached["timestamps"]]
        return timestamps, cached["wind"], cached["rain"], cached["snow"]

    url = getattr(settings, "METNO_BASE_URL", _METNO_URL)
    user_agent = getattr(
        settings,
        "NOMINATIM_USER_AGENT",
        "SpotterWeatherTruckRouting/1.0 (https://github.com/spotter-routing)",
    )
    try:
        data = request_json(
            "GET",
            url,
            params={"lat": f"{cell[0]:.2f}", "lon": f"{cell[1]:.2f}"},
            headers={"User-Agent": user_agent},
        )
    except ExternalServiceError as exc:
        raise WeatherError(
            f"Weather fallback service (MET Norway) failed: {exc.message}",
            status_code=exc.status_code,
        ) from exc

    ts, wind, rain, snow = _parse_metno_timeseries(data)
    cache.set(
        cache_key,
        {
            "timestamps": [dt.isoformat() for dt in ts],
            "wind": wind,
            "rain": rain,
            "snow": snow,
        },
        timeout=WEATHER_CACHE_TTL_SECONDS,
    )
    return ts, wind, rain, snow


def _fetch_via_metno_fallback(
    missing_coords: list[tuple[float, float]],
) -> dict[tuple[float, float], tuple[list[datetime], list[float | None], list[float | None], list[float | None]]]:
    """Fetch live forecasts via MET Norway clustered at 0.1-degree (~11 km) cells."""
    cells_for_coord: dict[tuple[float, float], tuple[float, float]] = {}
    unique_cells: list[tuple[float, float]] = []
    seen_cells: set[tuple[float, float]] = set()

    for coord in missing_coords:
        cell = (round(coord[0], 1) + 0.0, round(coord[1], 1) + 0.0)
        cells_for_coord[coord] = cell
        if cell not in seen_cells:
            seen_cells.add(cell)
            unique_cells.append(cell)

    cell_results: dict[
        tuple[float, float],
        tuple[list[datetime], list[float | None], list[float | None], list[float | None]],
    ] = {}

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(_fetch_metno_cell, cell): cell for cell in unique_cells}
        for future, cell in futures.items():
            cell_results[cell] = future.result()

    resolved: dict[
        tuple[float, float],
        tuple[list[datetime], list[float | None], list[float | None], list[float | None]],
    ] = {}
    for coord in missing_coords:
        ts, wind, rain, snow = cell_results[cells_for_coord[coord]]
        resolved[coord] = (ts, wind, rain, snow)
        cache.set(
            _point_cache_key(coord),
            {
                "timestamps": [dt.isoformat() for dt in ts],
                "wind": wind,
                "rain": rain,
                "snow": snow,
                "provider": "met-no",
                "preceding_hour_precip": False,
            },
            timeout=WEATHER_CACHE_TTL_SECONDS,
        )
    return resolved


def fetch_weather_for_points(points: list[tuple[float, float]]) -> HourlyWeatherGrid:
    """Fetch deduplicated, batched hourly weather forecasts for route coordinates."""
    if not points:
        raise WeatherError(
            "At least one coordinate is required for weather lookup.",
            status_code=400,
        )

    unique_coords = list(dict.fromkeys(_round_coord(lat, lon) for lat, lon in points))

    # Resolve any already-cached individual coordinates first
    cached_by_coord: dict[
        tuple[float, float],
        tuple[list[datetime], list[float | None], list[float | None], list[float | None]],
    ] = {}
    missing_coords: list[tuple[float, float]] = []
    used_provider = "open-meteo"
    preceding_hour_precip = True

    for coord in unique_coords:
        pt_cached = cache.get(_point_cache_key(coord))
        if isinstance(pt_cached, dict):
            ts = [_parse_utc_timestamp(t) for t in pt_cached["timestamps"]]
            cached_by_coord[coord] = (ts, pt_cached["wind"], pt_cached["rain"], pt_cached["snow"])
            if pt_cached.get("provider") == "met-no":
                used_provider = "met-no"
                preceding_hour_precip = False
        else:
            missing_coords.append(coord)

    for start in range(0, len(missing_coords), WEATHER_BATCH_SIZE):
        chunk = missing_coords[start : start + WEATHER_BATCH_SIZE]
        try:
            ts, wind, rain, snow = _fetch_weather_chunk(chunk)
            for loc_idx, coord in enumerate(chunk):
                cached_by_coord[coord] = (ts, wind[loc_idx], rain[loc_idx], snow[loc_idx])
        except WeatherError as exc:
            if exc.status_code != 429:
                raise
            # Fall back to live MET Norway forecasts for all remaining missing coordinates
            remaining = missing_coords[start:]
            fallback_map = _fetch_via_metno_fallback(remaining)
            cached_by_coord.update(fallback_map)
            used_provider = "met-no"
            preceding_hour_precip = False
            break

    master_timestamps: list[datetime] | None = None
    all_wind: list[list[float | None]] = []
    all_rain: list[list[float | None]] = []
    all_snow: list[list[float | None]] = []

    for coord in unique_coords:
        ts, wind, rain, snow = cached_by_coord[coord]
        if master_timestamps is None:
            master_timestamps = ts
            all_wind.append(wind)
            all_rain.append(rain)
            all_snow.append(snow)
        elif ts != master_timestamps:
            ts_index = {t: idx for idx, t in enumerate(ts)}
            all_wind.append(
                [wind[ts_index[t]] if t in ts_index else None for t in master_timestamps]
            )
            all_rain.append(
                [rain[ts_index[t]] if t in ts_index else None for t in master_timestamps]
            )
            all_snow.append(
                [snow[ts_index[t]] if t in ts_index else None for t in master_timestamps]
            )
        else:
            all_wind.append(wind)
            all_rain.append(rain)
            all_snow.append(snow)

    if not master_timestamps:
        raise WeatherError("No forecast timestamps returned by Open-Meteo.", status_code=502)

    return HourlyWeatherGrid(
        coords=unique_coords,
        timestamps_utc=master_timestamps,
        wind_mph=all_wind,
        rain_in_hr=all_rain,
        snow_in_hr=all_snow,
        forecast_start_utc=master_timestamps[0],
        forecast_end_utc=master_timestamps[-1],
        provider=used_provider,
        preceding_hour_precip=preceding_hour_precip,
    )


def _find_point_index(
    grid: HourlyWeatherGrid, lat: float, lon: float, epsilon: float = 0.015
) -> int | None:
    rounded = _round_coord(lat, lon)
    try:
        return grid.coords.index(rounded)
    except ValueError:
        pass

    best_idx: int | None = None
    best_dist_sq = float("inf")
    for idx, (c_lat, c_lon) in enumerate(grid.coords):
        d_lat = abs(c_lat - rounded[0])
        d_lon = abs(c_lon - rounded[1])
        if d_lat <= epsilon and d_lon <= epsilon:
            dist_sq = d_lat * d_lat + d_lon * d_lon
            if dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best_idx = idx
    return best_idx


def lookup_weather_at_time(
    grid: HourlyWeatherGrid,
    lat: float,
    lon: float,
    target_utc: datetime,
) -> dict:
    """Look up weather at a coordinate and UTC timestamp in an HourlyWeatherGrid.

    Applies Open-Meteo preceding-hour precipitation semantics: wind uses the
    nearest/floor hour, while rain and snowfall use the end-of-interval hour
    (hour + 1 when target_utc.minute > 0 and within grid).
    """
    unavailable = {
        "available": False,
        "wind_speed_mph": None,
        "rain_in_hr": None,
        "snow_in_hr": None,
        "matched_time_utc": None,
    }

    if not grid.timestamps_utc or not grid.coords:
        return unavailable

    target = (
        target_utc.replace(tzinfo=timezone.utc)
        if target_utc.tzinfo is None
        else target_utc.astimezone(timezone.utc)
    )

    if target < grid.forecast_start_utc or target > grid.forecast_end_utc:
        return unavailable

    point_idx = _find_point_index(grid, lat, lon)
    if point_idx is None:
        return unavailable

    n_hours = len(grid.timestamps_utc)
    floor_idx = max(0, min(n_hours - 1, bisect_right(grid.timestamps_utc, target) - 1))

    wind_idx = (
        floor_idx + 1
        if target.minute >= 30 and floor_idx + 1 < n_hours
        else floor_idx
    )
    if grid.preceding_hour_precip:
        precip_idx = (
            floor_idx + 1
            if target.minute > 0 and floor_idx + 1 < n_hours
            else floor_idx
        )
    else:
        precip_idx = floor_idx

    wind_val = grid.wind_mph[point_idx][wind_idx]
    rain_val = grid.rain_in_hr[point_idx][precip_idx]
    snow_val = grid.snow_in_hr[point_idx][precip_idx]

    available = not (wind_val is None and rain_val is None and snow_val is None)

    return {
        "available": available,
        "wind_speed_mph": wind_val,
        "rain_in_hr": rain_val,
        "snow_in_hr": snow_val,
        "matched_time_utc": grid.timestamps_utc[wind_idx].isoformat(),
    }
