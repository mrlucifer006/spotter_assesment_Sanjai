"""Django REST views for route weather risk analysis and health check."""

import json
import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from routing.services.analysis import analyze_routes
from routing.services.geocoding import GeocodingError, suggest_locations
from routing.services.routing import RoutingError
from routing.services.weather import WeatherError
from routing.validators import ValidationError, validate_analyze_payload

logger = logging.getLogger(__name__)

_VALID_ERROR_STATUSES = {400, 404, 429, 502, 503, 504}


def _normalize_status_code(status_code: int | None, default: int = 502) -> int:
    if isinstance(status_code, int) and status_code in _VALID_ERROR_STATUSES:
        return status_code
    return default


@require_GET
def health_view(request):
    """Health check endpoint."""
    return JsonResponse({"status": "ok"}, status=200)


@require_GET
def suggest_locations_view(request):
    """Return city/state autocomplete suggestions from Open-Meteo Geocoding."""
    query = request.GET.get("q", "")
    suggestions = suggest_locations(query, limit=8)
    return JsonResponse({"suggestions": suggestions}, status=200)


@csrf_exempt
@require_POST
def analyze_routes_view(request):
    """Analyze weather risk across distinct routes between origin and destination."""
    try:
        raw_body = request.body.decode("utf-8") if request.body else "{}"
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse(
            {"error": "Invalid JSON request body.", "code": "INVALID_JSON"},
            status=400,
        )

    try:
        validated = validate_analyze_payload(payload)
        result = analyze_routes(validated)
        return JsonResponse(result, status=200)
    except ValidationError as exc:
        body: dict = {"error": exc.message, "code": "VALIDATION_ERROR"}
        if exc.field:
            body["field"] = exc.field
        return JsonResponse(body, status=400)
    except GeocodingError as exc:
        status = _normalize_status_code(getattr(exc, "status_code", None), default=404)
        body = {
            "error": exc.message,
            "code": getattr(exc, "code", "GEOCODING_ERROR"),
        }
        candidates = getattr(exc, "candidates", None)
        if candidates:
            body["candidates"] = candidates
        return JsonResponse(body, status=status)
    except RoutingError as exc:
        status = _normalize_status_code(getattr(exc, "status_code", None), default=502)
        return JsonResponse(
            {
                "error": exc.message,
                "code": getattr(exc, "code", "ROUTING_ERROR"),
            },
            status=status,
        )
    except WeatherError as exc:
        status = _normalize_status_code(getattr(exc, "status_code", None), default=502)
        return JsonResponse(
            {
                "error": exc.message,
                "code": "WEATHER_ERROR",
            },
            status=status,
        )
    except Exception:
        logger.exception("Unhandled error during route analysis")
        return JsonResponse(
            {
                "error": "An unexpected error occurred while analyzing routes.",
                "code": "INTERNAL_ERROR",
            },
            status=500,
        )
