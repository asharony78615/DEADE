"""Institutional trend-strength scoring for DEADE."""

from __future__ import annotations

import math
from collections.abc import Mapping
from statistics import fmean
from typing import Final, Literal, TypedDict, TypeAlias, cast

from core.models import Candle
from engines.market.engine import Trend
from engines.market.multi_timeframe import Alignment
from engines.market.structure import StructureLabel

Grade: TypeAlias = Literal["A", "B", "C", "D"]
Signal: TypeAlias = Literal["STRONG_BUY", "BUY", "HOLD", "AVOID"]

_BASE_SCORE: Final = 50
_STABLE_RANGE_RATIO: Final = 0.05
_RANGE_SPIKE_MULTIPLIER: Final = 2.0
_VALID_TRENDS: Final = frozenset({"UPTREND", "DOWNTREND", "SIDEWAYS"})
_VALID_ALIGNMENTS: Final = frozenset(
    {"BULLISH_ALIGNMENT", "BEARISH_ALIGNMENT", "MIXED"}
)
_VALID_STRUCTURE_LABELS: Final = frozenset({"HH", "HL", "LH", "LL"})


class TrendScoreDetails(TypedDict):
    """Individual contributions to the final trend score."""

    alignment_score: int
    consistency_score: int
    structure_score: int
    volatility_score: int
    confidence_score: int


class TrendScoreResult(TypedDict):
    """Final trend-quality score and its decision mapping."""

    trend_score: float
    grade: Grade
    signal: Signal
    details: TrendScoreDetails


__all__ = [
    "Grade",
    "Signal",
    "TrendScoreDetails",
    "TrendScoreResult",
    "calculate_trend_score",
]


def calculate_trend_score(
    candles: list[Candle],
    mtf_result: Mapping[str, object],
) -> TrendScoreResult:
    """Calculate a deterministic 0–100 multi-timeframe trend-quality score."""

    ltf_trend = _read_trend(mtf_result, "LTF")
    mtf_trend = _read_trend(mtf_result, "MTF")
    htf_trend = _read_trend(mtf_result, "HTF")
    alignment = _read_alignment(mtf_result)

    structures = (
        _read_structure(mtf_result, "ltf_structure"),
        _read_structure(mtf_result, "mtf_structure"),
        _read_structure(mtf_result, "htf_structure"),
    )

    alignment_score = _score_alignment(alignment)
    consistency_score = _score_consistency(
        (ltf_trend, mtf_trend, htf_trend)
    )
    structure_score = _score_structure(structures)
    volatility_score = _score_volatility(candles)
    confidence_score = _score_confidence(ltf_trend, mtf_trend)

    raw_score = (
        _BASE_SCORE
        + alignment_score
        + consistency_score
        + structure_score
        + volatility_score
        + confidence_score
    )
    trend_score = float(min(100, max(0, raw_score)))
    grade = _grade_for_score(trend_score)

    details: TrendScoreDetails = {
        "alignment_score": alignment_score,
        "consistency_score": consistency_score,
        "structure_score": structure_score,
        "volatility_score": volatility_score,
        "confidence_score": confidence_score,
    }

    return {
        "trend_score": trend_score,
        "grade": grade,
        "signal": _signal_for_grade(grade),
        "details": details,
    }


def _read_trend(result: Mapping[str, object], key: str) -> Trend:
    try:
        value = result[key]
    except KeyError as exc:
        raise ValueError(
            f"Multi-timeframe result is missing required key {key!r}"
        ) from exc

    if not isinstance(value, str) or value not in _VALID_TRENDS:
        raise ValueError(
            f"Multi-timeframe result field {key!r} must be one of "
            f"{sorted(_VALID_TRENDS)}; received {value!r}"
        )
    return cast(Trend, value)


def _read_alignment(result: Mapping[str, object]) -> Alignment:
    try:
        value = result["alignment"]
    except KeyError as exc:
        raise ValueError(
            "Multi-timeframe result is missing required key 'alignment'"
        ) from exc

    if not isinstance(value, str) or value not in _VALID_ALIGNMENTS:
        raise ValueError(
            "Multi-timeframe result field 'alignment' must be one of "
            f"{sorted(_VALID_ALIGNMENTS)}; received {value!r}"
        )
    return cast(Alignment, value)


def _read_structure(
    result: Mapping[str, object],
    key: str,
) -> list[StructureLabel]:
    try:
        value = result[key]
    except KeyError as exc:
        raise ValueError(
            f"Multi-timeframe result is missing required key {key!r}"
        ) from exc

    if not isinstance(value, list):
        raise ValueError(
            f"Multi-timeframe result field {key!r} must be a list; "
            f"received {type(value).__name__}"
        )

    for index, label in enumerate(value):
        if not isinstance(label, str) or label not in _VALID_STRUCTURE_LABELS:
            raise ValueError(
                f"Invalid structure label at {key}[{index}]: {label!r}"
            )

    return cast(list[StructureLabel], value)


def _score_alignment(alignment: Alignment) -> int:
    if alignment in {"BULLISH_ALIGNMENT", "BEARISH_ALIGNMENT"}:
        return 25
    return 0


def _score_consistency(trends: tuple[Trend, Trend, Trend]) -> int:
    largest_group = max(
        trends.count("UPTREND"),
        trends.count("DOWNTREND"),
        trends.count("SIDEWAYS"),
    )
    if largest_group == 3:
        return 20
    if largest_group == 2:
        return 10
    return -15


def _score_structure(
    structures: tuple[
        list[StructureLabel],
        list[StructureLabel],
        list[StructureLabel],
    ],
) -> int:
    bullish_count = sum(
        structure.count("HH") + structure.count("HL")
        for structure in structures
    )
    bearish_count = sum(
        structure.count("LH") + structure.count("LL")
        for structure in structures
    )

    if bullish_count > bearish_count:
        return 10
    if bearish_count > bullish_count:
        return -10
    return 0


def _score_volatility(candles: list[Candle]) -> int:
    """Score range stability using scale-independent deterministic thresholds.

    Average range is measured as ``mean(high - low)``. A series is stable when
    that mean is no more than 5% of mean closing price and no individual range
    exceeds twice the average range. Empty input has no volatility evidence and
    receives a neutral score.
    """

    if not candles:
        return 0

    ranges: list[float] = []
    closes: list[float] = []

    for index, candle in enumerate(candles):
        if not all(
            math.isfinite(value)
            for value in (candle.high, candle.low, candle.close)
        ):
            raise ValueError(
                f"Candle at index {index} contains a non-finite price"
            )
        if candle.high < candle.low:
            raise ValueError(
                f"Candle at index {index} has high below low"
            )
        if candle.close <= 0:
            raise ValueError(
                f"Candle at index {index} must have a positive close"
            )

        ranges.append(candle.high - candle.low)
        closes.append(candle.close)

    average_range = fmean(ranges)
    average_close = fmean(closes)
    normalized_average_range = average_range / average_close
    has_range_spike = (
        average_range > 0
        and max(ranges) > average_range * _RANGE_SPIKE_MULTIPLIER
    )

    if (
        normalized_average_range <= _STABLE_RANGE_RATIO
        and not has_range_spike
    ):
        return 10
    return -10


def _grade_for_score(score: float) -> Grade:
    if score >= 80:
        return "A"
    if score >= 65:
        return "B"
    if score >= 45:
        return "C"
    return "D"


def _signal_for_grade(grade: Grade) -> Signal:
    if grade == "A":
        return "STRONG_BUY"
    if grade == "B":
        return "BUY"
    if grade == "C":
        return "HOLD"
    return "AVOID"


def _score_confidence(ltf_trend: Trend, mtf_trend: Trend) -> int:
    if ltf_trend == mtf_trend and ltf_trend in {
        "UPTREND",
        "DOWNTREND",
    }:
        return 15
    return 0
