"""Read-only PiSecurities MT5 demo probe for a Windows GitHub Actions runner."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from zoneinfo import ZoneInfo


THAI = ZoneInfo("Asia/Bangkok")
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")


class Observations:
    """Validate candidate bars and retain revisions without inventing missing trades."""

    def __init__(self, clock_mode="utc"):
        if clock_mode not in ("utc", "broker-wall-bangkok"):
            raise ValueError("unsupported MT5 clock mode")
        self.clock_mode = clock_mode
        self.seen = {}
        self.fresh_bars = {}
        self.fresh_cycles = {}
        self.last_fresh = {}

    def observe(self, symbol, rates, received, max_age):
        if received.tzinfo is None or max_age <= 0:
            raise ValueError("aware receipt and positive freshness threshold required")
        events, closed = [], {}
        invalid = duplicates = unfinished = 0
        for rate in rates:
            try:
                epoch = float(rate["time"])
                if not math.isfinite(epoch) or epoch % 60:
                    raise ValueError("unaligned timestamp")
                raw_epoch = epoch
                start = datetime.fromtimestamp(epoch, UTC)
                if self.clock_mode == "broker-wall-bangkok":
                    start = start.replace(tzinfo=THAI).astimezone(UTC)
                    epoch = start.timestamp()
                prices = {k: float(rate[k]) for k in ("open", "high", "low", "close")}
                volumes = {k: float(rate[k]) for k in ("tick_volume", "real_volume", "spread")}
                if (any(not math.isfinite(v) or v <= 0 for v in prices.values())
                        or any(not math.isfinite(v) or v < 0 or not v.is_integer() for v in volumes.values())
                        or prices["high"] < max(prices.values()) or prices["low"] > min(prices.values())):
                    raise ValueError("invalid OHLCV")
                if start > received:
                    raise ValueError("future timestamp")
                if start + timedelta(minutes=1) > received:
                    unfinished += 1
                    continue
                values = {**prices, **{k: int(v) for k, v in volumes.items()}, "raw_mt5_epoch": int(raw_epoch)}
                if epoch in closed:
                    duplicates += 1
                    if closed[epoch] != values:
                        raise ValueError("conflicting duplicate")
                closed[epoch] = values
            except (ValueError, TypeError, KeyError, OverflowError, OSError):
                invalid += 1
        # A malformed response is evidence of a failed cycle, never an admitted batch.
        if invalid:
            self.last_fresh[symbol] = False
            return [{"type": "cycle_quality", "symbol": symbol, "received_at_utc": received.isoformat(),
                     "invalid_rows": invalid, "fresh": False}]
        fresh = bool(closed) and 0 <= received.timestamp() - max(closed) - 60 <= max_age
        self.last_fresh[symbol] = fresh
        if fresh:
            self.fresh_cycles[symbol] = self.fresh_cycles.get(symbol, 0) + 1
            self.fresh_bars.setdefault(symbol, set()).add(max(closed))
        repeated = 0
        for epoch, values in sorted(closed.items()):
            key = (symbol, epoch)
            previous, revision = self.seen.get(key, (None, -1))
            if previous == values:
                repeated += 1
                continue
            self.seen[key] = (values, revision + 1)
            utc, local = stamp(int(epoch))
            events.append({"type": "bar_observation", "symbol": symbol, **values,
                           "source": "mt5_demo_candidate", "timestamp_convention": "bar_open",
                           "clock_mode": self.clock_mode,
                           "bar_time_utc": utc, "bar_time_bangkok": local,
                           "bar_end_utc": datetime.fromtimestamp(epoch + 60, UTC).isoformat(),
                           "received_at_utc": received.isoformat(), "revision_no": revision + 1,
                           "bar_age_seconds": received.timestamp() - epoch,
                           "fresh": 0 <= received.timestamp() - epoch - 60 <= max_age})
        times = sorted(closed)
        # Diagnostic only: lunch/overnight/no-trade minutes are not proven missing bars.
        gaps = sum(int((b - a) / 60) - 1 for a, b in zip(times, times[1:]))
        events.append({"type": "cycle_quality", "symbol": symbol, "received_at_utc": received.isoformat(),
                       "closed_bars": len(closed), "invalid_rows": 0, "unfinished_rows": unfinished,
                       "duplicate_rows": duplicates, "unchanged_rows": repeated,
                       "unobserved_grid_minutes": gaps, "fresh": fresh})
        return events

    def verified(self, symbols):
        return all(self.last_fresh.get(s, False) and self.fresh_cycles.get(s, 0) >= 2
                   and len(self.fresh_bars.get(s, ())) >= 2 for s in symbols)


def stamp(value: int, clock_mode: str = "utc") -> tuple[str, str]:
    utc = datetime.fromtimestamp(value, UTC)
    if clock_mode == "broker-wall-bangkok":
        utc = utc.replace(tzinfo=THAI).astimezone(UTC)
    return utc.isoformat(), utc.astimezone(THAI).isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, choices=(15, 45, 60), default=45)
    parser.add_argument("--output", type=Path, default=Path("outputs/mt5_probe/observations.jsonl"))
    parser.add_argument("--max-age-seconds", type=int, default=180, help="maximum lag since bar close")
    parser.add_argument("--window-bars", type=int, default=180, help="overlapping M1 window per cycle")
    parser.add_argument("--clock-mode", choices=("utc", "broker-wall-bangkok"), default="utc",
                        help="explicit interpretation of broker clock; preserve raw MT5 epoch")
    parser.add_argument("--existing-session", action="store_true", help="use the terminal's currently connected demo session")
    parser.add_argument("--portable", action="store_true", help="start MT5 using the terminal's portable data directory")
    parser.add_argument("--timeout-seconds", type=int, default=60, help="MT5 initialization timeout")
    args = parser.parse_args()
    if args.max_age_seconds <= 0 or not 2 <= args.window_bars <= 10_000 or not 1 <= args.timeout_seconds <= 300:
        parser.error("positive max age, window-bars 2–10000 and timeout 1–300 seconds required")

    login, password, server = (os.environ.get(name, "") for name in
                               ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"))
    if not args.existing_session and (not login.isdecimal() or not password or not server):
        print("Configure MT5_LOGIN, MT5_PASSWORD, and MT5_SERVER as Actions secrets.", file=sys.stderr)
        return 2

    symbols = [item.strip() for item in os.environ.get("MT5_SYMBOLS", "ADVANC,KBANK").split(",")]
    if not symbols or len(symbols) > 12 or any(not SYMBOL_RE.fullmatch(item) for item in symbols):
        print("MT5_SYMBOLS must be a comma-separated list of up to 12 exact Market Watch names.", file=sys.stderr)
        return 2

    terminal = Path(os.environ.get("MT5_TERMINAL_PATH") or r"C:\Program Files\MetaTrader 5\terminal64.exe")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    import MetaTrader5 as mt5

    options = {"path": str(terminal), "timeout": args.timeout_seconds * 1000}
    if args.portable:
        options["portable"] = True
    if not args.existing_session:
        options.update(login=int(login), password=password, server=server)
    if not mt5.initialize(**options):
        error_code = mt5.last_error()[0]
        print(f"MT5 initialize failed (code {error_code}); check terminal URL/path and demo server.", file=sys.stderr)
        return 1

    found, symbol_metadata = [], []
    try:
        terminal_info, account = mt5.terminal_info(), mt5.account_info()
        if (terminal_info is None or not terminal_info.connected or account is None
                or account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO):
            print("MT5 is not connected to a demo account; stopping without collecting.", file=sys.stderr)
            return 1

        for symbol in symbols:
            info = mt5.symbol_info(symbol)
            if info is None:
                match = re.match(r"[A-Za-z]+", symbol)
                root = match.group(0) if match else symbol
                candidates = sorted(item.name for item in (mt5.symbols_get() or ())
                                    if item.name.upper().startswith(root.upper()))[:12]
                print(f"Symbol not found: {symbol}; possible exact names: {candidates}", file=sys.stderr)
                continue
            if not mt5.symbol_select(symbol, True):
                print(f"Could not select symbol {symbol}; MT5 code {mt5.last_error()[0]}.", file=sys.stderr)
                continue
            found.append(symbol)
            symbol_metadata.append({"symbol": symbol, "currency_profit": info.currency_profit,
                                    "chart_mode": info.chart_mode, "trade_calc_mode": info.trade_calc_mode})

        if not found:
            return 1

        def record(row: dict) -> None:
            with args.output.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")

        record({"type": "feed_metadata", "source": "mt5_demo_candidate", "demo": True,
                "broker_company": account.company, "requested_symbols": symbols, "found_symbols": found,
                "symbols": symbol_metadata,
                "clock_mode": args.clock_mode,
                "source_admission": "UNVERIFIED_FOR_PYTHON_FEED", "persistence": "local_artifact_only"})
        observations = Observations(args.clock_mode)
        for symbol in found:
            history = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, 10_000)
            if history is None:
                record({"type": "history_error", "symbol": symbol,
                        "mt5_error_code": mt5.last_error()[0], "checked_at_utc": datetime.now(UTC).isoformat()})
                continue
            first = stamp(int(history[0]["time"]), args.clock_mode) if len(history) else (None, None)
            last = stamp(int(history[-1]["time"]), args.clock_mode) if len(history) else (None, None)
            record({"type": "history_summary", "symbol": symbol, "bar_count": len(history),
                    "first_raw_mt5_epoch": int(history[0]["time"]) if len(history) else None,
                    "last_raw_mt5_epoch": int(history[-1]["time"]) if len(history) else None,
                    "clock_mode": args.clock_mode,
                    "first_bar_utc": first[0], "first_bar_bangkok": first[1],
                    "last_bar_utc": last[0], "last_bar_bangkok": last[1],
                    "checked_at_utc": datetime.now(UTC).isoformat()})

        deadline = time.monotonic() + args.minutes * 60
        while time.monotonic() < deadline:
            cycle_started = time.monotonic()
            for symbol in found:
                rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, args.window_bars)
                received = datetime.now(UTC)  # Receipt follows this symbol's completed fetch.
                if rates is None or not len(rates):
                    observations.last_fresh[symbol] = False
                    record({"type": "poll_error", "symbol": symbol,
                            "mt5_error_code": mt5.last_error()[0], "received_at_utc": received.isoformat()})
                    continue
                events = observations.observe(symbol, rates, received, args.max_age_seconds)
                for row in events:
                    record(row)
                print(json.dumps(events[-1]), flush=True)
            time.sleep(max(0, min(60 - (time.monotonic() - cycle_started), deadline - time.monotonic())))
        verified = observations.verified(symbols)
        record({"type": "probe_summary", "fresh_cycles": observations.fresh_cycles,
                "distinct_fresh_bars": {s: len(v) for s, v in observations.fresh_bars.items()},
                "status": "FRESH_CYCLES_OBSERVED" if verified else "LIVE_DATA_UNVERIFIED",
                "production_ready": False})
    finally:
        mt5.shutdown()

    print(f"Probe finished. Read-only observations saved to {args.output}.")
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
