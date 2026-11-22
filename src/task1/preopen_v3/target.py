"""Integer-baht parity: explicitly discard satang, never round to nearest baht."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_FLOOR


def integer_baht(price) -> int:
    try:
        value = Decimal(str(price))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"Invalid closing price: {price!r}") from error
    if not value.is_finite() or value <= 0:
        raise ValueError("Closing price must be finite and positive")
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def close_parity(price) -> int:
    """Return 0=Even or 1=Odd, e.g. 150.99 -> Even; 151.00 -> Odd."""
    return integer_baht(price) % 2
