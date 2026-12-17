"""Input payload validation and DST-aware departure datetime resolution."""

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from routing.constants import ALLOWED_SAMPLE_INTERVALS, DEFAULT_SAMPLE_INTERVAL

MAX_LOAD_WEIGHT_LBS = 200_000.0
PAST_DEPARTURE_GRACE_MINUTES = 15


class ValidationError(Exception):
    """Raised when request payload validation fails."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


def _normalize_location_text(value: str) -> str:
    return " ".join(value.strip().lower().split())


def validate_analyze_payload(payload: dict) -> dict:
    """Validate and normalize POST /api/routes/analyze/ JSON input."""
    if not isinstance(payload, dict):
        raise ValidationError("Request payload must be a JSON object.")

    raw_origin = payload.get("origin")
    if not isinstance(raw_origin, str) or not raw_origin.strip():
        raise ValidationError("Origin location is required.", field="origin")
    origin = raw_origin.strip()

    raw_destination = payload.get("destination")
    if not isinstance(raw_destination, str) or not raw_destination.strip():
        raise ValidationError("Destination location is required.", field="destination")
    destination = raw_destination.strip()

    if _normalize_location_text(origin) == _normalize_location_text(destination):
        raise ValidationError(
            "Origin and destination must be different locations.",
            field="destination",
        )

    raw_departure = payload.get("departure_time")
    if not isinstance(raw_departure, str) or not raw_departure.strip():
        raise ValidationError("Departure time is required.", field="departure_time")
    departure_time = raw_departure.strip()
    try:
        parsed_departure = datetime.fromisoformat(departure_time)
    except ValueError as exc:
        raise ValidationError(
            "Departure time must be a valid ISO 8601 datetime.",
            field="departure_time",
        ) from exc

    if parsed_departure.tzinfo is not None:
        earliest_allowed = datetime.now(timezone.utc) - timedelta(
            minutes=PAST_DEPARTURE_GRACE_MINUTES
        )
        if parsed_departure.astimezone(timezone.utc) < earliest_allowed:
            raise ValidationError(
                "Departure time cannot be more than 15 minutes in the past.",
                field="departure_time",
            )

    raw_load = payload.get("load_weight")
    if raw_load is None or isinstance(raw_load, bool):
        raise ValidationError(
            "Load weight must be a number between 0 and 200,000 lb.",
            field="load_weight",
        )
    try:
        load_weight = float(raw_load)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "Load weight must be a number between 0 and 200,000 lb.",
            field="load_weight",
        ) from exc

    if not math.isfinite(load_weight) or load_weight < 0.0 or load_weight > MAX_LOAD_WEIGHT_LBS:
        raise ValidationError(
            "Load weight must be between 0 and 200,000 lb.",
            field="load_weight",
        )

    raw_interval = payload.get("interval_miles", DEFAULT_SAMPLE_INTERVAL)
    if raw_interval is None:
        interval_miles = DEFAULT_SAMPLE_INTERVAL
    elif isinstance(raw_interval, bool):
        raise ValidationError(
            "Interval miles must be 10, 25, or 50.",
            field="interval_miles",
        )
    elif isinstance(raw_interval, int):
        interval_miles = raw_interval
    elif isinstance(raw_interval, float) and raw_interval.is_integer():
        interval_miles = int(raw_interval)
    elif isinstance(raw_interval, str) and raw_interval.strip().isdigit():
        interval_miles = int(raw_interval.strip())
    else:
        raise ValidationError(
            "Interval miles must be 10, 25, or 50.",
            field="interval_miles",
        )

    if interval_miles not in ALLOWED_SAMPLE_INTERVALS:
        raise ValidationError(
            "Interval miles must be 10, 25, or 50.",
            field="interval_miles",
        )

    return {
        "origin": origin,
        "destination": destination,
        "departure_time": departure_time,
        "load_weight": load_weight,
        "interval_miles": interval_miles,
    }


def resolve_departure_datetime(
    departure_str: str,
    origin_timezone: str,
) -> tuple[datetime, str, list[str]]:
    """Parse an ISO 8601 departure string, resolve naive times in origin_timezone, and enforce DST/past rules."""
    if not isinstance(departure_str, str) or not departure_str.strip():
        raise ValidationError("Departure time is required.", field="departure_time")

    try:
        parsed = datetime.fromisoformat(departure_str.strip())
    except ValueError as exc:
        raise ValidationError(
            "Departure time must be a valid ISO 8601 datetime.",
            field="departure_time",
        ) from exc

    warnings: list[str] = []
    tz_name = origin_timezone or "UTC"
    try:
        origin_tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz_name = "UTC"
        origin_tz = ZoneInfo("UTC")
        warnings.append(
            f"Unrecognized origin timezone '{origin_timezone}'; defaulting to UTC."
        )

    if parsed.tzinfo is not None:
        departure_utc = parsed.astimezone(timezone.utc)
    else:
        dt_0 = parsed.replace(tzinfo=origin_tz, fold=0)
        roundtrip_local = dt_0.astimezone(timezone.utc).astimezone(origin_tz)
        if roundtrip_local.replace(tzinfo=None) != parsed:
            raise ValidationError(
                "The selected departure time does not exist in the origin timezone due to a Daylight Saving Time transition.",
                field="departure_time",
            )

        dt_1 = parsed.replace(tzinfo=origin_tz, fold=1)
        utc_0 = dt_0.astimezone(timezone.utc)
        utc_1 = dt_1.astimezone(timezone.utc)
        if utc_0 != utc_1:
            warnings.append(
                f"Departure time {parsed.strftime('%Y-%m-%d %H:%M')} is ambiguous in {tz_name} "
                "due to a Daylight Saving Time fall-back transition; using the first occurrence (fold=0)."
            )
        departure_utc = utc_0

    earliest_allowed = datetime.now(timezone.utc) - timedelta(minutes=PAST_DEPARTURE_GRACE_MINUTES)
    if departure_utc < earliest_allowed:
        raise ValidationError(
            "Departure time cannot be more than 15 minutes in the past.",
            field="departure_time",
        )

    return departure_utc, tz_name, warnings
