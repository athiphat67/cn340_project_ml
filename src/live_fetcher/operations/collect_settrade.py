"""Settrade browser collector for a market session or a persistent cloud host."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, time, timedelta
import json
import logging
import os
import time as sleep_clock
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .. import SESSIONS
from ..market_data.fetch_once import fetch_once, finalize_session_candles
from ..market_data.settrade_browser import SettradeBrowserAdapter
from ..market_data.supabase_storage import SupabaseStorage
from ..prediction.trading_calendar import CalendarError, SetTradingCalendar, load_calendar

THAI = ZoneInfo("Asia/Bangkok")
LOG = logging.getLogger(__name__)
BLOCKING_CATEGORIES = {"blocked", "circuit_open", "malformed"}
STOP_EXIT_CODE = 78


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _record(payload: dict[str, Any], on_event: Callable[[dict[str, Any]], None] | None) -> None:
    LOG.info(json.dumps(payload, separators=(",", ":")))
    if on_event is not None:
        on_event(payload)


def _session_bounds(day, session: str) -> tuple[datetime, datetime]:
    try:
        _, start_text, end_text = next(item for item in SESSIONS if item[0] == session)
    except StopIteration as error:
        raise ValueError(f"unsupported SET session: {session}") from error
    return (
        datetime.combine(day, time.fromisoformat(start_text), THAI),
        datetime.combine(day, time.fromisoformat(end_text), THAI),
    )


def run_session(
    session: str,
    source: SettradeBrowserAdapter,
    storage: SupabaseStorage,
    *,
    calendar: SetTradingCalendar,
    clock: Callable[[], datetime] = _utc_now,
    sleep: Callable[[float], None] = sleep_clock.sleep,
    fetch: Callable[..., dict[str, Any]] = fetch_once,
    finalize: Callable[[SupabaseStorage, str, datetime, datetime], dict[str, int]] = finalize_session_candles,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Collect one named market session on fixed minute boundaries."""
    local_now = clock().astimezone(THAI)
    if not calendar.is_trading_day(local_now.date()):
        return {"status": "market_closed", "session": session, "source": source.source_id}
    start, end = _session_bounds(local_now.date(), session)
    if local_now >= end:
        return {"status": "window_elapsed", "session": session, "source": source.source_id}
    slot = max(start, local_now.replace(second=0, microsecond=0))
    cycles = 0
    skipped_slots = 0
    while slot < end:
        local_now = clock().astimezone(THAI)
        if local_now < slot:
            sleep((slot - local_now).total_seconds())
            local_now = clock().astimezone(THAI)
        if local_now >= end:
            break
        if local_now >= slot + timedelta(minutes=1):
            while slot <= local_now:
                slot += timedelta(minutes=1)
                skipped_slots += 1
            continue
        try:
            result = fetch(source, storage, clock=clock)
        except Exception as error:
            LOG.exception("Settrade collection cycle failed")
            return {"status": "error", "session": session, "source": source.source_id,
                    "error_type": type(error).__name__, "cycles": cycles, "skipped_slots": skipped_slots}
        cycles += 1
        _record({
            "record_type": "collection_cycle", "source": source.source_id, "session": session,
            "scheduled_at": slot.isoformat(), "status": result.get("status"),
            "batch_id": result.get("batch_id"),
            "symbols_ok": sum(item.get("status") == "OK" for item in result.get("symbols", {}).values()),
            "symbols_error": sum(item.get("status") != "OK" for item in result.get("symbols", {}).values()),
            "candles_upserted": result.get("candles_upserted", 0),
            "recovery": result.get("recovery", {}),
            "source_symbol_errors": getattr(source, "last_symbol_errors", {}),
        }, on_event)
        category = result.get("recovery", {}).get("error_category")
        if category is None:
            category = getattr(source, "circuit_reason", None)
        if category in BLOCKING_CATEGORIES:
            return {"status": "stopped_on_source_error", "session": session,
                    "source": source.source_id, "cycles": cycles, "skipped_slots": skipped_slots,
                    "error_category": category}
        slot += timedelta(minutes=1)
        local_now = clock().astimezone(THAI)
        while slot <= local_now:
            slot += timedelta(minutes=1)
            skipped_slots += 1
    try:
        finalized = finalize(storage, source.source_id, start, end)
    except Exception as error:
        LOG.exception("Settrade session candle finalization failed")
        return {"status": "finalization_error", "session": session, "source": source.source_id,
                "cycles": cycles, "skipped_slots": skipped_slots,
                "error_type": type(error).__name__}
    return {"status": "completed_window", "session": session, "source": source.source_id,
            "cycles": cycles, "skipped_slots": skipped_slots, "candles_finalized": finalized}


def next_collection_window(
    now: datetime, calendar: SetTradingCalendar,
) -> tuple[str, datetime, datetime]:
    """Return the current or next reviewed collection window in Bangkok time."""
    local_now = now.astimezone(THAI)
    day = local_now.date()
    if calendar.is_trading_day(day):
        for session, _start, _end in SESSIONS:
            start, end = _session_bounds(day, session)
            if local_now < end:
                return session, start, end
    day = calendar.next_trading_day(day)
    session = SESSIONS[0][0]
    start, end = _session_bounds(day, session)
    return session, start, end


def run_continuous(
    storage: SupabaseStorage,
    *,
    calendar: SetTradingCalendar,
    source_factory: Callable[[], Any] = SettradeBrowserAdapter,
    clock: Callable[[], datetime] = _utc_now,
    sleep: Callable[[float], None] = sleep_clock.sleep,
    run: Callable[..., dict[str, Any]] = run_session,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Wait between sessions without keeping Chromium open; stop on source errors."""
    while True:
        session, start, _end = next_collection_window(clock(), calendar)
        remaining = (start - clock().astimezone(THAI)).total_seconds()
        if remaining > 0:
            _record({"record_type": "collection_wait", "session": session,
                     "next_start": start.isoformat()}, on_event)
            sleep(remaining)
            # Recheck the clock after waking; the host may have been suspended.
            continue
        with source_factory() as source:
            result = run(session, source, storage, calendar=calendar, clock=clock, sleep=sleep, on_event=on_event)
        _record({"record_type": "collection_session", **result}, on_event)
        if result["status"] not in {"completed_window", "market_closed", "window_elapsed"}:
            return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--session", choices=("morning", "afternoon"))
    mode.add_argument("--continuous", action="store_true", help="wait for each reviewed SET session")
    args = parser.parse_args()
    missing = [name for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY") if not os.environ.get(name)]
    if missing:
        parser.exit(STOP_EXIT_CODE, "Missing required environment: " + ", ".join(missing) + "\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        calendar = load_calendar()
        storage = SupabaseStorage(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
        if args.continuous:
            result = run_continuous(storage, calendar=calendar)
        else:
            with SettradeBrowserAdapter() as source:
                result = run_session(args.session, source, storage, calendar=calendar)
    except CalendarError:
        LOG.error("Reviewed SET calendar unavailable; update the calendar before restarting")
        raise SystemExit(STOP_EXIT_CODE)
    except Exception as error:
        LOG.error("Collector failed (%s); inspect host/browser/database readiness", type(error).__name__)
        raise SystemExit(1)
    print(json.dumps(result, separators=(",", ":")))
    if result["status"] not in {"completed_window", "market_closed", "window_elapsed"}:
        raise SystemExit(STOP_EXIT_CODE if result["status"] == "stopped_on_source_error" else 1)


if __name__ == "__main__":
    main()
