"""Read one source per chart and expose source-specific hybrid feed health."""

from __future__ import annotations

from datetime import time

from .. import SYMBOLS
from .bar_ingestion import aggregate_complete_provider_bars
from .feed_policy import THAI, choose_source, fresh, load_settings, stamp
from .yfinance_source import SOURCE


def read_series(storage, symbol, interval, *, day, limit, now, source="auto"):
    bars = storage.provider_bar_rows(symbol, trade_date=day)
    if interval == "15m":
        # A 15-minute candle is supported only as an aggregate of true Yahoo
        # provider bars. Quote snapshots have no OHLCV contract to aggregate.
        if source == "settrade_web":
            return source, [], "unsupported_snapshot_interval"
        if source == "auto":
            source = SOURCE
    if source == "auto":
        quotes = storage.candle_rows(symbol, "1m", 1, day, source="settrade_web")
        latest = max((stamp(r["bar_end"]) for r in bars), default=None)
        source = choose_source(latest, quotes[0].get("source_data_time") if quotes else None,
                               now=now, historical=bool(day and day != now.astimezone(THAI).date().isoformat()))
    if source == SOURCE:
        if interval == "1m":
            rows = sorted(bars, key=lambda r: stamp(r["timestamp"]))
        else:
            rows = aggregate_complete_provider_bars(bars, int(interval[:-1]), now=now)
        return source, rows[-limit:], "provider_1m_bar" if interval == "1m" else "provider_aggregate"
    rows = storage.candle_rows(symbol, interval, limit, day, source="settrade_web")
    return source, list(reversed(rows)), "quote_snapshot" if interval == "1m" else "polling_aggregate"


def hybrid_health(storage, legacy: dict, *, now, calendar):
    config = load_settings()
    local = now.astimezone(THAI)
    active = calendar.is_trading_day(local.date()) and (
        time(9, 55) <= local.time() < time(12, 30) or time(13, 55) <= local.time() < time(16, 30))
    health = {}
    for symbol in SYMBOLS:
        bars = storage.provider_bar_rows(symbol)
        bar = max(bars, key=lambda r: stamp(r["timestamp"]), default=None)
        previous = legacy.get("symbols", {}).get(symbol, {})
        selected = choose_source(bar.get("bar_end") if bar else None,
                                 previous.get("last_source_data_time"), now=now, settings=config)
        if selected != SOURCE or bar is None:
            health[symbol] = {**previous, "source": "settrade_web", "data_kind": "quote_snapshot",
                              "feed_mode": "fallback"}
            if previous.get("status") == "HEALTHY":
                health[symbol]["status"] = "FALLBACK"
            continue
        age = (now - stamp(bar["bar_end"])).total_seconds()
        status = "MARKET_CLOSED" if not active else "DELAYED" if fresh(bar["bar_end"], now, config["max_yahoo_lag_seconds"]) else "STALE"
        today_rows = [r for r in bars if r["trade_date"] == bar["trade_date"]]
        intervals = {}
        for minutes in (5, 10, 15, 30):
            aggregated = aggregate_complete_provider_bars(today_rows, minutes, now=now)
            latest = aggregated[-1] if aggregated else None
            intervals[f"{minutes}m"] = {
                "available": bool(latest), "health": latest.get("health") if latest else "invalid",
                "last_complete_bar_end": None,
                "last_candle_bar_end": latest["bar_end"] if latest else None,
                **{key: latest.get(key) if latest else None for key in (
                    "expected_observations", "actual_observations", "missing_observations", "coverage_ratio", "quality_flags")},
            }
        health[symbol] = {
            "status": status, "source": SOURCE, "data_kind": "provider_1m_bar", "feed_mode": "delayed",
            "last_observation_time": bar["timestamp"], "last_source_data_time": bar["bar_end"],
            "last_successful_received_time": bar["received_at"], "data_delay_seconds": max(0, round(age, 3)),
            "last_complete_bar_end": None, "candle_ready": False, "latency_ms": None,
            "error": None, "quality": "degraded", "candles": intervals,
        }
    return {**legacy, "status": "degraded", "source": "hybrid", "symbols": health,
            "market_open": active, "market_session": (
                "morning" if active and local.time() < time(12, 30) else "afternoon" if active else "closed"),
            "max_yahoo_lag_seconds": config["max_yahoo_lag_seconds"],
            "session_label": "Morning · 09:55–12:30" if active and local.time() < time(12, 30) else "Afternoon · 13:55–16:30" if active else ""}
