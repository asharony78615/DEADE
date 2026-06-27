"""Adapters for converting raw historical JSON data into core models."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.models import Candle

__all__ = ["MissingKeyError", "load_candles"]

_REQUIRED_FIELDS = ("d", "o", "h", "l", "c", "v", "vl", "t")


class MissingKeyError(ValueError):
    """Raised when a historical record omits one or more required fields."""

    def __init__(self, record_index: int, missing_keys: tuple[str, ...]) -> None:
        self.record_index = record_index
        self.missing_keys = missing_keys
        keys = ", ".join(repr(key) for key in missing_keys)
        super().__init__(
            f"Historical record at index {record_index} is missing required "
            f"field(s): {keys}"
        )


def load_candles(path: str | Path) -> list[Candle]:
    """Load a historical JSON file and return candles sorted oldest-first.

    Args:
        path: Path to a UTF-8 JSON file containing a list of historical records.

    Raises:
        FileNotFoundError: If ``path`` does not point to an existing file.
        json.JSONDecodeError: If the file does not contain valid JSON.
        MissingKeyError: If a record omits a required field.
        ValueError: If the JSON root or a record has an invalid shape or value.
        OSError: If the file cannot be read for another operating-system reason.
    """

    source = Path(path)

    try:
        with source.open("r", encoding="utf-8") as file:
            raw_data: Any = json.load(file)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            exc.errno,
            f"Historical data file not found: {source}",
            str(source),
        ) from exc
    except json.JSONDecodeError as exc:
        raise json.JSONDecodeError(
            f"Invalid JSON in historical data file {source}: {exc.msg}",
            exc.doc,
            exc.pos,
        ) from exc

    if not isinstance(raw_data, list):
        raise ValueError(
            f"Historical data file {source} must contain a JSON list; "
            f"received {type(raw_data).__name__}"
        )

    candles = [
        _record_to_candle(record, index, source)
        for index, record in enumerate(raw_data)
    ]
    candles.sort(key=lambda candle: _date_sort_key(candle.date))
    return candles


def _record_to_candle(record: Any, index: int, source: Path) -> Candle:
    if not isinstance(record, Mapping):
        raise ValueError(
            f"Historical record at index {index} in {source} must be a JSON "
            f"object; received {type(record).__name__}"
        )

    missing_keys = tuple(key for key in _REQUIRED_FIELDS if key not in record)
    if missing_keys:
        raise MissingKeyError(index, missing_keys)

    return Candle(
        date=_parse_date(record["d"], index),
        open=_parse_number(record["o"], "o", index),
        high=_parse_number(record["h"], "h", index),
        low=_parse_number(record["l"], "l", index),
        close=_parse_number(record["c"], "c", index),
        volume=_parse_number(record["v"], "v", index),
        trade_count=_parse_number(record["t"], "t", index),
        trade_value=_parse_number(record["vl"], "vl", index),
        bull=_parse_optional_number(record, "bull", index),
        bear=_parse_optional_number(record, "bear", index),
        neutral=_parse_optional_number(record, "neutral", index),
    )


def _parse_date(value: Any, record_index: int) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"Field 'd' in historical record at index {record_index} must be "
            "a non-empty date string"
        )

    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"

    try:
        return datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Field 'd' in historical record at index {record_index} contains "
            f"an invalid ISO-8601 date: {value!r}"
        ) from exc


def _parse_number(value: Any, field: str, record_index: int) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"Field {field!r} in historical record at index {record_index} "
            f"must be a number; received {type(value).__name__}"
        )

    number = float(value)
    if not math.isfinite(number):
        raise ValueError(
            f"Field {field!r} in historical record at index {record_index} "
            "must be finite"
        )
    return number


def _parse_optional_number(
    record: Mapping[str, Any],
    field: str,
    record_index: int,
) -> float | None:
    value = record.get(field)
    if value is None:
        return None
    return _parse_number(value, field, record_index)


def _date_sort_key(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
