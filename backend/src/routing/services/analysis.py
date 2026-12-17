"""End-to-end route weather risk analysis orchestrator."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from routing.constants import MILES_PER_METER, RISK_SCORES, SLIDER_HOURS, RiskLevel
from routing.engine.recommendation import (
    RouteRiskSummary,
    RouteSegmentRisk,
    aggregate_route_risk,
    classify_segment_risk,
    recommend_best_route,
)
from routing.engine.risk import assess_checkpoint_risk
from routing.services.checkpoints import haversine_miles, sample_route_checkpoints
from routing.services.geocoding import geocode_location
from routing.services.heatmap import build_corridor_heatmap, build_corridor_sample_points
from routing.services.routing import RouteOption, fetch_distinct_routes
from routing.services.weather import (
    HourlyWeatherGrid,
    fetch_weather_for_points,
    lookup_weather_at_time,
)
from routing.validators import ValidationError, resolve_departure_datetime

IDENTICAL_LOCATION_MILES_THRESHOLD = 0.1


def _parse_utc_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _compute_cumulative_miles(route: RouteOption) -> list[float]:
    coords = route.coordinates
    if not coords:
        return []
    if len(coords) == 1:
        return [0.0]

    cum_miles = [0.0]
    seg_distances_m = getattr(route, "segment_distances_m", None)
    if seg_distances_m and len(seg_distances_m) == len(coords) - 1:
        for dist_m in seg_distances_m:
            cum_miles.append(cum_miles[-1] + max(0.0, float(dist_m)) * MILES_PER_METER)
    else:
        for i in range(len(coords) - 1):
            p1, p2 = coords[i], coords[i + 1]
            cum_miles.append(
                cum_miles[-1] + haversine_miles(float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1]))
            )

    if cum_miles[-1] > 0.0 and route.distance_miles > 0.0:
        scale = float(route.distance_miles) / cum_miles[-1]
        cum_miles = [m * scale for m in cum_miles]
    return cum_miles


def _slice_segment_coordinates(
    coords: list[list[float]] | list[tuple[float, float]],
    cum_miles: list[float],
    start_cp: dict,
    end_cp: dict,
) -> list[list[float]]:
    start_mile = float(start_cp["mile"])
    end_mile = float(end_cp["mile"])
    start_pt = [round(float(start_cp["lat"]), 5), round(float(start_cp["lon"]), 5)]
    end_pt = [round(float(end_cp["lat"]), 5), round(float(end_cp["lon"]), 5)]

    result: list[list[float]] = [start_pt]
    for idx, pt in enumerate(coords):
        if idx < len(cum_miles) and start_mile < cum_miles[idx] < end_mile:
            rounded = [round(float(pt[0]), 5), round(float(pt[1]), 5)]
            if rounded != result[-1]:
                result.append(rounded)

    if end_pt != result[-1] or len(result) == 1:
        result.append(end_pt)
    return result


def _evaluate_checkpoint(
    cp: dict,
    grid: HourlyWeatherGrid,
    origin_tz: ZoneInfo,
    load_weight_lbs: float,
) -> tuple[dict, bool]:
    eta_dt_utc = _parse_utc_datetime(cp["eta_utc"])
    eta_dt_origin = eta_dt_utc.astimezone(origin_tz)

    out_of_range = (
        eta_dt_utc < grid.forecast_start_utc or eta_dt_utc > grid.forecast_end_utc
    )
    if out_of_range:
        wx = {
            "available": False,
            "wind_speed_mph": None,
            "rain_in_hr": None,
            "snow_in_hr": None,
            "matched_time_utc": None,
        }
    else:
        wx = lookup_weather_at_time(grid, float(cp["lat"]), float(cp["lon"]), eta_dt_utc)

    available = bool(wx.get("available"))
    wind_mph = wx.get("wind_speed_mph") if available else None
    rain_in_hr = wx.get("rain_in_hr") if available else None
    snow_in_hr = wx.get("snow_in_hr") if available else None

    assessment = assess_checkpoint_risk(
        wind_mph=wind_mph,
        rain_in_hr=rain_in_hr,
        snow_in_hr=snow_in_hr,
        load_weight_lbs=load_weight_lbs,
    )

    evaluated = {
        "index": cp["index"],
        "lat": round(float(cp["lat"]), 5),
        "lon": round(float(cp["lon"]), 5),
        "mile": round(float(cp["mile"]), 2),
        "elapsed_seconds": round(float(cp["elapsed_seconds"])),
        "eta_utc": _format_utc_iso(eta_dt_utc),
        "eta_origin": eta_dt_origin.isoformat(),
        "weather": {
            "available": available,
            "wind_speed_mph": round(float(wind_mph), 1) if wind_mph is not None else None,
            "rain_in_hr": round(float(rain_in_hr), 2) if rain_in_hr is not None else None,
            "snow_in_hr": round(float(snow_in_hr), 2) if snow_in_hr is not None else None,
            "matched_time_utc": wx.get("matched_time_utc"),
        },
        "risk": assessment.to_dict(),
    }
    return evaluated, out_of_range


def _collect_unique_weather_points(
    checkpoints_by_route: list[list[dict]],
    heatmap_points: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    seen: set[tuple[float, float]] = set()
    unique: list[tuple[float, float]] = []

    for route_cps in checkpoints_by_route:
        for cp in route_cps:
            pt = (float(cp["lat"]), float(cp["lon"]))
            if pt not in seen:
                seen.add(pt)
                unique.append(pt)

    for lat, lon in heatmap_points:
        pt = (float(lat), float(lon))
        if pt not in seen:
            seen.add(pt)
            unique.append(pt)

    return unique


def analyze_routes(validated_input: dict) -> dict:
    """Orchestrate geocoding, routing, checkpoint sampling, weather fetch, risk scoring, and heatmap."""
    origin = geocode_location(validated_input["origin"])
    destination = geocode_location(validated_input["destination"])

    if haversine_miles(origin.lat, origin.lon, destination.lat, destination.lon) < IDENTICAL_LOCATION_MILES_THRESHOLD:
        raise ValidationError(
            "Origin and destination resolve to the same location.",
            field="destination",
        )

    departure_utc, origin_tz_name, dep_warnings = resolve_departure_datetime(
        validated_input["departure_time"],
        origin.timezone,
    )
    origin_tz = ZoneInfo(origin_tz_name)
    warnings: list[str] = list(dep_warnings)

    routes, route_warnings = fetch_distinct_routes(origin, destination)
    warnings.extend(route_warnings)

    interval_miles = int(validated_input["interval_miles"])
    load_weight_lbs = float(validated_input["load_weight"])

    raw_checkpoints_by_route = [
        sample_route_checkpoints(route, interval_miles, departure_utc)
        for route in routes
    ]
    heatmap_points = build_corridor_sample_points(routes)

    unique_points = _collect_unique_weather_points(raw_checkpoints_by_route, heatmap_points)
    grid = fetch_weather_for_points(unique_points)
    if getattr(grid, "provider", "open-meteo") == "met-no":
        warnings.append(
            "Open-Meteo daily forecast quota was reached; live weather forecasts were retrieved via MET Norway (api.met.no)."
        )

    summaries: list[RouteRiskSummary] = []
    route_details: list[dict] = []
    any_eta_out_of_range = False

    for route, raw_cps in zip(routes, raw_checkpoints_by_route):
        evaluated_cps: list[dict] = []
        for cp in raw_cps:
            evaluated_cp, out_of_range = _evaluate_checkpoint(
                cp, grid, origin_tz, load_weight_lbs
            )
            evaluated_cps.append(evaluated_cp)
            if out_of_range:
                any_eta_out_of_range = True

        cum_miles = _compute_cumulative_miles(route)
        segments: list[RouteSegmentRisk] = []
        for idx in range(len(evaluated_cps) - 1):
            cp_start = evaluated_cps[idx]
            cp_end = evaluated_cps[idx + 1]
            start_risk = RiskLevel(cp_start["risk"]["risk_level"])
            end_risk = RiskLevel(cp_end["risk"]["risk_level"])
            seg_risk = classify_segment_risk(start_risk, end_risk)
            seg_dist = max(0.0, float(raw_cps[idx + 1]["mile"]) - float(raw_cps[idx]["mile"]))
            seg_coords = _slice_segment_coordinates(
                route.coordinates, cum_miles, raw_cps[idx], raw_cps[idx + 1]
            )
            segments.append(
                RouteSegmentRisk(
                    start_mile=float(raw_cps[idx]["mile"]),
                    end_mile=float(raw_cps[idx + 1]["mile"]),
                    distance_miles=seg_dist,
                    start_coord=(float(raw_cps[idx]["lat"]), float(raw_cps[idx]["lon"])),
                    end_coord=(float(raw_cps[idx + 1]["lat"]), float(raw_cps[idx + 1]["lon"])),
                    coordinates=seg_coords,
                    risk_level=seg_risk,
                    risk_score=RISK_SCORES[seg_risk],
                )
            )

        summary = aggregate_route_risk(
            route_id=route.route_id,
            name=route.name,
            checkpoints=evaluated_cps,
            segments=segments,
            total_duration_seconds=float(route.duration_seconds),
            total_distance_miles=float(route.distance_miles),
        )
        summaries.append(summary)
        route_details.append(
            {
                "route": route,
                "summary": summary,
                "checkpoints": evaluated_cps,
                "segments": segments,
            }
        )

    recommendation = recommend_best_route(summaries)

    serialized_routes = [
        {
            **item["summary"].to_dict(),
            "summary": item["summary"].to_dict(),
            "is_fallback": bool(getattr(item["route"], "is_fallback", False)),
            "coordinates": [
                [round(float(lat), 5), round(float(lon), 5)]
                for lat, lon in item["route"].coordinates
            ],
            "checkpoints": item["checkpoints"],
            "segments": [seg.to_dict() for seg in item["segments"]],
        }
        for item in route_details
    ]

    heatmap = build_corridor_heatmap(
        heatmap_points,
        grid,
        departure_utc,
        load_weight_lbs,
    )

    if any_eta_out_of_range or any(s.has_incomplete_coverage for s in summaries):
        warnings.append(
            "One or more route checkpoints fall outside the 7-day weather forecast window or lack complete data; affected segments are marked Unknown."
        )

    available_hours = heatmap["available_hours"]
    if available_hours == 0:
        warnings.append(
            "The 0–48 hour corridor heatmap window falls completely outside the available 7-day weather forecast for this departure time."
        )
    elif available_hours < SLIDER_HOURS:
        warnings.append(
            f"The 0–48 hour corridor heatmap is partially unavailable ({available_hours} of {SLIDER_HOURS} hours within the 7-day forecast window)."
        )

    deduped_warnings = list(dict.fromkeys(w for w in warnings if w))

    departure_origin = departure_utc.astimezone(origin_tz)
    return {
        "origin": origin.to_dict(),
        "destination": destination.to_dict(),
        "departure": {
            "input": validated_input["departure_time"],
            "utc": _format_utc_iso(departure_utc),
            "origin_local": departure_origin.isoformat(),
            "origin_timezone": origin_tz_name,
            "timezone": origin_tz_name,
            "load_weight_lbs": load_weight_lbs,
            "interval_miles": interval_miles,
        },
        "routes": serialized_routes,
        "recommendation": recommendation,
        "heatmap": heatmap,
        "warnings": deduped_warnings,
    }
