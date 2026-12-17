"""Unit tests for segment aggregation and deterministic route recommendation."""

from django.test import SimpleTestCase

from routing.constants import RISK_SCORES, RiskLevel
from routing.engine.recommendation import (
    RouteRiskSummary,
    RouteSegmentRisk,
    aggregate_route_risk,
    classify_segment_risk,
    recommend_best_route,
)


def _make_summary(
    route_id: str,
    name: str,
    duration: float = 3600.0,
    distance: float = 100.0,
    severe_miles: float = 0.0,
    high_miles: float = 0.0,
    average_risk: float | None = 0.5,
    no_travel_miles: float = 0.0,
    unknown_miles: float = 0.0,
) -> RouteRiskSummary:
    has_no_travel = no_travel_miles > 0
    has_incomplete = unknown_miles > 0 or average_risk is None
    return RouteRiskSummary(
        route_id=route_id,
        name=name,
        total_distance_miles=distance,
        total_duration_seconds=duration,
        low_miles=max(0.0, distance - severe_miles - high_miles - no_travel_miles - unknown_miles),
        moderate_miles=0.0,
        high_miles=high_miles,
        severe_miles=severe_miles,
        no_travel_miles=no_travel_miles,
        unknown_miles=unknown_miles,
        max_risk_level=RiskLevel.NO_TRAVEL if has_no_travel else RiskLevel.MODERATE,
        average_risk=average_risk,
        weather_coverage_pct=100.0 if not has_incomplete else 50.0,
        has_no_travel=has_no_travel,
        has_incomplete_coverage=has_incomplete,
        eligible=(not has_no_travel) and (not has_incomplete),
    )


class RecommendationEngineTests(SimpleTestCase):
    """Verify segment UNKNOWN handling, weighted average risk, and ranking tie-breakers."""

    def test_segment_unknown_never_becomes_low(self):
        self.assertEqual(
            classify_segment_risk(RiskLevel.UNKNOWN, RiskLevel.LOW),
            RiskLevel.UNKNOWN,
        )
        self.assertEqual(
            classify_segment_risk(RiskLevel.SEVERE, RiskLevel.UNKNOWN),
            RiskLevel.UNKNOWN,
        )
        self.assertEqual(
            classify_segment_risk(RiskLevel.LOW, RiskLevel.HIGH),
            RiskLevel.HIGH,
        )

    def test_aggregate_route_distance_weighted_average_and_unknown_exclusion(self):
        checkpoints = [
            {"risk": {"risk_level": "LOW"}},
            {"risk": {"risk_level": "HIGH"}},
            {"risk": {"risk_level": "LOW"}},
        ]
        segments = [
            RouteSegmentRisk(0, 25, 25.0, (0, 0), (0, 1), [[0, 0], [0, 1]], RiskLevel.HIGH, 2),
            RouteSegmentRisk(25, 75, 50.0, (0, 1), (0, 2), [[0, 1], [0, 2]], RiskLevel.HIGH, 2),
            RouteSegmentRisk(75, 100, 25.0, (0, 2), (0, 3), [[0, 2], [0, 3]], RiskLevel.LOW, 0),
        ]
        summary = aggregate_route_risk("r1", "Route A", checkpoints, segments, 5400, 100.0)
        # (25*2 + 50*2 + 25*0) / 100 = 150 / 100 = 1.5
        self.assertAlmostEqual(summary.average_risk, 1.5, places=6)
        self.assertTrue(summary.eligible)

        # Now mark one segment UNKNOWN -> average_risk must be None and route ineligible
        segments_unknown = [
            RouteSegmentRisk(0, 25, 25.0, (0, 0), (0, 1), [[0, 0], [0, 1]], RiskLevel.UNKNOWN, -1),
            RouteSegmentRisk(25, 100, 75.0, (0, 1), (0, 3), [[0, 1], [0, 3]], RiskLevel.LOW, 0),
        ]
        checkpoints_unknown = [
            {"risk": {"risk_level": "UNKNOWN"}},
            {"risk": {"risk_level": "LOW"}},
        ]
        summary_unk = aggregate_route_risk("r2", "Route B", checkpoints_unknown, segments_unknown, 5400, 100.0)
        self.assertIsNone(summary_unk.average_risk)
        self.assertTrue(summary_unk.has_incomplete_coverage)
        self.assertFalse(summary_unk.eligible)
        self.assertEqual(summary_unk.weather_coverage_pct, 75.0)

    def test_recommendation_priority_tie_breakers(self):
        # 1. Fewest Severe miles wins even if slower and higher avg risk
        r1 = _make_summary("r1", "Route A", duration=3000, severe_miles=10.0, high_miles=0.0, average_risk=0.2)
        r2 = _make_summary("r2", "Route B", duration=4500, severe_miles=0.0, high_miles=25.0, average_risk=0.8)
        res = recommend_best_route([r1, r2])
        self.assertEqual(res["recommended_route_id"], "r2")
        self.assertTrue(r2.recommended)
        self.assertFalse(r1.recommended)

        # 2. Tied Severe miles -> Fewest High miles wins
        r3 = _make_summary("r3", "Route C", duration=3000, severe_miles=0.0, high_miles=20.0, average_risk=0.4)
        r4 = _make_summary("r4", "Route D", duration=4200, severe_miles=0.0, high_miles=10.0, average_risk=0.9)
        res2 = recommend_best_route([r3, r4])
        self.assertEqual(res2["recommended_route_id"], "r4")

        # 3. Tied Severe & High -> Lowest average risk wins
        r5 = _make_summary("r5", "Route E", duration=3000, severe_miles=0.0, high_miles=10.0, average_risk=0.75)
        r6 = _make_summary("r6", "Route F", duration=3900, severe_miles=0.0, high_miles=10.0, average_risk=0.50)
        res3 = recommend_best_route([r5, r6])
        self.assertEqual(res3["recommended_route_id"], "r6")

        # 4. Tied Severe, High, and avg risk -> Shortest travel time wins
        r7 = _make_summary("r7", "Route G", duration=4000, severe_miles=0.0, high_miles=10.0, average_risk=0.50)
        r8 = _make_summary("r8", "Route H", duration=3500, severe_miles=0.0, high_miles=10.0, average_risk=0.50)
        res4 = recommend_best_route([r7, r8])
        self.assertEqual(res4["recommended_route_id"], "r8")

    def test_all_no_travel_vs_incomplete_vs_mixed_messages(self):
        nt1 = _make_summary("r1", "Route A", no_travel_miles=25.0)
        nt2 = _make_summary("r2", "Route B", no_travel_miles=10.0)
        res_all_nt = recommend_best_route([nt1, nt2])
        self.assertEqual(res_all_nt["status"], "ALL_NO_TRAVEL")
        self.assertIsNone(res_all_nt["recommended_route_id"])
        self.assertIn("No Travel", res_all_nt["explanation"])

        inc1 = _make_summary("r1", "Route A", average_risk=None, unknown_miles=25.0)
        inc2 = _make_summary("r2", "Route B", average_risk=None, unknown_miles=50.0)
        res_inc = recommend_best_route([inc1, inc2])
        self.assertEqual(res_inc["status"], "INCOMPLETE_COVERAGE")
        self.assertNotIn("unsafe", res_inc["explanation"].lower())

        # Mixed: one No Travel, one Incomplete Coverage -> explain both, do NOT claim all unsafe
        res_mixed = recommend_best_route([nt1, inc1])
        self.assertEqual(res_mixed["status"], "MIXED_UNSAFE_AND_INCOMPLETE")
        self.assertIn("No Travel", res_mixed["explanation"])
        self.assertIn("incomplete weather coverage", res_mixed["explanation"])
        self.assertNotIn("all available routes contain no travel", res_mixed["explanation"].lower())


class RecommendationExplanationTests(SimpleTestCase):
    """The explanation must name the criterion that actually decided the ranking."""

    def test_severe_miles_decide(self):
        res = recommend_best_route([
            _make_summary("a", "Route A", severe_miles=0.0, duration=4000),
            _make_summary("b", "Route B", severe_miles=12.0, duration=3600),
        ])
        self.assertEqual(res["recommended_route_id"], "a")
        self.assertIn("fewest Severe miles", res["explanation"])
        self.assertIn("compared with the fastest route", res["explanation"])

    def test_high_miles_decide_when_severe_ties(self):
        res = recommend_best_route([
            _make_summary("a", "Route A", high_miles=5.0),
            _make_summary("b", "Route B", high_miles=20.0),
        ])
        self.assertEqual(res["recommended_route_id"], "a")
        self.assertIn("fewest High-risk miles", res["explanation"])

    def test_average_risk_decides_when_severe_and_high_tie(self):
        res = recommend_best_route([
            _make_summary("a", "Route A", average_risk=0.2),
            _make_summary("b", "Route B", average_risk=0.6),
        ])
        self.assertIn("lowest average risk", res["explanation"])

    def test_travel_time_decides_full_weather_tie(self):
        res = recommend_best_route([
            _make_summary("a", "Route A", average_risk=0.0, duration=3000),
            _make_summary("b", "Route B", average_risk=0.0, duration=3600),
        ])
        self.assertEqual(res["recommended_route_id"], "a")
        self.assertIn("shortest travel time", res["explanation"])
        self.assertNotIn("lowest average risk", res["explanation"])
