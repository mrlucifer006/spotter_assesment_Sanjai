"""Unit tests for weather risk classification and load adjustment rules."""

import math
from django.test import SimpleTestCase

from routing.constants import RISK_SCORES, RiskLevel
from routing.engine.risk import assess_checkpoint_risk


class RiskEngineBoundaryTests(SimpleTestCase):
    """Verify exact wind, rain, snow, load, and missing-data boundaries."""

    def test_wind_boundaries_light_load(self):
        cases = [
            (24.99, RiskLevel.LOW),
            (25.0, RiskLevel.MODERATE),
            (34.99, RiskLevel.MODERATE),
            (35.0, RiskLevel.HIGH),
            (44.99, RiskLevel.HIGH),
            (45.0, RiskLevel.SEVERE),
            (54.99, RiskLevel.SEVERE),
            (55.0, RiskLevel.NO_TRAVEL),
        ]
        for wind, expected in cases:
            with self.subTest(wind=wind):
                res = assess_checkpoint_risk(wind, 0.0, 0.0, load_weight_lbs=20000)
                self.assertEqual(res.risk_level, expected)
                self.assertEqual(res.risk_score, RISK_SCORES[expected])

    def test_rain_boundaries(self):
        cases = [
            (0.09, RiskLevel.LOW),
            (0.10, RiskLevel.MODERATE),
            (0.24, RiskLevel.MODERATE),
            (0.25, RiskLevel.HIGH),
            (0.49, RiskLevel.HIGH),
            (0.50, RiskLevel.SEVERE),
            (1.00, RiskLevel.SEVERE),
            (1.01, RiskLevel.NO_TRAVEL),
        ]
        for rain, expected in cases:
            with self.subTest(rain=rain):
                res = assess_checkpoint_risk(5.0, rain, 0.0, load_weight_lbs=20000)
                self.assertEqual(res.risk_level, expected)

    def test_snow_boundaries(self):
        cases = [
            (0.49, RiskLevel.LOW),
            (0.50, RiskLevel.MODERATE),
            (0.99, RiskLevel.MODERATE),
            (1.00, RiskLevel.HIGH),
            (1.99, RiskLevel.HIGH),
            (2.00, RiskLevel.SEVERE),
            (3.00, RiskLevel.SEVERE),
            (3.01, RiskLevel.NO_TRAVEL),
        ]
        for snow, expected in cases:
            with self.subTest(snow=snow):
                res = assess_checkpoint_risk(5.0, 0.0, snow, load_weight_lbs=20000)
                self.assertEqual(res.risk_level, expected)

    def test_load_weight_strict_greater_than_thresholds(self):
        # 45-54 mph + >30,000 lb -> No Travel
        at_30k = assess_checkpoint_risk(48.0, 0.0, 0.0, load_weight_lbs=30000)
        self.assertEqual(at_30k.risk_level, RiskLevel.SEVERE)
        self.assertFalse(at_30k.load_adjusted)

        over_30k = assess_checkpoint_risk(48.0, 0.0, 0.0, load_weight_lbs=30001)
        self.assertEqual(over_30k.risk_level, RiskLevel.NO_TRAVEL)
        self.assertTrue(over_30k.load_adjusted)

        # 35-44 mph + >40,000 lb -> Severe
        at_40k = assess_checkpoint_risk(38.0, 0.0, 0.0, load_weight_lbs=40000)
        self.assertEqual(at_40k.risk_level, RiskLevel.HIGH)
        self.assertFalse(at_40k.load_adjusted)

        over_40k = assess_checkpoint_risk(38.0, 0.0, 0.0, load_weight_lbs=40001)
        self.assertEqual(over_40k.risk_level, RiskLevel.SEVERE)
        self.assertTrue(over_40k.load_adjusted)

        # >=55 mph -> No Travel for any load (even 0 lb)
        zero_load_gale = assess_checkpoint_risk(55.0, 0.0, 0.0, load_weight_lbs=0)
        self.assertEqual(zero_load_gale.risk_level, RiskLevel.NO_TRAVEL)

    def test_combined_weather_takes_worst_condition(self):
        # Low wind, moderate rain, severe snow -> Severe
        res = assess_checkpoint_risk(10.0, 0.15, 2.2, load_weight_lbs=42000)
        self.assertEqual(res.risk_level, RiskLevel.SEVERE)
        self.assertEqual(res.wind_risk, RiskLevel.LOW)
        self.assertEqual(res.rain_risk, RiskLevel.MODERATE)
        self.assertEqual(res.snow_risk, RiskLevel.SEVERE)

    def test_missing_weather_never_classified_as_low(self):
        for w, r, s in [
            (None, 0.0, 0.0),
            (10.0, None, 0.0),
            (10.0, 0.0, None),
            (math.nan, 0.0, 0.0),
        ]:
            res = assess_checkpoint_risk(w, r, s, load_weight_lbs=25000)
            self.assertEqual(res.risk_level, RiskLevel.UNKNOWN)
            self.assertEqual(res.risk_score, -1)
