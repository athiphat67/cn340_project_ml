"""SET-session Yahoo collector with the existing Playwright fallback."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, time, timedelta
import json
import logging
import os
import re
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
ATTEMPT_JOB_ID = os.environ.get("COLLECTOR_JOB_ID", "cn340-hybrid-collector")
SAFE_ERROR_CATEGORIES = {
    "rate_limit", "stale", "unavailable", "warming_up", "storage_error",
    "blocked", "malformed", "circuit_open", "source_unavailable", "collector_error",
    "provider_cooldown", "symbol_cooldown", "transient", "inactive", "provider_error",
}
ATTEMPT_SOURCES = ("yahoo_chart_1m", "settrade_web", "hybrid")


def build_router(*, settings=None, clock=None):
    """Create the shared provider router used by the host and standalone worker."""
    config = settings or load_settings()
    if clock is None:
        clock = lambda: datetime.now(UTC)
    return ProviderRouter(
        YahooSource(timeout=config["request_timeout_seconds"], clock=clock),
        SettradeBrowserAdapter(clock=clock), settings=config, clock=clock,
    )


def _safe_job_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value):
        raise ValueError("COLLECTOR_JOB_ID must contain only letters, digits, dot, underscore or hyphen")
    return value


def _cycle_attempt_rows(result, *, job_id, scheduled_at, started_at, finished_at,
                        attempted_sources, skipped_sources, source_outcomes, cycle_failure,
                        yahoo_persistence_completed,
                        write_counts, last_success):
    """Build sanitized per-symbol execution rows from observed cycle evidence only."""
    rows = []
    symbols = result.get("symbols", {})
    for symbol in SYMBOLS:
        info = symbols.get(symbol, {})
        sources = set(attempted_sources.get(symbol, set())) | set(skipped_sources.get(symbol, {}))
        if not sources:
            # No provider-specific request was observed, so attribute the row
            # to the hybrid scheduler rather than guessing which source applied.
            sources = {"hybrid"}
        for source in sorted(sources):
            skipped_category = skipped_sources.get(symbol, {}).get(source)
            row_status = "SKIPPED" if skipped_category else (
                ("FAILED" if cycle_failure else "NO_ATTEMPT") if source == "hybrid" else None
            )
            row_category = skipped_category or (cycle_failure if source == "hybrid" else "") or ""
            count = int(write_counts.get((source, symbol), 0))
            if row_status is None:
                outcome = source_outcomes.get((symbol, source))
                if outcome == "success" and cycle_failure:
                    # Yahoo's append completes before Settrade fallback starts.
                    # Completion is tracked explicitly, including empty appends;
                    # Settrade may have persisted an observation before a later
                    # candle write failed.
                    if source == "yahoo_chart_1m" and yahoo_persistence_completed:
                        row_status = "SUCCESS" if count else "SUCCESS_ZERO_RECORDS"
                        row_category = ""
                    else:
                        row_status, row_category = "FAILED", cycle_failure
                elif outcome in SAFE_ERROR_CATEGORIES:
                    row_status, row_category = "FAILED", outcome
                elif cycle_failure:
                    row_status, row_category = "FAILED", cycle_failure
                elif outcome == "success":
                    row_status = "SUCCESS" if count else "SUCCESS_ZERO_RECORDS"
                else:
                    # A result may be supplied by older adapters that do not
                    # expose per-source outcomes. Use the router's final value
                    # only as a compatibility fallback.
                    succeeded = info.get("status") == "OK" and info.get("source") == source
                    if succeeded:
                        row_status = "SUCCESS" if count else "SUCCESS_ZERO_RECORDS"
                    else:
                        row_status, row_category = "FAILED", "source_unavailable"
            key = (source, symbol)
            last_ok = last_success.get(key)
            if row_status in {"SUCCESS", "SUCCESS_ZERO_RECORDS"}:
                last_ok = finished_at
                last_success[key] = last_ok
            rows.append({
                "job_id": job_id, "source": source, "symbol": symbol,
                "scheduled_at": scheduled_at, "started_at": started_at,
                "finished_at": finished_at, "last_success_at": last_ok,
                "status": row_status, "records_written": count,
                "error_details": {"category": row_category} if row_category else {},
            })
    return rows


def _load_attempt_successes(storage, job_id):
    """Restore each source/symbol marker with bounded, source-scoped reads."""
    reader = getattr(storage, "collection_attempt_rows", None)
    if not callable(reader):
        return {}
    result = {}
    for source in ATTEMPT_SOURCES:
        for symbol in SYMBOLS:
            rows = reader(job_id, source=source, symbol=symbol, limit=1, latest_success=True)
            if not isinstance(rows, list):
                continue
            for row in rows:
                last_success_at = row.get("last_success_at")
                if last_success_at:
                    result[(source, symbol)] = last_success_at
                    break
    return result


def _scheduled_slot(now: datetime, session_start: datetime, poll_seconds: int) -> str:
    """Return the observed polling slot, clamped to the session's first slot."""
    epoch = int(now.timestamp())
    slot = datetime.fromtimestamp(epoch // poll_seconds * poll_seconds, UTC)
    return max(slot, session_start.astimezone(UTC)).isoformat()


def _tracked_router_cycle(router, storage, *, now):
    """Capture which symbols actually reached each provider without changing routing."""
    attempted_sources = {symbol: set() for symbol in SYMBOLS}
    source_outcomes = {}
    original_fetch = router.primary.fetch
    original_fallback_fetch = getattr(router.fallback, "fetch_batch", None)
    original_append_bars = getattr(storage, "append_provider_bars", None)
    yahoo_persistence_completed = False

    def tracked_append_bars(rows):
        nonlocal yahoo_persistence_completed
        result = original_append_bars(rows)
        yahoo_persistence_completed = True
        return result

    def category(error, default="collector_error"):
        value = getattr(error, "category", None)
        return value if value in SAFE_ERROR_CATEGORIES else default

    def tracked_fetch(symbols):
        try:
            result = original_fetch(symbols)
        except Exception as error:
            # The adapter call itself failed before it could report per-symbol
            # evidence; conservatively record the symbols in that failed batch.
            for symbol in symbols:
                attempted_sources[symbol].add("yahoo_chart_1m")
                source_outcomes[(symbol, "yahoo_chart_1m")] = category(error)
            raise
        observed = set(result.get("bars", {})) | set(result.get("errors", {}))
        for symbol in observed:
            if symbol in attempted_sources:
                attempted_sources[symbol].add("yahoo_chart_1m")
                if symbol in result.get("errors", {}):
                    error = result["errors"][symbol]
                    source_outcomes[(symbol, "yahoo_chart_1m")] = (
                        error if error in SAFE_ERROR_CATEGORIES else "source_unavailable"
                    )
                else:
                    source_outcomes[(symbol, "yahoo_chart_1m")] = "success"
        return result

    def tracked_fallback_fetch(symbols):
        try:
            result = original_fallback_fetch(symbols)
        except Exception as error:
            for symbol in symbols:
                attempted_sources[symbol].add("settrade_web")
                source_outcomes[(symbol, "settrade_web")] = category(error)
            raise
        # Settrade stops after a hard block. Its returned observations and
        # per-symbol errors identify the symbols it actually reached.
        observed = set(getattr(result, "observations", {}))
        symbol_errors = getattr(router.fallback, "last_symbol_errors", {})
        observed.update(symbol_errors)
        for symbol in observed:
            if symbol in attempted_sources:
                attempted_sources[symbol].add("settrade_web")
                if symbol in symbol_errors:
                    error = symbol_errors[symbol].get("category")
                    source_outcomes[(symbol, "settrade_web")] = (
                        error if error in SAFE_ERROR_CATEGORIES else "source_unavailable"
                    )
                else:
                    source_outcomes[(symbol, "settrade_web")] = "success"
        return result

    cycle_error = None
    cycle_exception = None
    try:
        router.primary.fetch = tracked_fetch
        if callable(original_append_bars):
            storage.append_provider_bars = tracked_append_bars
        if callable(original_fallback_fetch):
            router.fallback.fetch_batch = tracked_fallback_fetch
        reset_counts = getattr(storage, "reset_cycle_write_counts", None)
        if callable(reset_counts):
            reset_counts()
        try:
            result = router.cycle(storage, now=now)
        except StorageError as error:
            cycle_error = error
            result = {"record_type": "collection_cycle", "source": "hybrid", "status": "storage_error",
                      "symbols_ok": 0, "symbols_error": len(SYMBOLS), "symbols": {}}
        except Exception as error:
            cycle_error = error
            cycle_exception = error
            result = {"record_type": "collection_cycle", "source": "hybrid", "status": "collector_error",
                      "symbols_ok": 0, "symbols_error": len(SYMBOLS), "symbols": {}}
    finally:
        router.primary.fetch = original_fetch
        if callable(original_append_bars):
            storage.append_provider_bars = original_append_bars
        if callable(original_fallback_fetch):
            router.fallback.fetch_batch = original_fallback_fetch
    snapshot = getattr(storage, "cycle_write_counts", None)
    write_counts = snapshot() if callable(snapshot) else {}
    if not isinstance(write_counts, dict):
        write_counts = {}
    if cycle_error is not None:
        result["symbols"] = {
            symbol: {"status": "NO_DATA", "source": "hybrid", "primary_error": (
                "storage_error" if isinstance(cycle_error, StorageError) else "collector_error"
            )}
            for symbol, sources in attempted_sources.items() if sources
        }
    retry_at = router.provider_retry_at
    skipped = {}
    for symbol in SYMBOLS:
        state_map = getattr(router, "state", {})
        symbol_state = state_map.get(symbol, {}) if isinstance(state_map, dict) else {}
        state_retry = symbol_state.get("retry_at") if isinstance(symbol_state, dict) else None
        if "yahoo_chart_1m" not in attempted_sources[symbol]:
            if isinstance(retry_at, datetime) and now < retry_at:
                skipped[symbol] = {"yahoo_chart_1m": "provider_cooldown"}
            elif isinstance(state_retry, datetime) and now < state_retry:
                skipped[symbol] = {"yahoo_chart_1m": "symbol_cooldown"}
    return (result, attempted_sources, skipped, write_counts, source_outcomes,
            cycle_exception, yahoo_persistence_completed)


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
    router = router or build_router(settings=config, clock=clock)
    last_window = None
    job_id = _safe_job_id(ATTEMPT_JOB_ID)
    try:
        last_success = _load_attempt_successes(storage, job_id)
    except StorageError as error:
        last_success = {}
        LOG.warning(json.dumps({"event": "collection_attempt_log_unavailable",
                                "error_type": type(error).__name__}, separators=(",", ":")))
    attempt_log_warning_emitted = False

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
            started_at = now.isoformat()
            (result, attempted_sources, skipped_sources, write_counts,
             source_outcomes, cycle_exception, yahoo_persistence_completed) = _tracked_router_cycle(
                router, storage, now=now)
            finished_at = clock().isoformat()
            attempt_rows = _cycle_attempt_rows(
                result, job_id=job_id,
                scheduled_at=_scheduled_slot(now, start, config["poll_seconds"]),
                started_at=started_at, finished_at=finished_at,
                attempted_sources=attempted_sources, skipped_sources=skipped_sources,
                source_outcomes=source_outcomes,
                cycle_failure=("storage_error" if result.get("status") == "storage_error"
                               else "collector_error" if cycle_exception else None),
                yahoo_persistence_completed=yahoo_persistence_completed,
                write_counts=write_counts, last_success=last_success,
            )
            persist_attempts = getattr(storage, "upsert_collection_attempts", None)
            log_status = "unavailable"
            if callable(persist_attempts):
                try:
                    persist_attempts(attempt_rows)
                    log_status = "persisted"
                except StorageError as error:
                    if not attempt_log_warning_emitted:
                        LOG.warning(json.dumps({"event": "collection_attempt_log_write_failed",
                                                "error_type": type(error).__name__}, separators=(",", ":")))
                        attempt_log_warning_emitted = True
                    log_status = "write_failed"
            result["attempt_log_status"] = log_status
            emit({**result, "session": session, "scheduled_at": now.isoformat()})
            if cycle_exception is not None:
                raise cycle_exception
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
