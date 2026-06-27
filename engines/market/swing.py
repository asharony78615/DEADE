"""Deterministic swing-point detection for market candles."""

from __future__ import annotations

from typing import TypeAlias

from core.models import Candle

SwingPoint: TypeAlias = tuple[int, float]

__all__ = ["SwingPoint", "detect_swings"]


def detect_swings(
    candles: list[Candle],
) -> tuple[list[SwingPoint], list[SwingPoint]]:
    """Return strict one-candle swing highs and lows in index order.

    The first and last candles cannot be swing points because each candidate
    must have both a previous and a following candle.
    """

    swing_highs: list[SwingPoint] = []
    swing_lows: list[SwingPoint] = []

    for index in range(1, len(candles) - 1):
        previous = candles[index - 1]
        current = candles[index]
        following = candles[index + 1]

        if current.high > previous.high and current.high > following.high:
            swing_highs.append((index, current.high))

        if current.low < previous.low and current.low < following.low:
            swing_lows.append((index, current.low))

    return swing_highs, swing_lows
