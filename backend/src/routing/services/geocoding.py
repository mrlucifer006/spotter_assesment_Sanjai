"""Location geocoding service with caching, Open-Meteo primary, and Nominatim fallback."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.core.cache import cache

from routing.constants import GEOCODE_CACHE_TTL_SECONDS, NOMINATIM_MIN_INTERVAL_SECONDS
from routing.services.http_client import ExternalServiceError, request_json

_COORD_PATTERN = re.compile(
    r"^\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*$"
)

_nominatim_lock = threading.Lock()
_last_nominatim_request_ts: float = 0.0

_REGION_ABBREVS: dict[str, str] = {
    # US states & DC
    "AL": "alabama",
    "AK": "alaska",
    "AZ": "arizona",
    "AR": "arkansas",
    "CA": "california",
    "CO": "colorado",
    "CT": "connecticut",
    "DE": "delaware",
    "DC": "district of columbia",
    "FL": "florida",
    "GA": "georgia",
    "HI": "hawaii",
    "ID": "idaho",
    "IL": "illinois",
    "IN": "indiana",
    "IA": "iowa",
    "KS": "kansas",
    "KY": "kentucky",
    "LA": "louisiana",
    "ME": "maine",
    "MD": "maryland",
    "MA": "massachusetts",
    "MI": "michigan",
    "MN": "minnesota",
    "MS": "mississippi",
    "MO": "missouri",
    "MT": "montana",
    "NE": "nebraska",
    "NV": "nevada",
    "NH": "new hampshire",
    "NJ": "new jersey",
    "NM": "new mexico",
    "NY": "new york",
    "NC": "north carolina",
    "ND": "north dakota",
    "OH": "ohio",
    "OK": "oklahoma",
    "OR": "oregon",
    "PA": "pennsylvania",
    "RI": "rhode island",
    "SC": "south carolina",
    "SD": "south dakota",
    "TN": "tennessee",
    "TX": "texas",
    "UT": "utah",
    "VT": "vermont",
    "VA": "virginia",
    "WA": "washington",
    "WV": "west virginia",
    "WI": "wisconsin",
    "WY": "wyoming",
    # Canadian provinces & territories
    "AB": "alberta",
    "BC": "british columbia",
    "MB": "manitoba",
    "NB": "new brunswick",
    "NL": "newfoundland and labrador",
    "NS": "nova scotia",
    "NT": "northwest territories",
    "NU": "nunavut",
    "ON": "ontario",
    "PE": "prince edward island",
    "QC": "quebec",
    "SK": "saskatchewan",
    "YT": "yukon",
}

_COUNTRY_ALIASES: dict[str, set[str]] = {
    "US": {"us", "usa", "united states", "united states of america"},
    "USA": {"us", "usa", "united states", "united states of america"},
    "UNITED STATES": {"us", "usa", "united states", "united states of america"},
    "CA": {"ca", "can", "canada"},
    "CAN": {"ca", "can", "canada"},
    "CANADA": {"ca", "can", "canada"},
    "MX": {"mx", "mex", "mexico"},
    "MEX": {"mx", "mex", "mexico"},
    "MEXICO": {"mx", "mex", "mexico"},
    "UK": {"gb", "uk", "united kingdom"},
    "GB": {"gb", "uk", "united kingdom"},
}


@dataclass(frozen=True)
class GeocodedLocation:
    """Normalized geocoded location with IANA timezone."""

    query: str
    display_name: str
    lat: float
    lon: float
    timezone: str

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "display_name": self.display_name,
            "lat": self.lat,
            "lon": self.lon,
            "timezone": self.timezone,
        }


class GeocodingError(Exception):
    """Raised when location geocoding fails or yields no results."""

    def __init__(
        self,
        message: str,
        code: str = "NOT_FOUND",
        status_code: int = 400,
        candidates: list[dict] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.candidates = candidates or []


def _cache_key(normalized_query: str) -> str:
    digest = hashlib.sha256(normalized_query.encode("utf-8")).hexdigest()
    return f"geocode:v1:{digest}"


def _resolve_timezone(lat: float, lon: float) -> str:
    """Resolve IANA timezone string for coordinates via Open-Meteo Forecast."""
    url = f"{settings.WEATHER_BASE_URL}/forecast"
    try:
        data = request_json(
            "GET",
            url,
            params={
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "timezone": "auto",
                "forecast_days": 1,
            },
        )
    except ExternalServiceError:
        return "UTC"
    if isinstance(data, dict):
        tz = data.get("timezone")
        if isinstance(tz, str) and tz.strip():
            return tz.strip()
    return "UTC"


def _candidate_matches_qualifiers(candidate: dict[str, Any], qualifiers: list[str]) -> bool:
    if not qualifiers:
        return True

    fields = {
        str(candidate.get(key)).strip().lower()
        for key in ("admin1", "admin2", "admin3", "country", "country_code")
        if candidate.get(key)
    }
    if not fields:
        return False

    for raw_q in qualifiers:
        q_upper = raw_q.strip().upper()
        q_lower = raw_q.strip().lower()
        candidates_for_q = {q_lower}
        if q_upper in _REGION_ABBREVS:
            candidates_for_q.add(_REGION_ABBREVS[q_upper])
        if q_upper in _COUNTRY_ALIASES:
            candidates_for_q.update(_COUNTRY_ALIASES[q_upper])

        if not (fields & candidates_for_q):
            return False

    return True


def _format_open_meteo_display_name(result: dict[str, Any], fallback: str) -> str:
    parts: list[str] = []
    for key in ("name", "admin1", "country"):
        val = result.get(key)
        if isinstance(val, str):
            val = val.strip()
            if val and val not in parts:
                parts.append(val)
    return ", ".join(parts) if parts else fallback


def _search_open_meteo(name: str) -> list[dict[str, Any]]:
    url = f"{settings.GEOCODING_BASE_URL}/search"
    data = request_json(
        "GET",
        url,
        params={
            "name": name,
            "count": 5,
            "language": "en",
            "format": "json",
        },
    )
    if isinstance(data, dict):
        results = data.get("results")
        if isinstance(results, list):
            return results
    return []


def _geocode_via_open_meteo(query: str) -> GeocodedLocation | None:
    parts = [p.strip() for p in query.split(",") if p.strip()]
    qualifiers = parts[1:] if len(parts) > 1 else []

    results = _search_open_meteo(query)
    if not results and len(parts) > 1:
        results = _search_open_meteo(parts[0])

    if not results:
        return None

    matched: dict[str, Any] | None = None
    if qualifiers:
        for item in results:
            if _candidate_matches_qualifiers(item, qualifiers):
                matched = item
                break
        if matched is None:
            return None
    else:
        matched = results[0]

    lat = float(matched["latitude"])
    lon = float(matched["longitude"])
    tz = matched.get("timezone")
    if not isinstance(tz, str) or not tz.strip():
        tz = _resolve_timezone(lat, lon)

    return GeocodedLocation(
        query=query,
        display_name=_format_open_meteo_display_name(matched, query),
        lat=lat,
        lon=lon,
        timezone=tz.strip(),
    )


def _geocode_via_nominatim(query: str) -> GeocodedLocation | None:
    global _last_nominatim_request_ts

    url = f"{settings.NOMINATIM_BASE_URL}/search"
    with _nominatim_lock:
        now = time.monotonic()
        if _last_nominatim_request_ts > 0.0:
            elapsed = now - _last_nominatim_request_ts
            if elapsed < NOMINATIM_MIN_INTERVAL_SECONDS:
                time.sleep(NOMINATIM_MIN_INTERVAL_SECONDS - elapsed)
        try:
            data = request_json(
                "GET",
                url,
                params={"q": query, "format": "json", "limit": 5},
                headers={"User-Agent": settings.NOMINATIM_USER_AGENT},
            )
        finally:
            _last_nominatim_request_ts = time.monotonic()

    if not isinstance(data, list) or not data:
        return None

    top = data[0]
    lat = float(top["lat"])
    lon = float(top["lon"])
    display_name = str(top.get("display_name") or query).strip()
    tz = _resolve_timezone(lat, lon)

    return GeocodedLocation(
        query=query,
        display_name=display_name,
        lat=lat,
        lon=lon,
        timezone=tz,
    )


def geocode_location(query: str) -> GeocodedLocation:
    """Resolve a city/address or 'lat, lon' string into a GeocodedLocation."""
    if not isinstance(query, str) or not query.strip():
        raise GeocodingError(
            "Location query cannot be empty.",
            code="NOT_FOUND",
            status_code=400,
        )

    cleaned = re.sub(r"\s+", " ", query.strip())
    key = _cache_key(cleaned.lower())
    cached = cache.get(key)
    if isinstance(cached, dict):
        return GeocodedLocation(
            query=query,
            display_name=cached["display_name"],
            lat=cached["lat"],
            lon=cached["lon"],
            timezone=cached["timezone"],
        )

    coord_match = _COORD_PATTERN.match(cleaned)
    if coord_match:
        lat = float(coord_match.group(1))
        lon = float(coord_match.group(2))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise GeocodingError(
                f"Coordinates out of range: {cleaned}",
                code="INVALID_COORDINATES",
                status_code=400,
            )
        try:
            tz = _resolve_timezone(lat, lon)
        except ExternalServiceError as exc:
            raise GeocodingError(
                f"Failed to resolve timezone for coordinates: {exc.message}",
                code="PROVIDER_ERROR",
                status_code=502,
            ) from exc

        location = GeocodedLocation(
            query=query,
            display_name=f"{lat:.4f}, {lon:.4f}",
            lat=lat,
            lon=lon,
            timezone=tz,
        )
        cache.set(key, location.to_dict(), timeout=GEOCODE_CACHE_TTL_SECONDS)
        return location

    primary_error: ExternalServiceError | None = None
    location: GeocodedLocation | None = None

    try:
        location = _geocode_via_open_meteo(cleaned)
    except ExternalServiceError as exc:
        primary_error = exc

    if location is None:
        try:
            location = _geocode_via_nominatim(cleaned)
        except ExternalServiceError as exc:
            raise GeocodingError(
                f"Geocoding provider error: {exc.message}",
                code="PROVIDER_ERROR",
                status_code=502,
            ) from exc

    if location is None:
        if primary_error is not None:
            raise GeocodingError(
                f"Geocoding provider error: {primary_error.message}",
                code="PROVIDER_ERROR",
                status_code=502,
            ) from primary_error
        raise GeocodingError(
            f"Location not found: {cleaned}",
            code="NOT_FOUND",
            status_code=400,
        )

    cache.set(key, location.to_dict(), timeout=GEOCODE_CACHE_TTL_SECONDS)
    return location


def suggest_locations(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Return city/state autocomplete suggestions via Open-Meteo Geocoding API (cached).

    Never queries Nominatim so public Nominatim autocomplete restrictions are respected.
    """
    if not isinstance(query, str):
        return []
    cleaned = re.sub(r"\s+", " ", query.strip())
    if len(cleaned) < 2:
        return []

    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    search_term = parts[0] if parts else cleaned
    qualifiers = parts[1:] if len(parts) > 1 else []

    cache_key = f"suggest:v1:{hashlib.sha256(cleaned.lower().encode('utf-8')).hexdigest()}"
    cached = cache.get(cache_key)
    if isinstance(cached, list):
        return cached[:limit]

    url = f"{settings.GEOCODING_BASE_URL}/search"
    try:
        data = request_json(
            "GET",
            url,
            params={
                "name": search_term,
                "count": max(limit, 10),
                "language": "en",
                "format": "json",
            },
        )
    except ExternalServiceError:
        return []

    raw_results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(raw_results, list):
        return []

    suggestions: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        if qualifiers and not _candidate_matches_qualifiers(item, qualifiers):
            continue
        label = _format_open_meteo_display_name(item, search_term)
        if label in seen_labels:
            continue
        seen_labels.add(label)
        suggestions.append(
            {
                "label": label,
                "city": str(item.get("name") or "").strip(),
                "state": str(item.get("admin1") or "").strip(),
                "country": str(item.get("country") or "").strip(),
                "country_code": str(item.get("country_code") or "").strip(),
                "lat": float(item["latitude"]),
                "lon": float(item["longitude"]),
                "timezone": str(item.get("timezone") or "UTC").strip(),
            }
        )
        if len(suggestions) >= limit:
            break

    cache.set(cache_key, suggestions, timeout=GEOCODE_CACHE_TTL_SECONDS)
    return suggestions
