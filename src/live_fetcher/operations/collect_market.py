"""SET-session Yahoo collector with the existing Playwright fallback."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, time, timedelta
import json
import logging
import os
import time as sleep_clock

from .. import SYMBOLS
from ..market_data.feed_policy import THAI, load_settings
from ..market_data.fetch_once import finalize_session_candles
from ..market_data.provider_router import ProviderRouter
from ..market_data.settrade_browser import SettradeBrowserAdapter
from ..market_data.supabase_storage import StorageError, SupabaseStorage
from ..market_data.yfinance_source import YahooSource
from ..prediction.trading_calendar import CalendarError, load_calendar
from .collect_settrade import STOP_EXIT_CODE

LOG = logging.getLogger(__name__)


def next_window(now, calendar, settings):
    local = now.astimezone(THAI)
    day = local.date()
    if calendar.is_trading_day(day):
        for session in settings["sessions"]:
            start = datetime.combine(day, time.fromisoformat(session["start"]), THAI)
            end = datetime.combine(day, time.fromisoformat(session["drain_until"]), THAI)
            if local < end:
                return session["name"], start, end
    day = calendar.next_trading_day(day)
    session = settings["sessions"][0]
    return (session["name"], datetime.combine(day, time.fromisoformat(session["start"]), THAI),
            datetime.combine(day, time.fromisoformat(session["drain_until"]), THAI))


def run_continuous(storage, *, calendar, on_event=None, settings=None, router=None,
                   clock=lambda: datetime.now(UTC), sleep=sleep_clock.sleep,
                   finalize=finalize_session_candles):
    config = settings or load_settings()
    router = router or ProviderRouter(YahooSource(timeout=config["request_timeout_seconds"], clock=clock),
                                     SettradeBrowserAdapter(clock=clock), settings=config, clock=clock)
    last_window = None

    def emit(event):
        LOG.info(json.dumps(event, separators=(",", ":")))
        if on_event:
            on_event(event)

    try:
        while True:
            now = clock()
            session, start, end = next_window(now, calendar, config)
            window = (start.date(), session)
            if window != last_window:
                if last_window is not None and not router.browser_stopped:
                    previous_day, previous_name = last_window
                    previous = next(s for s in config["sessions"] if s["name"] == previous_name)
                    try:
                        finalize(storage, "settrade_web",
                                 datetime.combine(previous_day, time.fromisoformat(previous["start"]), THAI),
                                 datetime.combine(previous_day, time.fromisoformat(previous["end"]), THAI))
                    except StorageError:
                        emit({"record_type": "collection_cycle", "status": "storage_error",
                              "source": "hybrid", "symbols_ok": 0, "symbols_error": len(SYMBOLS)})
                        sleep(config["poll_seconds"])
                        continue
                router.close_browser()
                last_window = window
            if now < start:
                emit({"record_type": "collection_wait", "source": "hybrid", "session": session,
                      "next_start": start.isoformat()})
                sleep(min(60, (start - now).total_seconds()))
                continue
            try:
                result = router.cycle(storage, now=now)
            except StorageError:
                # Re-fetch today's provider bars after recovery. Never turn a DB error into source fallback.
                result = {"record_type": "collection_cycle", "source": "hybrid", "status": "storage_error",
                          "symbols_ok": 0, "symbols_error": len(SYMBOLS)}
            emit({**result, "session": session, "scheduled_at": now.isoformat()})
            # Skip missed ticks after a slow provider; never replay a burst of requests.
            current = clock()
            epoch = current.timestamp()
            next_tick = (int(epoch) // config["poll_seconds"] + 1) * config["poll_seconds"]
            sleep(max(0.01, min(next_tick - epoch, (end - current).total_seconds())))
    finally:
        router.close_browser()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="Yahoo-only read preview; no database/browser writes")
    mode.add_argument("--continuous", action="store_true", help="persist live sessions; requires explicit --apply")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.once and args.apply:
        parser.error("--once is read-only")
    if args.continuous and not args.apply:
        parser.error("--continuous requires --apply to enable persistence")
    config = load_settings()
    calendar = load_calendar()
    now = datetime.now(THAI)
    if args.once:
        if not calendar.is_trading_day(now.date()):
            print(json.dumps({"status": "market_closed", "symbols": list(SYMBOLS)}))
            return
        result = YahooSource(timeout=config["request_timeout_seconds"]).fetch(SYMBOLS)
        print(json.dumps({"status": "preview", "source": "yahoo_chart_1m",
                          "rows": {s: len(rows) for s, rows in result["bars"].items()},
                          "errors": result["errors"], "invalid_rows": result["invalid_rows"]}))
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    missing = [key for key in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY") if not os.environ.get(key)]
    if missing:
        parser.exit(STOP_EXIT_CODE, "Missing required environment: " + ", ".join(missing) + "\n")
    try:
        storage = SupabaseStorage(os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""))
        run_continuous(storage, calendar=calendar, settings=config)
    except CalendarError:
        parser.exit(STOP_EXIT_CODE, "Reviewed SET calendar is unavailable\n")
    except Exception as error:
        LOG.error("Hybrid collector stopped (%s)", type(error).__name__)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
