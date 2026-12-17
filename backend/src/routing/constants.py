"""Centralized constants for weather risk, routing, and API behavior."""

from enum import Enum


class RiskLevel(str, Enum):
    """Weather risk classification levels."""

    UNKNOWN = "UNKNOWN"
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    SEVERE = "SEVERE"
    NO_TRAVEL = "NO_TRAVEL"


RISK_SCORES: dict[RiskLevel, int] = {
    RiskLevel.UNKNOWN: -1,
    RiskLevel.LOW: 0,
    RiskLevel.MODERATE: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.SEVERE: 3,
    RiskLevel.NO_TRAVEL: 4,
}

SCORE_TO_RISK: dict[int, RiskLevel] = {score: level for level, score in RISK_SCORES.items()}

RISK_LABELS: dict[RiskLevel, str] = {
    RiskLevel.UNKNOWN: "Unknown",
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}

# Load weight thresholds (pounds, strict greater-than comparison)
LOAD_HEAVY_THRESHOLD_LBS = 30000.0
LOAD_EXTRA_HEAVY_THRESHOLD_LBS = 40000.0

# Supported checkpoint sampling intervals (miles)
ALLOWED_SAMPLE_INTERVALS = (10, 25, 50)
DEFAULT_SAMPLE_INTERVAL = 25

# Unit conversion factors
METERS_PER_MILE = 1609.344
MILES_PER_METER = 1.0 / METERS_PER_MILE

# Routing & deduplication settings
MAX_ROUTES = 3
MAX_DETOUR_RATIO = 1.65
ROUTE_SIMILARITY_THRESHOLD = 0.82

# Forecast & heatmap settings
FORECAST_DAYS = 7
SLIDER_HOURS = 49  # Hours 0 through 48 inclusive
MAX_HEATMAP_POINTS = 36
WEATHER_BATCH_SIZE = 50

# HTTP client timeouts, retries, and cache TTLs
HTTP_TIMEOUT_SECONDS = 12
HTTP_MAX_RETRIES = 2
HTTP_BACKOFF_BASE_SECONDS = 0.6

GEOCODE_CACHE_TTL_SECONDS = 86400  # 24 hours
ROUTE_CACHE_TTL_SECONDS = 1800     # 30 minutes
WEATHER_CACHE_TTL_SECONDS = 900    # 15 minutes
NOMINATIM_MIN_INTERVAL_SECONDS = 1.05
