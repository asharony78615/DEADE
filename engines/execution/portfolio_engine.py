"""Portfolio exposure controls for DEADE trade execution."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, NotRequired, TypedDict

from engines.execution.risk_engine import RiskResult

_MAX_CONCURRENT_POSITIONS: Final = 5
_MAX_POSITION_CAPITAL_FRACTION: Final = 0.25
_MAX_POSITIONS_PER_SECTOR: Final = 2
_MIN_POSITION_SIZE: Final = 0.0
_APPROVED_DECISIONS: Final = frozenset({"BUY", "STRONG_BUY"})
_VALID_DECISIONS: Final = frozenset(
    {"STRONG_BUY", "BUY", "HOLD", "AVOID"}
)


class PortfolioPosition(TypedDict):
    allocated_capital: float
    sector: NotRequired[str | None]


@dataclass(frozen=True, slots=True)
class PortfolioDecision:
    """Approval result and resulting portfolio allocation."""

    approved: bool
    allocated_capital: float
    rejection_reason: str | None
    updated_portfolio: dict[str, PortfolioPosition]


__all__ = [
    "PortfolioDecision",
    "PortfolioPosition",
    "portfolio_engine",
]


def portfolio_engine(
    symbol: str,
    available_capital: float,
    new_signal: Mapping[str, object],
    risk_result: RiskResult,
    current_positions: Mapping[str, PortfolioPosition] | None = None,
    sector: str | None = None,
) -> PortfolioDecision:
    """Approve or reject a proposed allocation without mutating the portfolio.

    Existing positions must be keyed by symbol and contain an
    ``allocated_capital`` value plus an optional ``sector``.
    """

    normalized_symbol = _validated_symbol(symbol)
    capital = _validated_capital(available_capital)
    normalized_sector = _validated_sector(sector)
    portfolio = _validated_portfolio(current_positions)
    decision = _read_decision(new_signal)
    position_size = _validated_risk_result(risk_result)

    if decision not in _APPROVED_DECISIONS:
        return _rejected(
            portfolio,
            f"Signal decision {decision!r} is not eligible for execution",
        )

    if position_size <= _MIN_POSITION_SIZE:
        return _rejected(
            portfolio,
            "Risk-adjusted position size does not exceed the execution threshold",
        )

    if normalized_symbol in portfolio:
        return _rejected(
            portfolio,
            f"A position already exists for symbol {normalized_symbol!r}",
        )

    if len(portfolio) >= _MAX_CONCURRENT_POSITIONS:
        return _rejected(
            portfolio,
            f"Maximum of {_MAX_CONCURRENT_POSITIONS} concurrent positions reached",
        )

    maximum_single_position = (
        capital * _MAX_POSITION_CAPITAL_FRACTION
    )
    for existing_symbol, existing_position in portfolio.items():
        if (
            existing_position["allocated_capital"]
            > maximum_single_position
        ):
            return _rejected(
                portfolio,
                f"Existing position {existing_symbol!r} exceeds the "
                "25% per-stock capital limit",
            )

    if position_size > maximum_single_position:
        return _rejected(
            portfolio,
            "Proposed allocation exceeds the 25% per-stock capital limit",
        )

    allocated_total = math.fsum(
        position["allocated_capital"]
        for position in portfolio.values()
    )
    if allocated_total + position_size > capital:
        return _rejected(
            portfolio,
            "Proposed allocation exceeds available portfolio capital",
        )

    if normalized_sector is not None:
        same_sector_count = sum(
            1
            for position in portfolio.values()
            if _same_sector(position.get("sector"), normalized_sector)
        )
        if same_sector_count >= _MAX_POSITIONS_PER_SECTOR:
            return _rejected(
                portfolio,
                f"Maximum of {_MAX_POSITIONS_PER_SECTOR} positions in sector "
                f"{normalized_sector!r} reached",
            )

    updated_portfolio = dict(portfolio)
    updated_portfolio[normalized_symbol] = {
        "allocated_capital": position_size,
        "sector": normalized_sector,
    }

    return PortfolioDecision(
        approved=True,
        allocated_capital=position_size,
        rejection_reason=None,
        updated_portfolio=updated_portfolio,
    )


def _validated_symbol(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError(
            f"symbol must be a string; received {type(value).__name__}"
        )
    symbol = value.strip().upper()
    if not symbol:
        raise ValueError("symbol cannot be empty")
    return symbol


def _validated_sector(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(
            f"sector must be a string or None; "
            f"received {type(value).__name__}"
        )
    sector = value.strip()
    if not sector:
        raise ValueError("sector cannot be empty")
    return sector


def _validated_capital(value: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("available_capital must be a finite number")
    capital = float(value)
    if capital < 0.0:
        raise ValueError("available_capital cannot be negative")
    return capital


def _read_decision(signal: Mapping[str, object]) -> str:
    if not isinstance(signal, Mapping):
        raise TypeError(
            f"new_signal must be a mapping; "
            f"received {type(signal).__name__}"
        )
    try:
        value = signal["decision"]
    except KeyError as exc:
        raise ValueError(
            "new_signal is missing required key 'decision'"
        ) from exc
    if not isinstance(value, str) or value not in _VALID_DECISIONS:
        raise ValueError(
            "new_signal field 'decision' must be one of "
            f"{sorted(_VALID_DECISIONS)}; received {value!r}"
        )
    return value


def _validated_risk_result(result: RiskResult) -> float:
    if not isinstance(result, RiskResult):
        raise TypeError(
            f"risk_result must be a RiskResult; "
            f"received {type(result).__name__}"
        )

    values = (
        result.risk_percent,
        result.position_size,
        result.confidence_factor,
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("risk_result contains a non-finite value")
    if not 0.0 <= result.risk_percent <= 1.0:
        raise ValueError("risk_result.risk_percent must be between 0 and 1")
    if result.position_size < 0.0:
        raise ValueError("risk_result.position_size cannot be negative")
    if not 0.0 <= result.confidence_factor <= 1.0:
        raise ValueError(
            "risk_result.confidence_factor must be between 0 and 1"
        )
    return result.position_size


def _validated_portfolio(
    positions: Mapping[str, PortfolioPosition] | None,
) -> dict[str, PortfolioPosition]:
    if positions is None:
        return {}
    if not isinstance(positions, Mapping):
        raise TypeError(
            f"current_positions must be a mapping or None; "
            f"received {type(positions).__name__}"
        )

    validated: dict[str, PortfolioPosition] = {}
    for raw_symbol, raw_position in positions.items():
        symbol = _validated_symbol(raw_symbol)
        if symbol in validated:
            raise ValueError(
                f"Duplicate normalized portfolio symbol {symbol!r}"
            )
        if not isinstance(raw_position, Mapping):
            raise TypeError(
                f"Position for {symbol!r} must be a mapping; "
                f"received {type(raw_position).__name__}"
            )

        try:
            raw_allocation = raw_position["allocated_capital"]
        except KeyError as exc:
            raise ValueError(
                f"Position for {symbol!r} is missing 'allocated_capital'"
            ) from exc

        if (
            isinstance(raw_allocation, bool)
            or not isinstance(raw_allocation, (int, float))
            or not math.isfinite(raw_allocation)
            or raw_allocation < 0.0
        ):
            raise ValueError(
                f"Position for {symbol!r} has invalid allocated_capital"
            )

        raw_sector = raw_position.get("sector")
        validated[symbol] = {
            "allocated_capital": float(raw_allocation),
            "sector": _validated_sector(raw_sector),
        }

    return validated


def _same_sector(existing: str | None, proposed: str) -> bool:
    return (
        existing is not None
        and existing.casefold() == proposed.casefold()
    )


def _rejected(
    portfolio: dict[str, PortfolioPosition],
    reason: str,
) -> PortfolioDecision:
    return PortfolioDecision(
        approved=False,
        allocated_capital=0.0,
        rejection_reason=reason,
        updated_portfolio=dict(portfolio),
    )
