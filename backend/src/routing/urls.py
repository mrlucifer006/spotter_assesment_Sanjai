"""URL routing for the weather-aware truck routing API."""

from django.urls import path

from routing.views import analyze_routes_view, health_view, suggest_locations_view

urlpatterns = [
    path("health/", health_view, name="health"),
    path("locations/suggest/", suggest_locations_view, name="suggest-locations"),
    path("routes/analyze/", analyze_routes_view, name="analyze-routes"),
]
