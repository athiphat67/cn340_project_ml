"""Keep the loopback database current from Yahoo without blocking the dashboard.

On server start, and then every ``interval_seconds``, fetch Yahoo 1-minute bars from
the latest stored trade date onward and refresh Yahoo external daily history, then
check SET for XD dates once a day. All imports are idempotent, so a repeated or
overlapping run appends nothing new.
Raw files go under ``outputs/auto_backfill``: a run that appends nothing keeps none,
and files older than ``raw_keep_days`` are removed, so a pack left running does not
fill the disk.
Rows keep their real receipt time, so a round never sees data received after its
cutoff (see ``input_snapshot.build_snapshot``).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import shutil
import threading
import traceback
from typing import Any

from ..prediction.prediction_schedule import THAI

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = ROOT / "configs/live_market_data.json"
AUTO_DIR = ROOT / "outputs/auto_backfill"
DEFAULTS = {"interval_seconds": 300, "external_lookback_days": 160, "external_min_interval_seconds": 21600, "raw_keep_days": 3,
            # Bangkok times just after New York closes and after Tokyo and Hong Kong open (Yahoo lags ~20 min).
            "external_refresh_times": ["04:30", "07:30", "08:50", "09:10"],
            "bar_symbols": ["ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"]}

XD_RETRY = timedelta(minutes=30)

STATUS: dict[str, Any] = {"state": "IDLE"}
_lock = threading.Lock()
_click_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="click-refresh")
CLICK_TIMEOUT_SECONDS = 25
CLICK_REUSE_SECONDS = 60


def load_settings(path: Path = CONFIG_PATH) -> dict[str, Any]:
    settings = json.loads(path.read_text(encoding="utf-8")).get("auto_backfill", {})
    return {**DEFAULTS, **settings}


def _latest_date(store, table: str, column: str, symbol: str, source: str | None = None) -> date | None:
    query = [("select", column), ("symbol", f"eq.{symbol}"), ("order", f"{column}.desc"), ("limit", "1")]
    if source:
        query.append(("source", f"eq.{source}"))
    rows = store._request("GET", table, query=query) or []
    return date.fromisoformat(rows[0][column]) if rows else None


def refresh_bars(store, symbols: list[str], today: date) -> dict[str, Any]:
    import yfinance as yf
    from src.data_ingestion.intraday_1m.collector import collect, write_outputs
    from src.data_ingestion.intraday_1m.supabase_import import import_to_supabase, prepare_import

    latest = [_latest_date(store, "market_bars_1m", "trade_date", s, "yahoo_chart_1m") for s in symbols]
    # Re-read the latest stored day: it may have been captured mid-session.
    start = min(latest) if all(latest) else None
    rows, result = collect(yf.download, end_date=today, raw_root=AUTO_DIR / "raw",
                           symbols=tuple(symbols), start_date=start)
    manifest = result["manifest"]
    raw_dir = Path(manifest["raw_run_dir"])
    csv_dir = AUTO_DIR / "csv" / manifest["run_id"]
    write_outputs(rows, result, csv_dir, charts=False)
    prepared, _ = prepare_import(raw_dir / "manifest.json", csv_dir)
    appended = import_to_supabase(prepared, storage=store)
    if not appended:
        # Nothing new reached the database, so these files only repeat stored rows.
        for folder in (raw_dir, csv_dir):
            shutil.rmtree(folder, ignore_errors=True)
    return {"run_id": manifest["run_id"], "from": manifest["requested_start"],
            "rows": len(prepared), "appended": appended, "kept_files": bool(appended)}


def refresh_external(store, today: date, lookback_days: int) -> dict[str, Any]:
    from scripts.import_yahoo_external_daily import SYMBOLS, fetch_run, prepare

    latest = [_latest_date(store, "yahoo_external_daily", "trade_date", s) for s in SYMBOLS]
    start = (min(latest) - timedelta(days=5)) if all(latest) else today - timedelta(days=lookback_days)
    manifest = Path(fetch_run(AUTO_DIR / "external", start.isoformat(),
                              (today + timedelta(days=1)).isoformat()))
    rows, rejected = prepare(manifest)
    for i in range(0, len(rows), 250):
        store._request("POST", "yahoo_external_daily", query=[("on_conflict", "symbol,trade_date,retrieved_at")],
                       rows=rows[i:i + 250], prefer="resolution=ignore-duplicates,return=minimal")
    return {"from": start.isoformat(), "rows": len(rows), "rejected": len(rejected)}


def refresh_settrade(store, symbols: list[str], now: datetime) -> dict[str, Any]:
    """Settrade Open API tail; NOT_CONFIGURED without credentials, never an error."""
    from ..market_data import settrade_openapi
    from ..prediction.trading_calendar import load_calendar

    if not settrade_openapi.configured():
        return {"skipped": "not_configured"}
    day = now.astimezone(THAI).date()
    if not load_calendar().is_trading_day(day):
        return {"skipped": "not_a_trading_day"}
    result = settrade_openapi.refresh(store, symbols, day)
    return {"settrade_status": result.pop("status"), **result}


SET_WEB_HOURS = (time(10, 0), time(16, 45))  # the chart has nothing new outside trading hours


def refresh_set_web(store, symbols: list[str], now: datetime, *, reader=None) -> dict[str, Any]:
    """SET website chart tail during trading hours; one headless browser for all symbols."""
    from ..market_data import set_web_chart
    from ..prediction.trading_calendar import load_calendar

    now = now.astimezone(THAI)
    if not load_calendar().is_trading_day(now.date()):
        return {"skipped": "not_a_trading_day"}
    if not SET_WEB_HOURS[0] <= now.time().replace(tzinfo=None) <= SET_WEB_HOURS[1]:
        return {"skipped": "outside_trading_hours"}
    result = set_web_chart.refresh(store, symbols, now.date(), reader=reader)
    last = [item.get("last_bar") for item in result["symbols"].values() if item.get("last_bar")]
    return {"set_web_status": result.pop("status"), "last_bar": max(last) if last else None, **result}


YAHOO_CHECK_AFTER = time(17, 15)  # Yahoo's ~30 min delay has delivered the 16:29 bar by then


def check_yahoo(store, symbols: list[str], now: datetime, *, directory: Path | None = None) -> dict[str, Any]:
    """Once per trading day after the close: compare Yahoo with the SET chart (warnings only)."""
    from ..market_data import set_web_chart
    from ..prediction.trading_calendar import load_calendar

    now = now.astimezone(THAI)
    if not load_calendar().is_trading_day(now.date()) or now.time().replace(tzinfo=None) < YAHOO_CHECK_AFTER:
        return {"skipped": "not_after_close"}
    directory = directory or set_web_chart.CHECK_DIR
    if (directory / f"{now.date().isoformat()}.json").is_file():
        return {"skipped": "checked_today"}
    report = set_web_chart.daily_check(store, symbols, now.date())
    path = set_web_chart.write_check(report, directory)
    warned = {symbol: item["warnings"] for symbol, item in report["symbols"].items() if item["warnings"]}
    return {"ok": report["ok"], "symbols": len(report["symbols"]), "warnings": warned, "report": str(path)}


def prune_raw(now: datetime, keep_days: int, root: Path | None = None) -> int:
    """Remove backfill run folders older than ``keep_days``; return how many were removed."""
    root = root or AUTO_DIR
    cutoff = now.timestamp() - keep_days * 86400
    removed = 0
    if not root.is_dir():
        return 0
    # Run folders sit in raw/, csv/ and external/; older layouts kept them at the top level.
    for group in [root, *(root / name for name in ("raw", "csv", "external"))]:
        for folder in group.iterdir() if group.is_dir() else ():
            if folder.is_dir() and folder.name not in ("raw", "csv", "external") and folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
    return removed


def external_due(now: datetime, settings: dict[str, Any]) -> bool:
    """Due after the minimum interval, or once a scheduled time has passed since the last refresh."""
    last = STATUS.get("external_refreshed_at")
    if last is None:
        return True
    last = datetime.fromisoformat(last)
    if (now - last).total_seconds() >= settings["external_min_interval_seconds"]:
        return True
    today = now.astimezone(THAI).date()
    return any(last < datetime.combine(today, time.fromisoformat(value), tzinfo=THAI) <= now
               for value in settings["external_refresh_times"])


def refresh_yahoo_now(*, store=None, now: datetime | None = None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Newest Yahoo bars before a Predict click. Never raises and never delays the click beyond the timeout."""
    from ..prediction.trading_calendar import load_calendar

    now = now or datetime.now(THAI)
    settings = {**DEFAULTS, **(settings or load_settings())}

    def job():
        with _lock:  # a background run may be fetching the same bars; wait for it, then reuse its result
            result = {}
            last = STATUS.get("bars_refreshed_at")
            if last and (datetime.now(THAI) - datetime.fromisoformat(last)).total_seconds() < CLICK_REUSE_SECONDS:
                result["bars_1m"] = {"skipped": "refreshed_recently"}
            else:
                result["bars_1m"] = refresh_bars(target, settings["bar_symbols"], now.astimezone(THAI).date())
                STATUS["bars_refreshed_at"] = datetime.now(THAI).isoformat()
            if external_due(now, settings):
                result["external_daily"] = refresh_external(target, now.astimezone(THAI).date(),
                                                            settings["external_lookback_days"])
                STATUS["external_refreshed_at"] = datetime.now(THAI).isoformat()
            return result

    try:
        if not load_calendar().is_trading_day(now.astimezone(THAI).date()):
            return {"skipped": "not_a_trading_day"}
        if store is None:
            from .local_data import local_storage
            store = local_storage()
        target = store
        return _click_pool.submit(job).result(timeout=CLICK_TIMEOUT_SECONDS)
    except FutureTimeout:
        return {"skipped": "still_refreshing"}  # predict with the stored bars; the refresh keeps running
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"[:300]}


def refresh_settrade_now(*, now: datetime | None = None) -> dict[str, Any]:
    """Just-in-time tail refresh before a Predict click; errors are returned, not raised."""
    try:
        from .local_data import local_storage
        settings = load_settings()
        result = refresh_settrade(local_storage(), settings["bar_symbols"], now or datetime.now(THAI))
        STATUS.setdefault("parts", {})["settrade_1m"] = {"status": "PASS", **result,
                                                         "refreshed_at": datetime.now(THAI).isoformat()}
        return result
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"[:300]}


def refresh_set_web_now(*, now: datetime | None = None) -> dict[str, Any]:
    """SET web tail just before a Predict click; errors are returned, not raised."""
    try:
        from .local_data import local_storage
        settings = load_settings()
        result = refresh_set_web(local_storage(), settings["bar_symbols"], now or datetime.now(THAI))
        STATUS.setdefault("parts", {})["set_web_1m"] = {"status": "PASS", **result,
                                                        "refreshed_at": datetime.now(THAI).isoformat()}
        return result
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"[:300]}


def refresh_xd_ledger(now: datetime) -> dict[str, Any]:
    """Official XD list, once a day; after a failure wait before opening SET's pages again."""
    from ..market_data import set_xd_ledger

    last_failure = STATUS.get("xd_failed_at")
    if last_failure and now - datetime.fromisoformat(last_failure) < XD_RETRY:
        raise RuntimeError(f"SET rights page failed at {last_failure[11:16]}; retrying later")
    try:
        result = set_xd_ledger.refresh(now)
    except Exception:
        STATUS["xd_failed_at"] = now.isoformat()
        raise
    STATUS.pop("xd_failed_at", None)
    return result


def warm_mt5_cache(store) -> dict[str, Any]:
    """Build the on-disk Pi MT5 history cache once, so the first Predict click is fast."""
    if not hasattr(store, "_pi_mt5_cache"):
        return {"skipped": "storage_without_cache"}
    grouped = store._pi_mt5_cache()
    return {"series": len(grouped), "rows": sum(len(values) for _, values in grouped.values())}


def run_once(store=None, *, now: datetime | None = None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """One refresh; each part fails independently and the error is kept in STATUS."""
    if not _lock.acquire(blocking=False):
        return {**STATUS}
    try:
        settings = {**DEFAULTS, **(settings or load_settings())}
        if store is None:
            from .local_data import local_storage
            store = local_storage()
        today = (now or datetime.now(THAI)).astimezone(THAI).date()
        STATUS.update(state="RUNNING", started_at=datetime.now(THAI).isoformat(), parts={})
        last_external = STATUS.get("external_refreshed_at")
        refresh_overseas = external_due(now or datetime.now(THAI), settings)
        for name, job in (("bars_1m", lambda: refresh_bars(store, settings["bar_symbols"], today)),
                          ("settrade_1m", lambda: refresh_settrade(store, settings["bar_symbols"],
                                                                   now or datetime.now(THAI))),
                          ("set_web_1m", lambda: refresh_set_web(store, settings["bar_symbols"],
                                                                 now or datetime.now(THAI))),
                          ("yahoo_check", lambda: check_yahoo(store, settings["bar_symbols"],
                                                              now or datetime.now(THAI))),
                          ("external_daily", lambda: refresh_external(store, today, settings["external_lookback_days"])),
                          ("xd_ledger", lambda: refresh_xd_ledger(now or datetime.now(THAI))),
                          ("mt5_history_cache", lambda: warm_mt5_cache(store)),
                          ("prune_raw", lambda: {"removed": prune_raw(now or datetime.now(THAI),
                                                                      settings["raw_keep_days"])})):
            if name == "external_daily" and not refresh_overseas:
                # Each refresh appends a new revision, so fetch only when new values can exist.
                STATUS["parts"][name] = {"status": "PASS", "skipped": "refreshed_recently",
                                         "refreshed_at": last_external}
                continue
            try:
                STATUS["parts"][name] = {"status": "PASS", **job()}
                if name in ("external_daily", "bars_1m"):
                    STATUS["external_refreshed_at" if name == "external_daily" else "bars_refreshed_at"] = (
                        datetime.now(THAI).isoformat())
            except Exception as error:  # one provider failure must not stop the other
                STATUS["parts"][name] = {"status": "FAILED", "error": f"{type(error).__name__}: {error}"[:400],
                                         "trace": traceback.format_exc(limit=3)[-800:]}
        failed = any(part["status"] != "PASS" for part in STATUS["parts"].values())
        STATUS.update(state="PARTIAL" if failed else "PASS", finished_at=datetime.now(THAI).isoformat())
        _log_activity(STATUS["parts"])
        return {**STATUS}
    finally:
        _lock.release()


def _log_activity(parts: dict[str, Any]) -> None:
    """One line per background run for the dashboard's mini log."""
    from . import activity

    bars = parts.get("bars_1m", {})
    text = (f"Backfill: Yahoo +{bars.get('appended', 0)} bars" if bars.get("status") == "PASS"
            else "Backfill: Yahoo failed")
    set_web = parts.get("set_web_1m", {})
    if set_web.get("status") == "PASS" and not set_web.get("skipped"):
        text += f", SET web +{set_web.get('appended', 0)} bars"
    check = parts.get("yahoo_check", {})
    warned = bool(check.get("warnings"))
    if check.get("status") == "PASS" and not check.get("skipped"):
        text += f", Yahoo check vs SET: {check['ok']}/{check['symbols']} OK"
        if warned:
            text += " (" + "; ".join(f"{s} {', '.join(w)}" for s, w in check["warnings"].items()) + ")"
    if parts.get("external_daily", {}).get("status") == "PASS" and not parts["external_daily"].get("skipped"):
        text += ", overseas indices refreshed"
    failed = [name for name, part in parts.items() if part["status"] != "PASS"]
    if failed:
        text += f"; failed: {', '.join(failed)}"
    activity.log(text, "warn" if failed or warned else "info", source="backfill")


def start_background(settings: dict[str, Any] | None = None) -> threading.Thread:
    """Run now, then every interval, in a daemon thread that never blocks requests."""
    settings = settings or load_settings()
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            run_once(settings=settings)
            stop.wait(settings["interval_seconds"])

    thread = threading.Thread(target=loop, name="auto-backfill", daemon=True)
    thread.start()
    return thread


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one refresh and print its status")
    parser.parse_args(argv)
    result = run_once()
    result.pop("trace", None)
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0 if result.get("state") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
