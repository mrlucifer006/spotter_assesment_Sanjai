"""Route risk aggregation and deterministic lexicographic recommendation engine."""

from dataclasses import dataclass

from routing.constants import RISK_SCORES, SCORE_TO_RISK, RiskLevel


@dataclass(frozen=True)
class RouteSegmentRisk:
    """Risk summary for a segment between two adjacent checkpoints."""

    start_mile: float
    end_mile: float
    distance_miles: float
    start_coord: tuple[float, float]
    end_coord: tuple[float, float]
    coordinates: list[list[float]]  # [[lat, lon], ...] along route geometry
    risk_level: RiskLevel
    risk_score: int

    def to_dict(self) -> dict:
        return {
            "start_mile": round(self.start_mile, 2),
            "end_mile": round(self.end_mile, 2),
            "distance_miles": round(self.distance_miles, 2),
            "coordinates": self.coordinates,
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
        }


@dataclass
class RouteRiskSummary:
    """Aggregated route risk metrics and recommendation eligibility."""

    route_id: str
    name: str
    total_distance_miles: float
    total_duration_seconds: float
    low_miles: float
    moderate_miles: float
    high_miles: float
    severe_miles: float
    no_travel_miles: float
    unknown_miles: float
    max_risk_level: RiskLevel
    average_risk: float | None
    weather_coverage_pct: float
    has_no_travel: bool
    has_incomplete_coverage: bool
    eligible: bool
    recommended: bool = False
    delta_fastest_seconds: float = 0.0

    def to_dict(self) -> dict:
        return {
            "route_id": self.route_id,
            "name": self.name,
            "total_distance_miles": round(self.total_distance_miles, 2),
            "total_duration_seconds": round(self.total_duration_seconds),
            "low_miles": round(self.low_miles, 2),
            "moderate_miles": round(self.moderate_miles, 2),
            "high_miles": round(self.high_miles, 2),
            "severe_miles": round(self.severe_miles, 2),
            "no_travel_miles": round(self.no_travel_miles, 2),
            "unknown_miles": round(self.unknown_miles, 2),
            "max_risk_level": self.max_risk_level.value,
            "average_risk": round(self.average_risk, 4) if self.average_risk is not None else None,
            "weather_coverage_pct": round(self.weather_coverage_pct, 1),
            "has_no_travel": self.has_no_travel,
            "has_incomplete_coverage": self.has_incomplete_coverage,
            "eligible": self.eligible,
            "recommended": self.recommended,
            "delta_fastest_seconds": round(self.delta_fastest_seconds),
        }


def classify_segment_risk(start_risk: RiskLevel, end_risk: RiskLevel) -> RiskLevel:
    """Classify a route segment conservatively using its endpoints.

    If either endpoint has UNKNOWN weather, the segment is explicitly marked
    UNKNOWN rather than falling back to max(UNKNOWN, LOW) -> LOW.
    """
    if start_risk == RiskLevel.UNKNOWN or end_risk == RiskLevel.UNKNOWN:
        return RiskLevel.UNKNOWN
    max_score = max(RISK_SCORES[start_risk], RISK_SCORES[end_risk])
    return SCORE_TO_RISK[max_score]


def aggregate_route_risk(
    route_id: str,
    name: str,
    checkpoints: list[dict],
    segments: list[RouteSegmentRisk],
    total_duration_seconds: float,
    total_distance_miles: float,
) -> RouteRiskSummary:
    """Aggregate segment distances and compute distance-weighted average risk.

    Preserves unrounded floating-point values for accurate lexicographic ranking.
    """
    miles_by_risk: dict[RiskLevel, float] = {level: 0.0 for level in RiskLevel}
    weighted_risk_sum = 0.0
    known_miles = 0.0
    max_known_score = -1

    for seg in segments:
        miles_by_risk[seg.risk_level] += seg.distance_miles
        if seg.risk_level == RiskLevel.UNKNOWN:
            continue
        known_miles += seg.distance_miles
        weighted_risk_sum += seg.risk_score * seg.distance_miles
        if seg.risk_score > max_known_score:
            max_known_score = seg.risk_score

    # Also check checkpoint-level UNKNOWN/NO_TRAVEL in case of zero-length edge cases
    any_checkpoint_no_travel = any(
        cp["risk"]["risk_level"] == RiskLevel.NO_TRAVEL.value for cp in checkpoints
    )
    any_checkpoint_unknown = any(
        cp["risk"]["risk_level"] == RiskLevel.UNKNOWN.value for cp in checkpoints
    )

    unknown_miles = miles_by_risk[RiskLevel.UNKNOWN]
    no_travel_miles = miles_by_risk[RiskLevel.NO_TRAVEL]
    has_no_travel = no_travel_miles > 0.0 or any_checkpoint_no_travel
    has_incomplete_coverage = unknown_miles > 0.0 or any_checkpoint_unknown

    if total_distance_miles > 0:
        coverage_pct = max(0.0, min(100.0, (known_miles / total_distance_miles) * 100.0))
    else:
        coverage_pct = 0.0 if has_incomplete_coverage else 100.0

    # Calculate average risk ONLY when 100% of segment data is available
    average_risk: float | None = None
    if not has_incomplete_coverage and total_distance_miles > 0:
        average_risk = weighted_risk_sum / total_distance_miles

    if has_incomplete_coverage and max_known_score < RISK_SCORES[RiskLevel.NO_TRAVEL]:
        max_risk_level = (
            SCORE_TO_RISK[max_known_score]
            if max_known_score >= 0
            else RiskLevel.UNKNOWN
        )
    else:
        max_risk_level = SCORE_TO_RISK[max_known_score] if max_known_score >= 0 else RiskLevel.UNKNOWN

    eligible = (not has_no_travel) and (not has_incomplete_coverage) and (average_risk is not None)

    return RouteRiskSummary(
        route_id=route_id,
        name=name,
        total_distance_miles=total_distance_miles,
        total_duration_seconds=total_duration_seconds,
        low_miles=miles_by_risk[RiskLevel.LOW],
        moderate_miles=miles_by_risk[RiskLevel.MODERATE],
        high_miles=miles_by_risk[RiskLevel.HIGH],
        severe_miles=miles_by_risk[RiskLevel.SEVERE],
        no_travel_miles=no_travel_miles,
        unknown_miles=unknown_miles,
        max_risk_level=max_risk_level,
        average_risk=average_risk,
        weather_coverage_pct=coverage_pct,
        has_no_travel=has_no_travel,
        has_incomplete_coverage=has_incomplete_coverage,
        eligible=eligible,
    )


def _format_duration_delta(seconds: float) -> str:
    mins = round(seconds / 60.0)
    if mins <= 0:
        return "0 minutes"
    hours, rem_mins = divmod(mins, 60)
    if hours == 0:
        return f"{rem_mins} minute{'s' if rem_mins != 1 else ''}"
    if rem_mins == 0:
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{hours} hr {rem_mins} min"


def recommend_best_route(summaries: list[RouteRiskSummary]) -> dict:
    """Rank routes deterministically and return recommendation metadata.

    Priority for eligible routes (no No-Travel, 100% weather coverage):
    1. Fewest Severe miles
    2. Fewest High miles
    3. Lowest distance-weighted average risk
    4. Shortest travel time
    """
    if not summaries:
        return {
            "status": "NO_ROUTES",
            "recommended_route_id": None,
            "explanation": "No drivable routes were found between the specified locations.",
        }

    fastest_duration = min(s.total_duration_seconds for s in summaries)
    for s in summaries:
        s.recommended = False
        s.delta_fastest_seconds = max(0.0, s.total_duration_seconds - fastest_duration)

    eligible = [s for s in summaries if s.eligible]
    if not eligible:
        no_travel_routes = [s for s in summaries if s.has_no_travel]
        incomplete_only_routes = [
            s for s in summaries if s.has_incomplete_coverage and not s.has_no_travel
        ]

        if len(no_travel_routes) == len(summaries):
            return {
                "status": "ALL_NO_TRAVEL",
                "recommended_route_id": None,
                "explanation": (
                    "No safe route available. All available routes contain No Travel "
                    "conditions. Consider changing your departure time."
                ),
            }
        if no_travel_routes and incomplete_only_routes:
            return {
                "status": "MIXED_UNSAFE_AND_INCOMPLETE",
                "recommended_route_id": None,
                "explanation": (
                    f"No reliable safe route available: {len(no_travel_routes)} route(s) "
                    f"contain No Travel conditions and {len(incomplete_only_routes)} route(s) "
                    f"have incomplete weather coverage. Consider adjusting your departure time."
                ),
            }
        return {
            "status": "INCOMPLETE_COVERAGE",
            "recommended_route_id": None,
            "explanation": (
                "Unable to generate a reliable recommendation because weather forecast "
                "coverage is incomplete along all available routes."
            ),
        }

    ranked = sorted(
        eligible,
        key=lambda s: (
            s.severe_miles,
            s.high_miles,
            s.average_risk if s.average_risk is not None else float("inf"),
            s.total_duration_seconds,
            s.route_id,
        ),
    )

    best = ranked[0]
    best.recommended = True

    return {
        "status": "RECOMMENDED",
        "recommended_route_id": best.route_id,
        "explanation": _explain_choice(best, ranked[1] if len(ranked) > 1 else None, summaries),
    }


def _explain_choice(
    best: RouteRiskSummary,
    runner_up: RouteRiskSummary | None,
    summaries: list[RouteRiskSummary],
) -> str:
    """Explain the recommendation by naming the criterion that actually decided it.

    Walks the same priority order used for ranking (Severe miles, High miles,
    average risk, travel time) and reports the first one where the best route
    beats the runner-up, so a tie on weather is never presented as a weather win.
    """
    excluded = len(summaries) - len([s for s in summaries if s.eligible])
    excluded_note = (
        f" {excluded} other route(s) were excluded for No Travel conditions or missing forecasts."
        if excluded
        else ""
    )

    if runner_up is None:
        return f"It is the only route without No Travel conditions or forecast gaps.{excluded_note}"

    eps = 1e-6
    decided_by_time = False
    if best.severe_miles < runner_up.severe_miles - eps:
        reason = (
            f"It has the fewest Severe miles ({best.severe_miles:.1f} mi vs "
            f"{runner_up.severe_miles:.1f} mi on {runner_up.name})."
        )
    elif best.high_miles < runner_up.high_miles - eps:
        reason = (
            f"Severe exposure ties, and it has the fewest High-risk miles "
            f"({best.high_miles:.1f} mi vs {runner_up.high_miles:.1f} mi on {runner_up.name})."
        )
    elif (best.average_risk or 0.0) < (runner_up.average_risk or 0.0) - eps:
        reason = (
            f"Severe and High miles tie, and it has the lowest average risk "
            f"({best.average_risk:.2f} vs {runner_up.average_risk:.2f} on {runner_up.name})."
        )
    else:
        decided_by_time = True
        reason = "Weather risk ties with the alternatives, so the shortest travel time decides it."

    if best.delta_fastest_seconds >= 60:
        delta = _format_duration_delta(best.delta_fastest_seconds)
        timing = f" It adds {delta} compared with the fastest route."
    elif decided_by_time:
        timing = ""
    else:
        timing = " It is also the fastest route."

    return reason + timing + excluded_note
