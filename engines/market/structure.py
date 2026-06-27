"""Market-structure classification from swing points."""

from __future__ import annotations

from typing import Literal, TypeAlias

from engines.market.swing import SwingPoint

StructureLabel: TypeAlias = Literal["HH", "HL", "LH", "LL"]
_StructureEvent: TypeAlias = tuple[int, int, StructureLabel]

__all__ = ["StructureLabel", "market_structure"]


def market_structure(
    swing_highs: list[SwingPoint],
    swing_lows: list[SwingPoint],
) -> list[StructureLabel]:
    """Classify sequential highs and lows in chronological order.

    Highs are classified as ``HH`` or ``LH`` against the preceding swing
    high. Lows are classified as ``HL`` or ``LL`` against the preceding swing
    low. Equal-price swings are omitted because they are neither higher nor
    lower.
    """

    high_events = _classify_swings(
        swing_highs,
        higher_label="HH",
        lower_label="LH",
        event_priority=0,
    )
    low_events = _classify_swings(
        swing_lows,
        higher_label="HL",
        lower_label="LL",
        event_priority=1,
    )

    events = high_events + low_events
    events.sort(key=lambda event: (event[0], event[1]))
    return [label for _, _, label in events]


def _classify_swings(
    swings: list[SwingPoint],
    *,
    higher_label: StructureLabel,
    lower_label: StructureLabel,
    event_priority: int,
) -> list[_StructureEvent]:
    ordered_swings = sorted(swings, key=lambda point: point[0])
    events: list[_StructureEvent] = []

    for previous, current in zip(ordered_swings, ordered_swings[1:]):
        current_index, current_price = current
        previous_price = previous[1]

        if current_price > previous_price:
            events.append((current_index, event_priority, higher_label))
        elif current_price < previous_price:
            events.append((current_index, event_priority, lower_label))

    return events
