"""External API clients and route/checkpoint/weather service helpers."""

from routing.services.checkpoints import haversine_miles, sample_route_checkpoints
from routing.services.geocoding import (
    GeocodedLocation,
    GeocodingError,
    geocode_location,
)
from routing.services.http_client import ExternalServiceError, request_json
from routing.services.routing import RouteOption, RoutingError, fetch_distinct_routes
from routing.services.weather import (
    HourlyWeatherGrid,
    WeatherError,
    fetch_weather_for_points,
    lookup_weather_at_time,
)

__all__ = [
    "ExternalServiceError",
    "GeocodedLocation",
    "GeocodingError",
    "HourlyWeatherGrid",
    "RouteOption",
    "RoutingError",
    "WeatherError",
    "fetch_distinct_routes",
    "fetch_weather_for_points",
    "geocode_location",
    "haversine_miles",
    "lookup_weather_at_time",
    "request_json",
    "sample_route_checkpoints",
]
