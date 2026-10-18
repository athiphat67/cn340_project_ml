"""Poll Yahoo first, with bounded per-symbol recovery and a latched browser circuit."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

from .. import SYMBOLS
from .feed_policy import THAI, fresh, load_settings, stamp
from .fetch_once import fetch_once
from .yfinance_source import SOURCE


class ProviderRouter:
    def __init__(self, primary, fallback, *, settings: dict | None = None, clock=None):
        self.primary, self.fallback = primary, fallback
        self.settings = settings or load_settings()
        self.clock = clock or (lambda: datetime.now(UTC))
        self.state = {s: {"failures": 0, "successes": 0, "fallback": False,
                          "retry_at": None, "error": None, "latest": None} for s in SYMBOLS}
        self.browser_stopped = False

    def cycle(self, storage, *, now: datetime | None = None) -> dict:
        now = now or self.clock()
        local = now.astimezone(THAI)
        config = self.settings
        due = tuple(s for s in SYMBOLS if self.state[s]["retry_at"] is None or now >= self.state[s]["retry_at"])
        result = self.primary.fetch(due) if due else {"bars": {}, "errors": {}, "invalid_rows": {}}
        bars = [bar for rows in result["bars"].values() for bar in rows]
        written = storage.append_provider_bars(bars)
        warm_start = time(9, 55) if local.time() < time(13, 55) else time(13, 55)
        warm_until = datetime.combine(local.date(), warm_start, THAI) + timedelta(seconds=config["max_yahoo_lag_seconds"])
        for symbol in due:
            state = self.state[symbol]
            rows = result["bars"].get(symbol, [])
            latest = max((stamp(r["bar_end"]) for r in rows), default=None)
            if latest:
                state["latest"] = latest
            available = fresh(latest, now, config["max_yahoo_lag_seconds"])
            if available:
                state.update(failures=0, retry_at=None, error=None, successes=state["successes"] + 1)
                if state["successes"] >= config["recovery_threshold"]:
                    state["fallback"] = False
                continue
            error = result["errors"].get(symbol, "stale")
            if error == "unavailable" and local < warm_until:
                state.update(error="warming_up", retry_at=None, successes=0)
                continue
            failures = state["failures"] + 1
            cooldown = config["rate_limit_retry_seconds"] if error == "rate_limit" else config["retry_seconds"]
            state.update(failures=failures, successes=0, error=error,
                         retry_at=now + timedelta(seconds=min(cooldown * 2 ** min(failures - 1, 3), 900)))
            if failures >= config["failure_threshold"]:
                state["fallback"] = True

        # Browser source validates Open1/Open2 itself. No fallback polling during lunch/drain.
        browser_window = time(9, 55) <= local.time() < time(12, 30) or time(13, 55) <= local.time() < time(16, 30)
        needed = tuple(s for s in SYMBOLS if self.state[s]["fallback"])
        fallback_result = {}
        if needed and browser_window and not self.browser_stopped:
            fallback_result = fetch_once(self.fallback, storage, clock=self.clock, symbols=needed)
            category = fallback_result.get("recovery", {}).get("error_category")
            if category in {"blocked", "malformed", "circuit_open"} or getattr(self.fallback, "circuit_reason", None):
                self.browser_stopped = True
                self.fallback.close()
        symbols = {}
        for symbol, state in self.state.items():
            fallback_ok = fallback_result.get("symbols", {}).get(symbol, {}).get("status") == "OK"
            primary_ok = fresh(state["latest"], now, config["max_yahoo_lag_seconds"])
            symbols[symbol] = {
                "status": "OK" if fallback_ok or primary_ok else "NO_DATA",
                "source": "settrade_web" if fallback_ok else SOURCE,
                "mode": "fallback" if fallback_ok else "delayed" if primary_ok else state["error"] or "unavailable",
                "primary_error": state["error"], "fallback_active": state["fallback"],
                "invalid_rows": result["invalid_rows"].get(symbol, 0),
            }
        return {"record_type": "collection_cycle", "source": "hybrid",
                "status": "ok" if all(v["status"] == "OK" for v in symbols.values()) else "partial",
                "symbols": symbols, "symbols_ok": sum(v["status"] == "OK" for v in symbols.values()),
                "symbols_error": sum(v["status"] != "OK" for v in symbols.values()),
                "bars_appended": written, "candles_upserted": fallback_result.get("candles_upserted", 0),
                "browser_circuit_open": self.browser_stopped}

    def close_browser(self):
        self.fallback.close()
