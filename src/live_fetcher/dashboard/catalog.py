"""Capability metadata for the dashboard; never implies a run occurred."""

from __future__ import annotations

import os
import re

from .. import CURRENCY, MARKET, SYMBOLS, TIMEZONE
from ..prediction.prediction_schedule import HORIZONS, PRIMARY_SYMBOLS, RELEASES, TASKS

# Task 3 v5 information-source peers from configs/task3_v5_peer_symbols.yaml.
# They inform research coverage only: they are not live quote subscriptions or
# prediction targets. Keep the role explicit so a UI cannot turn them into cards.
RESEARCH_PEER_SYMBOLS = (
    "BBL", "KTB", "KKP", "TISCO", "BAY", "JAS", "THCOM", "PTT",
    "PTTEP", "AOT", "CPALL", "SCC", "BDMS", "CPN", "MINT", "TU", "IVL",
)

LIVE_SOURCE = "settrade_web"


def dashboard_capabilities() -> dict[str, object]:
    """Describe configured symbols, roles, and releases without asserting data."""
    symbols = []
    targets = set(PRIMARY_SYMBOLS)
    for symbol in SYMBOLS:
        symbols.append({
            "symbol": symbol,
            "market": MARKET,
            "currency": CURRENCY,
            "timezone": TIMEZONE,
            "role": "prediction_target_and_live_context" if symbol in targets else "live_context_only",
            "quote_source": LIVE_SOURCE,
            "quote_configured": True,
            "prediction_target": symbol in targets,
        })

    peers = [
        {"symbol": symbol, "market": MARKET, "currency": CURRENCY,
         "role": "research_peer", "live_quote_subscription": symbol in SYMBOLS,
         "prediction_target": False}
        for symbol in RESEARCH_PEER_SYMBOLS
    ]

    research_peers = set(RESEARCH_PEER_SYMBOLS)
    for item in symbols:
        item["research_peer"] = item["symbol"] in research_peers
        if item["research_peer"]:
            item["roles"] = [item["role"], "research_peer"]

    releases = []
    for horizon in HORIZONS:
        for task in TASKS:
            release = RELEASES[(task, horizon)]
            releases.append({
                "task": task,
                "horizon": horizon,
                "model_version": release.model_version,
                "input_interval": release.input_interval,
                "release_available": release.available,
                "strict_before_1600": release.strict_before_1600,
                "input_eligibility": "runtime_gated",
                "execution_status": "unknown_until_observed",
                "baseline": task == "task3" and horizon == "next_day",
                "symbols": list(PRIMARY_SYMBOLS),
            })
    us_configured = bool(os.environ.get("ALPACA_API_KEY") and os.environ.get("ALPACA_API_SECRET"))
    us_symbols = list(dict.fromkeys(
        symbol for symbol in (item.strip().upper() for item in os.environ.get("DASHBOARD_US_SYMBOLS", "AAPL").split(","))
        if re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", symbol)
    ))
    return {
        "status": "ok",
        "market": MARKET,
        "symbols": symbols,
        "research_peers": peers,
        "research_peer_symbols": list(RESEARCH_PEER_SYMBOLS),
        "prediction_targets": list(PRIMARY_SYMBOLS),
        "prediction_tasks": list(TASKS),
        "prediction_horizons": list(HORIZONS),
        "prediction_releases": releases,
        "us_market": {
            "provider": "alpaca",
            "feed": "iex",
            "source": "alpaca_iex",
            "market": "US",
            "currency": "USD",
            "timezone": "America/New_York",
            "symbols": us_symbols,
            "configured": us_configured,
            "status": "configured" if us_configured else "credentials_required",
        },
    }
