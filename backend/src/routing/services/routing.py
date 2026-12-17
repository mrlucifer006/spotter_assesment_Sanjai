"""OSRM routing service with multi-leg validation, deduplication, and waypoint fallback."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any

from django.conf import settings
from django.core.cache import cache

from routing.constants import (
    MAX_DETOUR_RATIO,
    MAX_ROUTES,
    METERS_PER_MILE,
    ROUTE_CACHE_TTL_SECONDS,
    ROUTE_SIMILARITY_THRESHOLD,
)
from routing.services.checkpoints import haversine_miles
from routing.services.geocoding import GeocodedLocation
from routing.services.http_client import ExternalServiceError, request_json

_TRUCK_PROFILE_WARNING = (
    "Route geometry uses standard OSRM driving profiles and does not verify "
    "commercial truck height, weight, hazmat, or bridge restrictions."
)
_WAYPOINT_OFFSET_RATIOS = (0.12, -0.12, 0.24, -0.24)
_SIMILARITY_SAMPLE_POINTS = 60


@dataclass(frozen=True)
class RouteOption:
    """Normalized road route option with segment-aligned distance and duration arrays."""

    route_id: str
    name: str
    coordinates: list[list[float]]  # [[lat, lon], ...]
    distance_meters: float
    distance_miles: float
    duration_seconds: float
    segment_distances_m: list[float]
    segment_durations_s: list[float]
    is_fallback: bool = False


class RoutingError(Exception):
    """Raised when route retrieval or validation fails."""

    def __init__(
        self,
        message: str,
        code: str = "ROUTING_ERROR",
        status_code: int = 502,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def _routes_cache_key(origin: GeocodedLocation, destination: GeocodedLocation) -> str:
    return (
        f"routes:v1:{origin.lat:.5f},{origin.lon:.5f}:"
        f"{destination.lat:.5f},{destination.lon:.5f}"
    )


def _coords_almost_equal(a: list[float], b: list[float], tol: float = 1e-7) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _align_multileg_geometry_and_annotations(
    coords: list[list[float]],
    seg_distances: list[float],
    seg_durations: list[float],
    leg_count: int,
) -> tuple[list[list[float]], list[float], list[float]]:
    """Ensure exact 1-to-1 alignment between coordinate segments and leg annotations."""
    if len(coords) < 2:
        raise RoutingError(
            "OSRM route geometry contains fewer than two coordinates.",
            code="INVALID_ROUTE",
            status_code=502,
        )

    # Case 1: Extra consecutive duplicate junction vertices in coordinates (not in annotations)
    extra = (len(coords) - 1) - len(seg_distances)
    if extra > 0 and leg_count > 1:
        cleaned_coords = [coords[0]]
        removed = 0
        for pt in coords[1:]:
            if removed < extra and _coords_almost_equal(cleaned_coords[-1], pt):
                removed += 1
                continue
            cleaned_coords.append(pt)
        coords = cleaned_coords

    if len(coords) - 1 != len(seg_distances) or len(seg_distances) != len(seg_durations):
        raise RoutingError(
            "OSRM route geometry and annotation segment counts do not match.",
            code="INVALID_ROUTE",
            status_code=502,
        )

    # Case 2: Multi-leg routes where both coords and annotations carry a zero-length junction glitch
    if leg_count > 1 and len(coords) > 2:
        filtered_coords = [coords[0]]
        filtered_dists: list[float] = []
        filtered_durs: list[float] = []
        for idx in range(len(seg_distances)):
            pt_next = coords[idx + 1]
            if (
                _coords_almost_equal(filtered_coords[-1], pt_next)
                and seg_distances[idx] == 0.0
                and seg_durations[idx] == 0.0
                and len(coords) - (idx + 1) + len(filtered_coords) >= 2
            ):
                continue
            filtered_coords.append(pt_next)
            filtered_dists.append(seg_distances[idx])
            filtered_durs.append(seg_durations[idx])

        if len(filtered_coords) >= 2:
            coords = filtered_coords
            seg_distances = filtered_dists
            seg_durations = filtered_durs

    return coords, seg_distances, seg_durations


# OSRM refs look like "I 90", "US 52", "MN 60"; signage writes them "I-90".
_HIGHWAY_REF_RE = re.compile(r"^([A-Z]{1,3})\s+(\d+[A-Z]?)$")
MAX_ROUTE_NAME_ROADS = 3


def _normalize_road_name(raw: str) -> str:
    """Turn OSRM road refs like 'I 90' into signage form 'I-90'."""
    road = " ".join(raw.split())
    return _HIGHWAY_REF_RE.sub(r"\1-\2", road)


def _build_route_name(legs: list[dict[str, Any]], fallback_label: str) -> str:
    """Build a readable name from OSRM leg summaries ('I 90; I 94, I 94' -> 'I-90 / I-94')."""
    roads: list[str] = []
    for leg in legs:
        for part in re.split(r"[;,]", str(leg.get("summary") or "")):
            road = _normalize_road_name(part.strip())
            if road and road not in roads:
                roads.append(road)
    return " / ".join(roads[:MAX_ROUTE_NAME_ROADS]) if roads else fallback_label


def _parse_osrm_route(
    raw_route: dict[str, Any],
    *,
    route_id: str,
    fallback_label: str,
    is_fallback: bool = False,
) -> RouteOption:
    geometry = raw_route.get("geometry")
    if not isinstance(geometry, dict):
        raise RoutingError(
            "OSRM route missing GeoJSON geometry.",
            code="INVALID_ROUTE",
            status_code=502,
        )

    raw_coords = geometry.get("coordinates")
    if not isinstance(raw_coords, list) or len(raw_coords) < 2:
        raise RoutingError(
            "OSRM route geometry coordinates are invalid.",
            code="INVALID_ROUTE",
            status_code=502,
        )

    coords: list[list[float]] = []
    for pair in raw_coords:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            raise RoutingError(
                "OSRM coordinate entry is malformed.",
                code="INVALID_ROUTE",
                status_code=502,
            )
        # GeoJSON coordinates are [lon, lat]; store as [lat, lon]
        coords.append([float(pair[1]), float(pair[0])])

    legs = raw_route.get("legs")
    if not isinstance(legs, list) or not legs:
        raise RoutingError(
            "OSRM route missing leg annotations.",
            code="INVALID_ROUTE",
            status_code=502,
        )

    seg_distances: list[float] = []
    seg_durations: list[float] = []
    for leg in legs:
        ann = leg.get("annotation")
        if not isinstance(ann, dict):
            raise RoutingError(
                "OSRM route leg missing annotation block.",
                code="INVALID_ROUTE",
                status_code=502,
            )
        dists = ann.get("distance")
        durs = ann.get("duration")
        if (
            not isinstance(dists, list)
            or not isinstance(durs, list)
            or len(dists) != len(durs)
        ):
            raise RoutingError(
                "OSRM route leg annotations are malformed.",
                code="INVALID_ROUTE",
                status_code=502,
            )
        seg_distances.extend(float(d) for d in dists)
        seg_durations.extend(float(t) for t in durs)

    coords, seg_distances, seg_durations = _align_multileg_geometry_and_annotations(
        coords, seg_distances, seg_durations, len(legs)
    )

    distance_meters = float(raw_route.get("distance") or sum(seg_distances))
    duration_seconds = float(raw_route.get("duration") or sum(seg_durations))
    name = _build_route_name(legs, fallback_label)

    return RouteOption(
        route_id=route_id,
        name=name,
        coordinates=coords,
        distance_meters=distance_meters,
        distance_miles=distance_meters / METERS_PER_MILE,
        duration_seconds=duration_seconds,
        segment_distances_m=seg_distances,
        segment_durations_s=seg_durations,
        is_fallback=is_fallback,
    )


def _sample_coordinates(
    coords: list[list[float]], max_points: int = _SIMILARITY_SAMPLE_POINTS
) -> list[list[float]]:
    if len(coords) <= max_points:
        return coords
    step = (len(coords) - 1) / (max_points - 1)
    return [coords[round(i * step)] for i in range(max_points)]


def _routes_are_similar(route_a: RouteOption, route_b: RouteOption) -> bool:
    sample_a = _sample_coordinates(route_a.coordinates)
    sample_b = _sample_coordinates(route_b.coordinates)
    if not sample_a or not sample_b:
        return False

    min_miles = min(route_a.distance_miles, route_b.distance_miles)
    proximity_miles = max(0.25, min(1.5, min_miles * 0.015))

    def _overlap_fraction(src: list[list[float]], ref: list[list[float]]) -> float:
        close_count = 0
        for lat1, lon1 in src:
            for lat2, lon2 in ref:
                if haversine_miles(lat1, lon1, lat2, lon2) <= proximity_miles:
                    close_count += 1
                    break
        return close_count / len(src)

    overlap = min(
        _overlap_fraction(sample_a, sample_b),
        _overlap_fraction(sample_b, sample_a),
    )
    return overlap >= ROUTE_SIMILARITY_THRESHOLD


def _query_osrm(coord_pairs: list[tuple[float, float]], *, alternatives: int | str) -> dict[str, Any]:
    coord_str = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in coord_pairs)
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coord_str}"
    try:
        data = request_json(
            "GET",
            url,
            params={
                "alternatives": alternatives,
                "overview": "full",
                "geometries": "geojson",
                "annotations": "duration,distance",
                "steps": "true",
            },
        )
    except ExternalServiceError as exc:
        raise RoutingError(
            f"OSRM routing request failed: {exc.message}",
            code="ROUTING_ERROR",
            status_code=exc.status_code,
        ) from exc

    if not isinstance(data, dict):
        raise RoutingError(
            "Unexpected response format from OSRM.",
            code="ROUTING_ERROR",
            status_code=502,
        )

    code = data.get("code")
    routes = data.get("routes")
    if code in ("NoRoute", "NoSegment") or not routes:
        raise RoutingError(
            data.get("message") or "No drivable route found between origin and destination.",
            code="NO_ROUTE",
            status_code=400,
        )
    if code != "Ok":
        raise RoutingError(
            data.get("message") or f"OSRM returned status '{code}'.",
            code="ROUTING_ERROR",
            status_code=502,
        )

    return data


def _compute_perpendicular_waypoints(
    origin: GeocodedLocation, destination: GeocodedLocation
) -> list[tuple[float, float]]:
    mid_lat = (origin.lat + destination.lat) / 2.0
    mid_lon = (origin.lon + destination.lon) / 2.0
    cos_lat = max(math.cos(math.radians(mid_lat)), 0.1)

    dx = (destination.lon - origin.lon) * cos_lat
    dy = destination.lat - origin.lat
    dist_deg = math.hypot(dx, dy)
    if dist_deg <= 1e-5:
        return []

    perp_x = -dy / dist_deg
    perp_y = dx / dist_deg

    waypoints: list[tuple[float, float]] = []
    for ratio in _WAYPOINT_OFFSET_RATIOS:
        wp_lat = max(-89.9, min(89.9, mid_lat + perp_y * dist_deg * ratio))
        wp_lon = mid_lon + (perp_x * dist_deg * ratio) / cos_lat
        # Normalize longitude into [-180, 180]
        if wp_lon > 180.0:
            wp_lon -= 360.0
        elif wp_lon < -180.0:
            wp_lon += 360.0
        waypoints.append((wp_lat, wp_lon))
    return waypoints


def fetch_distinct_routes(
    origin: GeocodedLocation,
    destination: GeocodedLocation,
) -> tuple[list[RouteOption], list[str]]:
    """Fetch up to 3 distinct drivable routes with waypoint fallback and warnings."""
    key = _routes_cache_key(origin, destination)
    cached = cache.get(key)
    if isinstance(cached, dict):
        routes = [RouteOption(**r) for r in cached["routes"]]
        warnings = list(cached["warnings"])
        return routes, warnings

    primary_data = _query_osrm(
        [(origin.lat, origin.lon), (destination.lat, destination.lon)],
        alternatives=2,
    )

    distinct_routes: list[RouteOption] = []
    for idx, raw_route in enumerate(primary_data["routes"], start=1):
        parsed = _parse_osrm_route(
            raw_route,
            route_id=f"route-{len(distinct_routes) + 1}",
            fallback_label=f"Route {idx}",
            is_fallback=False,
        )
        if any(_routes_are_similar(parsed, existing) for existing in distinct_routes):
            continue
        distinct_routes.append(parsed)
        if len(distinct_routes) >= MAX_ROUTES:
            break

    if len(distinct_routes) < MAX_ROUTES and distinct_routes:
        fastest_distance_m = min(
            distinct_routes, key=lambda r: r.duration_seconds
        ).distance_meters

        for wp_idx, (wp_lat, wp_lon) in enumerate(
            _compute_perpendicular_waypoints(origin, destination), start=1
        ):
            if len(distinct_routes) >= MAX_ROUTES:
                break
            try:
                wp_data = _query_osrm(
                    [
                        (origin.lat, origin.lon),
                        (wp_lat, wp_lon),
                        (destination.lat, destination.lon),
                    ],
                    alternatives="false",
                )
            except RoutingError:
                continue

            raw_wp_route = wp_data["routes"][0]
            try:
                candidate = _parse_osrm_route(
                    raw_wp_route,
                    route_id=f"route-{len(distinct_routes) + 1}",
                    fallback_label=f"Alternate Corridor {wp_idx}",
                    is_fallback=True,
                )
            except RoutingError:
                continue

            if fastest_distance_m > 0 and (
                candidate.distance_meters > MAX_DETOUR_RATIO * fastest_distance_m
            ):
                continue

            if any(_routes_are_similar(candidate, existing) for existing in distinct_routes):
                continue

            distinct_routes.append(candidate)

    warnings: list[str] = [_TRUCK_PROFILE_WARNING]
    if len(distinct_routes) < MAX_ROUTES:
        warnings.append(
            f"Only {len(distinct_routes)} distinct route(s) available within detour limits "
            "for this origin and destination."
        )

    cache.set(
        key,
        {
            "routes": [asdict(r) for r in distinct_routes],
            "warnings": warnings,
        },
        timeout=ROUTE_CACHE_TTL_SECONDS,
    )
    return distinct_routes, warnings
