"""Shared parsing for the dashboard's configured US market symbols."""

from __future__ import annotations

import os
import re


_TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")


def configured_symbols(environ: dict[str, str] | None = None) -> list[str]:
    """Return the unique, valid symbols configured for the US dashboard."""
    env = os.environ if environ is None else environ
    raw = env.get("DASHBOARD_US_SYMBOLS", "AAPL")
    return list(dict.fromkeys(
        symbol for symbol in (value.strip().upper() for value in raw.split(",") if value.strip())
        if _TICKER_PATTERN.fullmatch(symbol)
    ))
