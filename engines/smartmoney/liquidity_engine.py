"""Institutional liquidity-behavior analysis for DEADE."""

from __future__ import annotations

import math
from datetime import datetime
from statistics import fmean
from typing import Final, Literal, TypedDict, TypeAlias

from core.models import Candle
from engines.market.swing import SwingPoint, detect_swings

LiquidityGrabType: TypeAlias = Literal["BULLISH", "BEARISH"]
Regime: TypeAlias = Literal["ACCUMULATION", "DISTRIBUTION", "NEUTRAL"]

_VOLUME_LOOKBACK: Final = 20
_HIGH_VOLUME_MULTIPLIER: Final = 1.5
_REGIME_LOOKBACK: Final = 20
_MIN_REGIME_CANDLES: Final = 6
_LOW_VOLATILITY_RATIO: Final = 0.03
_EQUAL_LEVEL_TOLERANCE: Final = 0.005
_RESISTANCE_VOLUME_MULTIPLIER: Final = 1.25
_WICK_TO_BODY_RATIO: Final = 2.0


class LiquidityGrab(TypedDict):
    type: LiquidityGrabType
    index: int


class IndexedEvent(TypedDict):
    index: int


class PressureSignals(TypedDict):
    buy_pressure: float
    sell_pressure: float


class SmartMoneyResult(TypedDict):
    liquidity_grabs: list[LiquidityGrab]
    stop_hunts: list[IndexedEvent]
    fake_breakouts: list[IndexedEvent]
    regime: Regime
    smart_money_score: float
    signals: PressureSignals


__all__ = [
    "IndexedEvent",
    "LiquidityGrab",
    "LiquidityGrabType",
    "PressureSignals",
    "Regime",
    "SmartMoneyResult",
    "liquidity_engine",
]


def liquidity_engine(candles: list[Candle]) -> SmartMoneyResult:
    """Detect liquidity events and current institutional market behavior."""

    _validate_candles(candles)
    swing_highs, swing_lows = detect_swings(candles)
    high_volume = _high_volume_flags(candles)

    liquidity_grabs, stop_hunts, fake_breakouts = _detect_events(
        candles,
        swing_highs,
        swing_lows,
        high_volume,
    )
    regime = _classify_regime(candles)
    buy_pressure, sell_pressure = _pressure_signals(candles)

    score = 50
    score += min(20, len(liquidity_grabs) * 10)
    score += min(20, len(stop_hunts) * 10)
    score -= len(fake_breakouts) * 15

    if regime == "ACCUMULATION":
        score += 15
    elif regime == "DISTRIBUTION":
        score -= 15

    return {
        "liquidity_grabs": liquidity_grabs,
        "stop_hunts": stop_hunts,
        "fake_breakouts": fake_breakouts,
        "regime": regime,
        "smart_money_score": float(min(100, max(0, score))),
        "signals": {
            "buy_pressure": buy_pressure,
            "sell_pressure": sell_pressure,
        },
    }


def _detect_events(
    candles: list[Candle],
    swing_highs: list[SwingPoint],
    swing_lows: list[SwingPoint],
    high_volume: list[bool],
) -> tuple[list[LiquidityGrab], list[IndexedEvent], list[IndexedEvent]]:
    liquidity_grabs: list[LiquidityGrab] = []
    stop_hunts: list[IndexedEvent] = []
    fake_breakouts: list[IndexedEvent] = []

    high_pointer = 0
    low_pointer = 0
    previous_swing_high: SwingPoint | None = None
    previous_swing_low: SwingPoint | None = None

    for index, candle in enumerate(candles):
        while (
            high_pointer < len(swing_highs)
            and swing_highs[high_pointer][0] < index
        ):
            previous_swing_high = swing_highs[high_pointer]
            high_pointer += 1

        while (
            low_pointer < len(swing_lows)
            and swing_lows[low_pointer][0] < index
        ):
            previous_swing_low = swing_lows[low_pointer]
            low_pointer += 1

        if index == 0:
            continue

        previous_candle = candles[index - 1]
        resistance = (
            previous_swing_high[1]
            if previous_swing_high is not None
            else None
        )
        support = (
            previous_swing_low[1]
            if previous_swing_low is not None
            else None
        )

        broke_resistance = (
            resistance is not None
            and previous_candle.high <= resistance
            and candle.high > resistance
        )
        broke_support = (
            support is not None
            and previous_candle.low >= support
            and candle.low < support
        )

        if high_volume[index]:
            if (
                broke_resistance
                and resistance is not None
                and candle.close < resistance
            ):
                liquidity_grabs.append(
                    {"type": "BULLISH", "index": index}
                )

            if (
                broke_support
                and support is not None
                and candle.close > support
            ):
                liquidity_grabs.append(
                    {"type": "BEARISH", "index": index}
                )

        if index + 1 < len(candles):
            next_candle = candles[index + 1]
            body = abs(candle.close - candle.open)
            upper_wick = candle.high - max(candle.open, candle.close)
            lower_wick = min(candle.open, candle.close) - candle.low

            upper_stop_hunt = (
                broke_resistance
                and resistance is not None
                and candle.close < resistance
                and upper_wick > body * _WICK_TO_BODY_RATIO
                and next_candle.close < next_candle.open
                and next_candle.close < candle.close
            )
            lower_stop_hunt = (
                broke_support
                and support is not None
                and candle.close > support
                and lower_wick > body * _WICK_TO_BODY_RATIO
                and next_candle.close > next_candle.open
                and next_candle.close > candle.close
            )

            if upper_stop_hunt or lower_stop_hunt:
                stop_hunts.append({"index": index})

            future_candles = candles[index + 1 : index + 3]
            upward_failure = (
                broke_resistance
                and resistance is not None
                and all(
                    future.close <= resistance
                    for future in future_candles
                )
            )
            downward_failure = (
                broke_support
                and support is not None
                and all(
                    future.close >= support
                    for future in future_candles
                )
            )

            if high_volume[index] and (
                upward_failure or downward_failure
            ):
                fake_breakouts.append({"index": index})

    return liquidity_grabs, stop_hunts, fake_breakouts


def _high_volume_flags(candles: list[Candle]) -> list[bool]:
    flags: list[bool] = []

    for index, candle in enumerate(candles):
        start = max(0, index - _VOLUME_LOOKBACK)
        history = candles[start:index]

        if not history:
            flags.append(False)
            continue

        average_volume = fmean(item.volume for item in history)
        if average_volume == 0:
            flags.append(candle.volume > 0)
        else:
            flags.append(
                candle.volume
                >= average_volume * _HIGH_VOLUME_MULTIPLIER
            )

    return flags


def _classify_regime(candles: list[Candle]) -> Regime:
    window = candles[-_REGIME_LOOKBACK:]
    if len(window) < _MIN_REGIME_CANDLES:
        return "NEUTRAL"

    average_close = fmean(candle.close for candle in window)
    average_range = fmean(candle.high - candle.low for candle in window)
    low_volatility = (
        average_range / average_close <= _LOW_VOLATILITY_RATIO
    )

    lowest_low = min(candle.low for candle in window)
    highest_high = max(candle.high for candle in window)
    equal_low_count = sum(
        _near_level(candle.low, lowest_low) for candle in window
    )
    equal_high_count = sum(
        _near_level(candle.high, highest_high) for candle in window
    )

    midpoint = len(window) // 2
    early_volume = fmean(candle.volume for candle in window[:midpoint])
    recent_volume = fmean(candle.volume for candle in window[midpoint:])
    increasing_volume = recent_volume > early_volume

    average_volume = fmean(candle.volume for candle in window)
    resistance_candles = [
        candle
        for candle in window
        if _near_level(candle.high, highest_high)
    ]
    high_volume_at_resistance = any(
        candle.volume
        >= average_volume * _RESISTANCE_VOLUME_MULTIPLIER
        for candle in resistance_candles
    )
    rejection_count = sum(
        _has_upper_rejection(candle) for candle in resistance_candles
    )

    accumulation = (
        low_volatility
        and equal_low_count >= 3
        and increasing_volume
    )
    distribution = (
        equal_high_count >= 3
        and high_volume_at_resistance
        and rejection_count >= 2
    )

    if accumulation and not distribution:
        return "ACCUMULATION"
    if distribution and not accumulation:
        return "DISTRIBUTION"
    return "NEUTRAL"


def _near_level(price: float, level: float) -> bool:
    return abs(price - level) / level <= _EQUAL_LEVEL_TOLERANCE


def _has_upper_rejection(candle: Candle) -> bool:
    body = abs(candle.close - candle.open)
    upper_wick = candle.high - max(candle.open, candle.close)
    return upper_wick > body * _WICK_TO_BODY_RATIO


def _pressure_signals(candles: list[Candle]) -> tuple[float, float]:
    total_volume = sum(candle.volume for candle in candles)
    if total_volume == 0:
        return 0.0, 0.0

    weighted_buy_pressure = 0.0
    for candle in candles:
        candle_range = candle.high - candle.low
        close_location = (
            0.5
            if candle_range == 0
            else (candle.close - candle.low) / candle_range
        )
        weighted_buy_pressure += close_location * candle.volume

    buy_pressure = round(
        weighted_buy_pressure / total_volume * 100.0,
        4,
    )
    sell_pressure = round(100.0 - buy_pressure, 4)
    return buy_pressure, sell_pressure


def _validate_candles(candles: list[Candle]) -> None:
    previous_date: datetime | None = None

    for index, candle in enumerate(candles):
        if not isinstance(candle, Candle):
            raise TypeError(
                f"Item at index {index} must be a Candle; "
                f"received {type(candle).__name__}"
            )

        if not isinstance(candle.date, datetime):
            raise TypeError(
                f"Candle at index {index} has a non-datetime date"
            )

        if previous_date is not None:
            try:
                out_of_order = candle.date < previous_date
            except TypeError as exc:
                raise ValueError(
                    "Candle dates use incompatible timezone awareness"
                ) from exc
            if out_of_order:
                raise ValueError(
                    "Candles must be sorted by date ascending; "
                    f"index {index} is out of order"
                )
        previous_date = candle.date

        prices = (candle.open, candle.high, candle.low, candle.close)
        if not all(math.isfinite(price) for price in prices):
            raise ValueError(
                f"Candle at index {index} contains a non-finite price"
            )
        if candle.low <= 0:
            raise ValueError(
                f"Candle at index {index} must have positive prices"
            )
        if candle.high < candle.low:
            raise ValueError(
                f"Candle at index {index} has high below low"
            )
        if not (
            candle.low <= candle.open <= candle.high
            and candle.low <= candle.close <= candle.high
        ):
            raise ValueError(
                f"Candle at index {index} has open or close outside its range"
            )
        if not math.isfinite(candle.volume) or candle.volume < 0:
            raise ValueError(
                f"Candle at index {index} has invalid volume"
            )
