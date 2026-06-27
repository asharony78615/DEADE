"""Multi-timeframe trend analysis for DEADE market intelligence."""

from __future__ import annotations

from typing import Final, Literal, TypedDict, TypeAlias

from core.models import Candle
from engines.market.engine import Trend, trend_engine
from engines.market.structure import StructureLabel

Alignment: TypeAlias = Literal[
    "BULLISH_ALIGNMENT",
    "BEARISH_ALIGNMENT",
    "MIXED",
]

_LTF_CANDLE_LIMIT: Final = 50
_MTF_CANDLE_LIMIT: Final = 200


class MultiTimeframeResult(TypedDict):
    """Combined trend and structure output for all analysis horizons."""

    LTF: Trend
    MTF: Trend
    HTF: Trend
    alignment: Alignment
    ltf_structure: list[StructureLabel]
    mtf_structure: list[StructureLabel]
    htf_structure: list[StructureLabel]


__all__ = [
    "Alignment",
    "MultiTimeframeResult",
    "multi_timeframe_trend_engine",
]


def multi_timeframe_trend_engine(
    candles: list[Candle],
) -> MultiTimeframeResult:
    """Analyze short-, mid-, and long-term structure independently.

    The final 50 candles form the lower timeframe, the final 200 candles form
    the middle timeframe, and the complete input forms the higher timeframe.
    Normal list slicing provides a safe fallback when fewer candles exist.
    """

    ltf_result = trend_engine(candles[-_LTF_CANDLE_LIMIT:])
    mtf_result = trend_engine(candles[-_MTF_CANDLE_LIMIT:])
    htf_result = trend_engine(candles[:])

    trends = (
        ltf_result["trend"],
        mtf_result["trend"],
        htf_result["trend"],
    )

    return {
        "LTF": trends[0],
        "MTF": trends[1],
        "HTF": trends[2],
        "alignment": _alignment(trends),
        "ltf_structure": ltf_result["structure"],
        "mtf_structure": mtf_result["structure"],
        "htf_structure": htf_result["structure"],
    }


def _alignment(trends: tuple[Trend, Trend, Trend]) -> Alignment:
    if trends.count("UPTREND") >= 2:
        return "BULLISH_ALIGNMENT"
    if trends.count("DOWNTREND") >= 2:
        return "BEARISH_ALIGNMENT"
    return "MIXED"
