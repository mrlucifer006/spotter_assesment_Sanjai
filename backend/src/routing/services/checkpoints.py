"""Route checkpoint sampling and segment-based ETA interpolation."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from routing.constants import METERS_PER_MILE, MILES_PER_METER

if TYPE_CHECKING:
    from routing.services.routing import RouteOption

_EARTH_RADIUS_MILES = 6371008.8 * MILES_PER_METER


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in statute miles between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return _EARTH_RADIUS_MILES * c


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def sample_route_checkpoints(
    route: RouteOption,
    interval_miles: int,
    departure_utc: datetime,
) -> list[dict]:
    """Sample checkpoints along a route at fixed mile intervals plus exact destination.

    Interpolates position (lat, lon) and elapsed travel time linearly within each
    road segment so variable segment speeds are preserved accurately.
    """
    if interval_miles <= 0:
        raise ValueError("interval_miles must be a positive integer.")

    coords = route.coordinates
    seg_dists = route.segment_distances_m
    seg_durs = route.segment_durations_s

    if len(coords) < 2:
        raise ValueError("Route must contain at least two coordinates.")
    if len(coords) - 1 != len(seg_dists) or len(seg_dists) != len(seg_durs):
        raise ValueError(
            "Route coordinates and segment annotations must maintain 1-to-1 alignment."
        )

    dep_utc = _ensure_utc(departure_utc)

    raw_dist_sum = sum(float(d) for d in seg_dists)
    raw_dur_sum = sum(float(t) for t in seg_durs)

    dist_scale = (
        float(route.distance_meters) / raw_dist_sum if raw_dist_sum > 0.0 else 1.0
    )
    dur_scale = (
        float(route.duration_seconds) / raw_dur_sum if raw_dur_sum > 0.0 else 1.0
    )

    seg_miles = [max(0.0, float(d) * dist_scale * MILES_PER_METER) for d in seg_dists]
    seg_secs = [max(0.0, float(t) * dur_scale) for t in seg_durs]

    total_miles = max(0.0, float(route.distance_meters) / METERS_PER_MILE)
    total_secs = max(0.0, float(route.duration_seconds))

    targets: list[float] = [0.0]
    next_mile = float(interval_miles)
    while next_mile < total_miles - 1e-6:
        targets.append(next_mile)
        next_mile += float(interval_miles)
    if total_miles > 1e-6:
        targets.append(total_miles)

    checkpoints: list[dict] = []
    n_segs = len(seg_miles)
    seg_idx = 0
    cum_miles = 0.0
    cum_secs = 0.0

    for idx, target_mile in enumerate(targets):
        if target_mile <= 0.0:
            lat = float(coords[0][0])
            lon = float(coords[0][1])
            elapsed = 0.0
        elif target_mile >= total_miles - 1e-9:
            lat = float(coords[-1][0])
            lon = float(coords[-1][1])
            elapsed = total_secs
        else:
            while seg_idx < n_segs - 1 and cum_miles + seg_miles[seg_idx] < target_mile:
                cum_miles += seg_miles[seg_idx]
                cum_secs += seg_secs[seg_idx]
                seg_idx += 1

            d_seg = seg_miles[seg_idx]
            frac = (target_mile - cum_miles) / d_seg if d_seg > 0.0 else 0.0
            frac = max(0.0, min(1.0, frac))

            lat1, lon1 = coords[seg_idx]
            lat2, lon2 = coords[seg_idx + 1]
            lat = float(lat1) + frac * (float(lat2) - float(lat1))
            lon = float(lon1) + frac * (float(lon2) - float(lon1))
            elapsed = cum_secs + frac * seg_secs[seg_idx]

        checkpoints.append(
            {
                "index": idx,
                "lat": lat,
                "lon": lon,
                "mile": round(float(target_mile), 6),
                "elapsed_seconds": float(elapsed),
                "eta_utc": dep_utc + timedelta(seconds=float(elapsed)),
            }
        )

    return checkpoints
