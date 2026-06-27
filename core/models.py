"""Core market-data models for DEADE."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

__all__ = ["Candle"]


@dataclass(frozen=True, slots=True)
class Candle:
    """An immutable OHLCV market-data observation."""

    date: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    trade_count: float
    trade_value: float
    bull: float | None = None
    bear: float | None = None
    neutral: float | None = None
