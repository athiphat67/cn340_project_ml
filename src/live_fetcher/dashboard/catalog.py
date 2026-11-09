"""Capability metadata for the dashboard; never implies a run occurred."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from .. import CURRENCY, MARKET, SYMBOLS, TIMEZONE
from .us_symbols import configured_symbols
from ..market_data.feed_policy import hybrid_enabled
from ..prediction.batch_e_adapters import build_batch_e_registry
from ..prediction.prediction_schedule import HORIZONS, PRIMARY_SYMBOLS, RELEASES, TASKS, THAI, load_round_policy, round_slots_for_date
from ..prediction.trading_calendar import load_calendar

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
    round_policy=load_round_policy()
    calendar = load_calendar(version=round_policy.calendar_version)
    reference_day = datetime.now(THAI).date()
    if not calendar.is_trading_day(reference_day):
        reference_day = calendar.next_trading_day(reference_day - timedelta(days=1))
    registry = build_batch_e_registry(round_policy)
    round_releases = []
    for slot in round_slots_for_date(reference_day, policy=round_policy, calendar=calendar):
        ready = registry.resolve(slot, round_policy)
        round_releases.append({
            "symbol": slot.symbol,
            "task": slot.task,
            "round": slot.round,
            "release_id": ready.release.release_id if ready.release else None,
            "release_state": ready.state.value,
            "release_reason": ready.reason,
        })
    states = {item["release_state"] for item in round_releases}
    aggregate_release_readiness = states.pop() if len(states) == 1 else "MIXED" if states else "UNKNOWN"
    symbols = []
    targets = set(PRIMARY_SYMBOLS)
    for symbol in SYMBOLS:
        symbols.append({
            "symbol": symbol,
            "market": MARKET,
            "currency": CURRENCY,
            "timezone": TIMEZONE,
            "role": "prediction_target_and_live_context" if symbol in targets else "live_context_only",
            "quote_source": "auto" if hybrid_enabled() else LIVE_SOURCE,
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
    us_symbols = configured_symbols()
    return {
        "status": "ok",
        "market": MARKET,
        "market_data": {"mode": "hybrid" if hybrid_enabled() else "settrade",
                        "primary": "yahoo_chart_1m" if hybrid_enabled() else LIVE_SOURCE,
                        "fallback": LIVE_SOURCE if hybrid_enabled() else None,
                        "strict_ml_eligible": False},
        "symbols": symbols,
        "research_peers": peers,
        "research_peer_symbols": list(RESEARCH_PEER_SYMBOLS),
        "prediction_targets": list(PRIMARY_SYMBOLS),
        "prediction_tasks": list(TASKS),
        "prediction_horizons": list(HORIZONS),
        "prediction_releases": releases,
        "round_prediction_contract": {
            "contract_version": round_policy.contract_version,
            "calendar_version": round_policy.calendar_version,
            "rounds": [{"round": t.name,"preparation": t.preparation.isoformat(),
                "event_cutoff": t.event_cutoff.isoformat(),"receipt_cutoff": t.receipt_cutoff.isoformat(),
                "inference_start": t.inference_start.isoformat(),"deadline_exclusive": t.deadline_exclusive.isoformat()}
                for t in round_policy.timings],
            "targets": [{"task":task,"round":round_name,"target_definition_id":target.id,
                "definition":target.definition,"output_unit":target.output_unit}
                for task,round_name,target in round_policy.targets],
            "release_readiness": aggregate_release_readiness,
            "release_readiness_by_slot": round_releases,
            "prediction_horizons": ["morning","afternoon"]},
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
