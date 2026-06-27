from __future__ import annotations

from typing import Literal, TypedDict

from core.models import Candle
from engines.market.multi_timeframe import multi_timeframe_analysis


Trend = Literal["UPTREND", "DOWNTREND", "SIDEWAYS"]


class TrendResult(TypedDict):
    trend: Trend
    alignment: str
    ltf: Trend
    mtf: Trend
    htf: Trend
    trend_strength: float


def _final_trend(ltf: str, mtf: str, htf: str) -> tuple[Trend, str]:
    """
    Decide final trend from multi-timeframe alignment.
    """

    trends = [ltf, mtf, htf]

    bullish = trends.count("UPTREND")
    bearish = trends.count("DOWNTREND")

    if bullish >= 2:
        return "UPTREND", "BULLISH_ALIGNMENT"

    if bearish >= 2:
        return "DOWNTREND", "BEARISH_ALIGNMENT"

    return "SIDEWAYS", "MIXED_ALIGNMENT"


def trend_engine(candles: list[Candle]) -> TrendResult:
    """
    MASTER TREND ENGINE (NOW MULTI-TIMEFRAME BASED)
    """

    mtf = multi_timeframe_analysis(candles)

    ltf = mtf["LTF"]
    mtf_t = mtf["MTF"]
    htf = mtf["HTF"]

    trend, alignment = _final_trend(ltf, mtf_t, htf)

    # simple stability score
    if alignment == "BULLISH_ALIGNMENT" or alignment == "BEARISH_ALIGNMENT":
        strength = 75.0
    else:
        strength = 50.0

    return {
        "trend": trend,
        "alignment": alignment,
        "ltf": ltf,
        "mtf": mtf_t,
        "htf": htf,
        "trend_strength": strength,
    }