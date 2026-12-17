"""Pure weather and load-based risk classification engine."""

import math
from dataclasses import dataclass

from routing.constants import (
    LOAD_EXTRA_HEAVY_THRESHOLD_LBS,
    LOAD_HEAVY_THRESHOLD_LBS,
    RISK_SCORES,
    SCORE_TO_RISK,
    RiskLevel,
)


@dataclass(frozen=True)
class RiskAssessment:
    """Result of classifying weather and load weight at a single point."""

    risk_level: RiskLevel
    risk_score: int
    risk_reasons: list[str]
    load_adjusted: bool
    wind_risk: RiskLevel
    rain_risk: RiskLevel
    snow_risk: RiskLevel

    def to_dict(self) -> dict:
        return {
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
            "risk_reasons": self.risk_reasons,
            "load_adjusted": self.load_adjusted,
            "wind_risk": self.wind_risk.value,
            "rain_risk": self.rain_risk.value,
            "snow_risk": self.snow_risk.value,
        }


def _is_valid_number(value: float | int | None) -> bool:
    return value is not None and not isinstance(value, bool) and not math.isnan(float(value))


def classify_wind(wind_mph: float) -> RiskLevel:
    """Classify base wind speed (mph) without load adjustments."""
    if wind_mph >= 55.0:
        return RiskLevel.NO_TRAVEL
    if wind_mph >= 45.0:
        return RiskLevel.SEVERE
    if wind_mph >= 35.0:
        return RiskLevel.HIGH
    if wind_mph >= 25.0:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_rain(rain_in_hr: float) -> RiskLevel:
    """Classify rainfall rate (inches/hour)."""
    if rain_in_hr > 1.00:
        return RiskLevel.NO_TRAVEL
    if rain_in_hr >= 0.50:
        return RiskLevel.SEVERE
    if rain_in_hr >= 0.25:
        return RiskLevel.HIGH
    if rain_in_hr >= 0.10:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(snow_in_hr: float) -> RiskLevel:
    """Classify snowfall rate (inches/hour)."""
    if snow_in_hr > 3.0:
        return RiskLevel.NO_TRAVEL
    if snow_in_hr >= 2.0:
        return RiskLevel.SEVERE
    if snow_in_hr >= 1.0:
        return RiskLevel.HIGH
    if snow_in_hr >= 0.5:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def assess_checkpoint_risk(
    wind_mph: float | None,
    rain_in_hr: float | None,
    snow_in_hr: float | None,
    load_weight_lbs: float,
) -> RiskAssessment:
    """Classify checkpoint weather risk incorporating truck load rules.

    Missing weather data is explicitly classified as UNKNOWN (never LOW).
    """
    if (
        not _is_valid_number(wind_mph)
        or not _is_valid_number(rain_in_hr)
        or not _is_valid_number(snow_in_hr)
    ):
        missing = []
        if not _is_valid_number(wind_mph):
            missing.append("wind speed")
        if not _is_valid_number(rain_in_hr):
            missing.append("rainfall")
        if not _is_valid_number(snow_in_hr):
            missing.append("snowfall")
        return RiskAssessment(
            risk_level=RiskLevel.UNKNOWN,
            risk_score=RISK_SCORES[RiskLevel.UNKNOWN],
            risk_reasons=[f"Missing weather forecast data ({', '.join(missing)})"],
            load_adjusted=False,
            wind_risk=RiskLevel.UNKNOWN,
            rain_risk=RiskLevel.UNKNOWN,
            snow_risk=RiskLevel.UNKNOWN,
        )

    wind = max(0.0, float(wind_mph))
    rain = max(0.0, float(rain_in_hr))
    snow = max(0.0, float(snow_in_hr))
    load = float(load_weight_lbs)

    base_wind_risk = classify_wind(wind)
    rain_risk = classify_rain(rain)
    snow_risk = classify_snow(snow)

    adjusted_wind_risk = base_wind_risk
    load_adjusted = False
    reasons: list[str] = []

    if wind >= 55.0:
        adjusted_wind_risk = RiskLevel.NO_TRAVEL
        reasons.append(f"Wind speed is {wind:.1f} mph (>=55 mph triggers No Travel for any load)")
    elif 45.0 <= wind < 55.0 and load > LOAD_HEAVY_THRESHOLD_LBS:
        adjusted_wind_risk = RiskLevel.NO_TRAVEL
        load_adjusted = True
        reasons.append(f"Wind speed is {wind:.1f} mph")
        reasons.append(f"Load ({load:,.0f} lb) exceeds 30,000 lb")
        reasons.append("Load adjustment increases wind risk to No Travel")
    elif 35.0 <= wind < 45.0 and load > LOAD_EXTRA_HEAVY_THRESHOLD_LBS:
        adjusted_wind_risk = RiskLevel.SEVERE
        load_adjusted = True
        reasons.append(f"Wind speed is {wind:.1f} mph")
        reasons.append(f"Load ({load:,.0f} lb) exceeds 40,000 lb")
        reasons.append("Load adjustment increases wind risk to Severe")
    elif base_wind_risk != RiskLevel.LOW:
        reasons.append(f"Wind speed is {wind:.1f} mph ({base_wind_risk.value.title()})")

    if rain_risk != RiskLevel.LOW:
        reasons.append(f"Rainfall is {rain:.2f} in/hr ({rain_risk.value.title()})")

    if snow_risk != RiskLevel.LOW:
        reasons.append(f"Snowfall is {snow:.2f} in/hr ({snow_risk.value.title()})")

    final_score = max(
        RISK_SCORES[adjusted_wind_risk],
        RISK_SCORES[rain_risk],
        RISK_SCORES[snow_risk],
    )
    final_level = SCORE_TO_RISK[final_score]

    if not reasons:
        reasons.append(
            f"Favorable conditions (wind {wind:.1f} mph, rain {rain:.2f} in/hr, snow {snow:.2f} in/hr)"
        )

    return RiskAssessment(
        risk_level=final_level,
        risk_score=final_score,
        risk_reasons=reasons,
        load_adjusted=load_adjusted,
        wind_risk=adjusted_wind_risk,
        rain_risk=rain_risk,
        snow_risk=snow_risk,
    )
