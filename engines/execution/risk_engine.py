"""Deterministic position-risk sizing for DEADE."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, TypeAlias

RiskLevel: TypeAlias = Literal["LOW", "MEDIUM", "HIGH", "NO_TRADE"]

__all__ = ["RiskLevel", "RiskResult", "risk_engine"]


@dataclass(frozen=True, slots=True)
class RiskResult:
    """Capital-at-risk calculation for a single prospective trade.

    ``risk_percent`` is represented as a decimal fraction, so ``0.02`` means
    two percent.
    """

    risk_level: RiskLevel
    risk_percent: float
    position_size: float
    confidence_factor: float


def risk_engine(
    final_score: float,
    available_capital: float,
) -> RiskResult:
    """Scale capital at risk using the final fusion score."""

    score = _validated_score(final_score)
    capital = _validated_capital(available_capital)

    if score >= 80.0:
        risk_level: RiskLevel = "LOW"
        risk_percent = 0.02
    elif score >= 65.0:
        risk_level = "MEDIUM"
        risk_percent = 0.015
    elif score >= 45.0:
        risk_level = "HIGH"
        risk_percent = 0.01
    else:
        risk_level = "NO_TRADE"
        risk_percent = 0.0

    confidence_factor = score / 100.0
    position_size = capital * risk_percent * confidence_factor

    return RiskResult(
        risk_level=risk_level,
        risk_percent=risk_percent,
        position_size=position_size,
        confidence_factor=confidence_factor,
    )


def _validated_score(value: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("final_score must be a finite number")

    score = float(value)
    if not 0.0 <= score <= 100.0:
        raise ValueError(
            f"final_score must be between 0 and 100; received {score}"
        )
    return score


def _validated_capital(value: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("available_capital must be a finite number")

    capital = float(value)
    if capital < 0.0:
        raise ValueError(
            f"available_capital cannot be negative; received {capital}"
        )
    return capital
