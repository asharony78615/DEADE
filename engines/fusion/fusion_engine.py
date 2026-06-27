"""Evidence fusion for DEADE institutional trading decisions."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Final, Literal, TypedDict, TypeAlias, cast

from core.models import Candle
from engines.market.engine import Trend
from engines.market.multi_timeframe import Alignment, MultiTimeframeResult
from engines.market.scoring_v2 import TrendScoreResult
from engines.smartmoney.liquidity_engine import Regime, SmartMoneyResult

Decision: TypeAlias = Literal["STRONG_BUY", "BUY", "HOLD", "AVOID"]

_TREND_WEIGHT: Final = 0.55
_SMART_MONEY_WEIGHT: Final = 0.45
_VALID_TRENDS: Final = frozenset({"UPTREND", "DOWNTREND", "SIDEWAYS"})
_VALID_ALIGNMENTS: Final = frozenset(
    {"BULLISH_ALIGNMENT", "BEARISH_ALIGNMENT", "MIXED"}
)
_VALID_REGIMES: Final = frozenset(
    {"ACCUMULATION", "DISTRIBUTION", "NEUTRAL"}
)


class FusionReason(TypedDict):
    trend_state: Trend
    smart_money_state: Regime
    alignment: Alignment


class FusionResult(TypedDict):
    final_score: float
    decision: Decision
    trend_score: float
    smart_money_score: float
    alignment_bonus: float
    conflict_penalty: float
    reason: FusionReason


__all__ = [
    "Decision",
    "FusionReason",
    "FusionResult",
    "fusion_engine",
]


def fusion_engine(
    candles: list[Candle],
    trend_result: MultiTimeframeResult,
    trend_score: TrendScoreResult,
    smart_money_result: SmartMoneyResult,
) -> FusionResult:
    """Fuse existing engine outputs into one deterministic decision."""

    _validate_candle_input(candles)
    alignment = _read_alignment(trend_result)
    _validate_timeframe_trends(trend_result)
    regime = _read_regime(smart_money_result)
    trend_score_value = _read_score(
        trend_score,
        "trend_score",
        source="trend score",
    )
    smart_money_score_value = _read_score(
        smart_money_result,
        "smart_money_score",
        source="smart money result",
    )

    trend_state = _consensus_trend(alignment)
    alignment_bonus = _alignment_bonus(alignment, regime)
    conflict_penalty = _conflict_penalty(trend_state, regime)

    raw_score = (
        trend_score_value * _TREND_WEIGHT
        + smart_money_score_value * _SMART_MONEY_WEIGHT
        + alignment_bonus
        - conflict_penalty
    )
    final_score = min(100.0, max(0.0, raw_score))

    return {
        "final_score": final_score,
        "decision": _decision_for_score(final_score),
        "trend_score": trend_score_value,
        "smart_money_score": smart_money_score_value,
        "alignment_bonus": alignment_bonus,
        "conflict_penalty": conflict_penalty,
        "reason": {
            "trend_state": trend_state,
            "smart_money_state": regime,
            "alignment": alignment,
        },
    }


def _read_score(
    result: Mapping[str, object],
    key: str,
    *,
    source: str,
) -> float:
    try:
        value = result[key]
    except KeyError as exc:
        raise ValueError(
            f"{source.capitalize()} is missing required key {key!r}"
        ) from exc

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(
            f"{source.capitalize()} field {key!r} must be a finite number"
        )

    score = float(value)
    if not 0.0 <= score <= 100.0:
        raise ValueError(
            f"{source.capitalize()} field {key!r} must be between 0 and 100; "
            f"received {score}"
        )
    return score


def _read_alignment(result: Mapping[str, object]) -> Alignment:
    try:
        value = result["alignment"]
    except KeyError as exc:
        raise ValueError(
            "Trend result is missing required key 'alignment'"
        ) from exc

    if not isinstance(value, str) or value not in _VALID_ALIGNMENTS:
        raise ValueError(
            "Trend result field 'alignment' must be one of "
            f"{sorted(_VALID_ALIGNMENTS)}; received {value!r}"
        )
    return cast(Alignment, value)


def _read_regime(result: Mapping[str, object]) -> Regime:
    try:
        value = result["regime"]
    except KeyError as exc:
        raise ValueError(
            "Smart money result is missing required key 'regime'"
        ) from exc

    if not isinstance(value, str) or value not in _VALID_REGIMES:
        raise ValueError(
            "Smart money result field 'regime' must be one of "
            f"{sorted(_VALID_REGIMES)}; received {value!r}"
        )
    return cast(Regime, value)


def _validate_timeframe_trends(result: Mapping[str, object]) -> None:
    for key in ("LTF", "MTF", "HTF"):
        try:
            value = result[key]
        except KeyError as exc:
            raise ValueError(
                f"Trend result is missing required key {key!r}"
            ) from exc

        if not isinstance(value, str) or value not in _VALID_TRENDS:
            raise ValueError(
                f"Trend result field {key!r} must be one of "
                f"{sorted(_VALID_TRENDS)}; received {value!r}"
            )


def _validate_candle_input(candles: list[Candle]) -> None:
    if not isinstance(candles, list):
        raise TypeError(
            f"candles must be a list; received {type(candles).__name__}"
        )

    for index, candle in enumerate(candles):
        if not isinstance(candle, Candle):
            raise TypeError(
                f"Item at candles[{index}] must be a Candle; "
                f"received {type(candle).__name__}"
            )


def _consensus_trend(alignment: Alignment) -> Trend:
    if alignment == "BULLISH_ALIGNMENT":
        return "UPTREND"
    if alignment == "BEARISH_ALIGNMENT":
        return "DOWNTREND"
    return "SIDEWAYS"


def _alignment_bonus(alignment: Alignment, regime: Regime) -> float:
    if (
        alignment == "BULLISH_ALIGNMENT"
        and regime == "ACCUMULATION"
    ):
        return 10.0
    if (
        alignment == "BEARISH_ALIGNMENT"
        and regime == "DISTRIBUTION"
    ):
        return 10.0
    return 0.0


def _conflict_penalty(trend: Trend, regime: Regime) -> float:
    if trend == "UPTREND" and regime == "DISTRIBUTION":
        return 15.0
    if trend == "DOWNTREND" and regime == "ACCUMULATION":
        return 10.0
    return 0.0


def _decision_for_score(score: float) -> Decision:
    if score >= 80.0:
        return "STRONG_BUY"
    if score >= 65.0:
        return "BUY"
    if score >= 45.0:
        return "HOLD"
    return "AVOID"
