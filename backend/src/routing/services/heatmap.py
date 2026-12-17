"""Corridor heatmap sampling and 49-hour (0..48h) weather risk frame generation."""

import math
from datetime import datetime, timedelta, timezone

from routing.constants import MAX_HEATMAP_POINTS, SLIDER_HOURS, RiskLevel
from routing.engine.risk import assess_checkpoint_risk
from routing.services.routing import RouteOption
from routing.services.weather import HourlyWeatherGrid, lookup_weather_at_time

HEATMAP_LABEL = "Load-adjusted risk at sampled forecast points, not continuous radar"
LATERAL_OFFSET_DEGREES = 0.035


def _evenly_spaced_indices(total_count: int, target_count: int) -> list[int]:
    if total_count <= 0 or target_count <= 0:
        return []
    if total_count <= target_count:
        return list(range(total_count))
    if target_count == 1:
        return [0]
    return [round(i * (total_count - 1) / (target_count - 1)) for i in range(target_count)]


def _add_point(
    lat: float,
    lon: float,
    seen: set[tuple[float, float]],
    points: list[tuple[float, float]],
    max_points: int,
) -> bool:
    if len(points) >= max_points:
        return False
    rounded = (round(float(lat), 3) + 0.0, round(float(lon), 3) + 0.0)
    if rounded not in seen:
        seen.add(rounded)
        points.append(rounded)
    return len(points) < max_points


def _lateral_offsets_for_segment(
    p1: list[float] | tuple[float, float],
    p2: list[float] | tuple[float, float],
) -> list[tuple[float, float]]:
    lat1, lon1 = float(p1[0]), float(p1[1])
    lat2, lon2 = float(p2[0]), float(p2[1])
    mid_lat = (lat1 + lat2) / 2.0
    mid_lon = (lon1 + lon2) / 2.0

    cos_lat = max(0.2, math.cos(math.radians(mid_lat)))
    d_lat = lat2 - lat1
    d_lon_scaled = (lon2 - lon1) * cos_lat
    norm = math.hypot(d_lat, d_lon_scaled)
    if norm < 1e-6:
        return []

    perp_lat = -d_lon_scaled / norm
    perp_lon = (d_lat / norm) / cos_lat
    return [
        (mid_lat + LATERAL_OFFSET_DEGREES * perp_lat, mid_lon + LATERAL_OFFSET_DEGREES * perp_lon),
        (mid_lat - LATERAL_OFFSET_DEGREES * perp_lat, mid_lon - LATERAL_OFFSET_DEGREES * perp_lon),
    ]


def build_corridor_sample_points(
    routes: list[RouteOption],
    max_points: int = MAX_HEATMAP_POINTS,
) -> list[tuple[float, float]]:
    """Sample evenly along all route geometries plus light lateral offsets, deduplicated and capped."""
    if max_points <= 0 or not routes:
        return []

    valid_routes = [r for r in routes if getattr(r, "coordinates", None)]
    if not valid_routes:
        return []

    seen: set[tuple[float, float]] = set()
    points: list[tuple[float, float]] = []

    spine_budget = max_points if max_points < 8 else max(len(valid_routes) * 2, int(max_points * 0.75))
    per_route_spine = max(2, spine_budget // len(valid_routes))

    sampled_spines: list[list[list[float] | tuple[float, float]]] = []
    for route in valid_routes:
        coords = route.coordinates
        indices = _evenly_spaced_indices(len(coords), per_route_spine)
        route_spine = [coords[idx] for idx in indices]
        sampled_spines.append(route_spine)
        for pt in route_spine:
            if not _add_point(pt[0], pt[1], seen, points, max_points):
                return points

    # Add light lateral offsets near corridor while budget remains
    for route_spine in sampled_spines:
        if len(route_spine) < 2:
            continue
        step = max(1, len(route_spine) // 10)
        for i in range(0, len(route_spine) - 1, step):
            for offset_lat, offset_lon in _lateral_offsets_for_segment(route_spine[i], route_spine[i + 1]):
                if not _add_point(offset_lat, offset_lon, seen, points, max_points):
                    return points

    return points


def _to_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def build_corridor_heatmap(
    sample_points: list[tuple[float, float]],
    grid: HourlyWeatherGrid,
    departure_utc: datetime,
    load_weight_lbs: float,
) -> dict:
    """Build exact 49-frame (hours 0..48) corridor heatmap data from forecast grid."""
    base_utc = (
        departure_utc.astimezone(timezone.utc)
        if departure_utc.tzinfo is not None
        else departure_utc.replace(tzinfo=timezone.utc)
    )

    frames: list[dict] = []
    point_count = len(sample_points)

    for hour in range(SLIDER_HOURS):
        target_utc = base_utc + timedelta(hours=hour)
        timestamp_utc = _to_utc_iso(target_utc)

        if target_utc < grid.forecast_start_utc or target_utc > grid.forecast_end_utc:
            frames.append(
                {
                    "hour": hour,
                    "timestamp_utc": timestamp_utc,
                    "available": False,
                    "combined": [None] * point_count,
                    "wind": [None] * point_count,
                    "rain": [None] * point_count,
                    "snow": [None] * point_count,
                }
            )
            continue

        combined_vals: list[float | None] = []
        wind_vals: list[float | None] = []
        rain_vals: list[float | None] = []
        snow_vals: list[float | None] = []

        for lat, lon in sample_points:
            wx = lookup_weather_at_time(grid, lat, lon, target_utc)
            if not wx.get("available"):
                combined_vals.append(None)
                wind_vals.append(None)
                rain_vals.append(None)
                snow_vals.append(None)
                continue

            wind_mph = wx.get("wind_speed_mph")
            rain_in_hr = wx.get("rain_in_hr")
            snow_in_hr = wx.get("snow_in_hr")

            assessment = assess_checkpoint_risk(
                wind_mph=wind_mph,
                rain_in_hr=rain_in_hr,
                snow_in_hr=snow_in_hr,
                load_weight_lbs=load_weight_lbs,
            )

            if assessment.risk_level == RiskLevel.UNKNOWN or assessment.risk_score < 0:
                combined_vals.append(None)
            else:
                combined_vals.append(round(assessment.risk_score / 4.0, 4))

            wind_vals.append(
                round(min(1.0, max(0.0, float(wind_mph)) / 60.0), 4)
                if wind_mph is not None
                else None
            )
            rain_vals.append(
                round(min(1.0, max(0.0, float(rain_in_hr)) / 1.2), 4)
                if rain_in_hr is not None
                else None
            )
            snow_vals.append(
                round(min(1.0, max(0.0, float(snow_in_hr)) / 3.5), 4)
                if snow_in_hr is not None
                else None
            )

        frame_available = point_count == 0 or any(
            val is not None
            for val in (*combined_vals, *wind_vals, *rain_vals, *snow_vals)
        )
        frames.append(
            {
                "hour": hour,
                "timestamp_utc": timestamp_utc,
                "available": frame_available,
                "combined": combined_vals,
                "wind": wind_vals,
                "rain": rain_vals,
                "snow": snow_vals,
            }
        )

    available_hours = sum(1 for frame in frames if frame["available"])

    return {
        "label": HEATMAP_LABEL,
        "coordinates": [[lat, lon] for lat, lon in sample_points],
        "frames": frames,
        "available_hours": available_hours,
    }
