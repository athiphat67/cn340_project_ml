"""Build the approved close-tick-parity target without floating-point rounding."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd


EVEN_CLASS = 0
ODD_CLASS = 1
TICK_RULE_EFFECTIVE_FROM = date(2009, 3, 30)
TICK_RULE_SOURCE = (
    "https://www.set.or.th/en/market/information/trading-procedure/"
    "price-bands-and-tick-sizes"
)


@dataclass(frozen=True)
class TickBand:
    lower_inclusive: Decimal
    upper_exclusive: Decimal | None
    tick_size: Decimal


# SET table effective since 2009-03-30. Master Dataset V1 starts in 2016.
SET_TICK_BANDS = (
    TickBand(Decimal("0"), Decimal("2"), Decimal("0.01")),
    TickBand(Decimal("2"), Decimal("5"), Decimal("0.02")),
    TickBand(Decimal("5"), Decimal("10"), Decimal("0.05")),
    TickBand(Decimal("10"), Decimal("25"), Decimal("0.10")),
    TickBand(Decimal("25"), Decimal("100"), Decimal("0.25")),
    TickBand(Decimal("100"), Decimal("200"), Decimal("0.50")),
    TickBand(Decimal("200"), Decimal("400"), Decimal("1.00")),
    TickBand(Decimal("400"), None, Decimal("2.00")),
)


def as_decimal(value: Any) -> Decimal:
    """Convert a source price to Decimal without binary-float arithmetic."""

    if isinstance(value, Decimal):
        result = value
    else:
        try:
            result = Decimal(str(value))
        except (InvalidOperation, ValueError) as error:
            raise ValueError(f"Invalid price value: {value!r}") from error
    if not result.is_finite() or result <= 0:
        raise ValueError(f"Price must be finite and positive: {value!r}")
    return result


def _as_date(value: Any) -> date:
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def official_set_tick_size(price: Any, *, trade_date: Any | None = None) -> Decimal:
    """Return the official SET tick size for an ordinary-share market price."""

    value = as_decimal(price)
    if trade_date is not None and _as_date(trade_date) < TICK_RULE_EFFECTIVE_FROM:
        raise ValueError(
            "The embedded SET tick table is only verified from 2009-03-30 onward"
        )
    for band in SET_TICK_BANDS:
        if value >= band.lower_inclusive and (
            band.upper_exclusive is None or value < band.upper_exclusive
        ):
            return band.tick_size
    raise ValueError(f"No official SET tick band for price {value}")


def tick_index(price: Any, *, trade_date: Any | None = None) -> int:
    """Convert a raw close to an integral index in its official tick unit."""

    value = as_decimal(price)
    tick = official_set_tick_size(value, trade_date=trade_date)
    quotient = value / tick
    integral = quotient.to_integral_value()
    if quotient != integral:
        raise ValueError(
            f"Raw close {value} is not aligned to official SET tick size {tick}"
        )
    return int(integral)


def close_tick_parity(price: Any, *, trade_date: Any | None = None) -> int:
    """Return 0 for Even and 1 for Odd."""

    return EVEN_CLASS if tick_index(price, trade_date=trade_date) % 2 == 0 else ODD_CLASS


def add_close_tick_parity(
    frame: pd.DataFrame,
    *,
    close_column: str = "close",
    date_column: str = "trade_date",
    target_column: str = "target",
) -> pd.DataFrame:
    """Return a copy with the approved Task 1 target added."""

    for column in (close_column, date_column):
        if column not in frame.columns:
            raise ValueError(f"Missing target input column: {column}")
    if target_column in frame.columns:
        raise ValueError(f"Target column already exists: {target_column}")

    result = frame.copy()
    result[target_column] = [
        close_tick_parity(close, trade_date=trade_date)
        for close, trade_date in zip(
            result[close_column], result[date_column], strict=True
        )
    ]
    return result
