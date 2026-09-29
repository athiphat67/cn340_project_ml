"""Fetch one day's Yahoo Finance 1m bars and write an auditable 12-slot replay ledger."""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.live_fetcher.prediction.prediction_adapter import release_for
from src.live_fetcher.manual.mt5_replay import _MODEL_PATHS, _artifact_hash
from src.live_fetcher.prediction.trading_calendar import load_calendar
from src.task1.target import close_tick_parity


SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
OUTPUT_SYMBOLS = ("ADVANC", "KBANK")
THAI = ZoneInfo("Asia/Bangkok")
MODEL_NAMES = {"task1": "Even/Odd classifier", "task2": "Up/Not Up classifier", "task3": "raw-close regression / B0 baseline"}
CUTOFFS = {
    ("task1", "intraday"): time(15, 45),
    ("task1", "next_day"): time(15, 45),
    ("task2", "intraday"): time(15, 50),
    ("task2", "next_day"): time(16, 0),
    ("task3", "intraday"): time(15, 59),
    ("task3", "next_day"): time(15, 59),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def missing_minutes(rows: list[dict[str, Any]], trading_date: date) -> list[str]:
    observed = {datetime.fromisoformat(row["timestamp"]) for row in rows}
    if not observed:
        return []
    last = max(observed)
    missing: list[str] = []
    for first, final in ((time(10), time(12, 29)), (time(14, 30), time(16, 29))):
        current = datetime.combine(trading_date, first, tzinfo=THAI)
        stop = min(datetime.combine(trading_date, final, tzinfo=THAI), last)
        while current <= stop:
            if current not in observed:
                missing.append(current.isoformat())
            current += timedelta(minutes=1)
    return missing


def normalize_history(symbol: str, history: pd.DataFrame, trading_date: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate Yahoo rows; retain real bars only and never synthesize missing minutes."""
    if history.empty:
        return [], {"error": "empty_response", "rows": 0, "missing_minutes": None}
    required = {"Open", "High", "Low", "Close", "Volume"}
    if not required.issubset(history.columns):
        return [], {"error": f"missing_columns:{','.join(sorted(required - set(history.columns)))}", "rows": 0}
    if not isinstance(history.index, pd.DatetimeIndex) or history.index.tz is None:
        return [], {"error": "Yahoo timestamp index missing timezone", "rows": 0}

    rows: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    invalid = 0
    empty = 0
    for stamp, values in history.iterrows():
        local = stamp.to_pydatetime().astimezone(THAI)
        if local.date() != trading_date:
            continue
        if local.second or local.microsecond:
            invalid += 1
            continue
        if local in seen:
            return [], {"error": f"duplicate timestamp:{local.isoformat()}", "rows": 0}
        seen.add(local)
        numbers = {key.lower(): float(values[key]) for key in required}
        ohlc = [numbers[key] for key in ("open", "high", "low", "close")]
        if all(math.isnan(value) for value in ohlc) and numbers["volume"] == 0:
            empty += 1
            continue
        if not all(math.isfinite(value) for value in numbers.values()):
            invalid += 1
            continue
        if numbers["volume"] < 0 or numbers["low"] > min(numbers["open"], numbers["close"]) or numbers["high"] < max(numbers["open"], numbers["close"]):
            invalid += 1
            continue
        clock = local.time().replace(tzinfo=None)
        if time(10) <= clock < time(12, 30):
            session = "morning"
        elif time(14, 30) <= clock < time(16, 30):
            session = "afternoon"
        else:
            continue
        rows.append({
            "symbol": symbol,
            "source_symbol": f"{symbol}.BK",
            "source": "yahoo_finance_via_yfinance",
            "timestamp": local.isoformat(),
            "bar_end": (local + timedelta(minutes=1)).isoformat(),
            "timestamp_role": "open",
            "timezone": "Asia/Bangkok",
            "trade_date": trading_date.isoformat(),
            "interval": "1m",
            "open": numbers["open"], "high": numbers["high"],
            "low": numbers["low"], "close": numbers["close"],
            "volume": numbers["volume"],
            "is_complete": True,
            "session": session,
        })
    rows.sort(key=lambda row: row["timestamp"])
    missing = missing_minutes(rows, trading_date)
    return rows, {
        "rows": len(rows), "empty_rows_excluded_unknown_cause": empty,
        "invalid_rows_excluded": invalid, "provider_rows": len(history),
        "first_bar_start": rows[0]["timestamp"] if rows else None,
        "last_bar_end": rows[-1]["bar_end"] if rows else None,
        "missing_m1_minutes_observed_grid_only_count": len(missing),
        "missing_m1_minutes_examples": missing[:20],
        "quality_note": "Yahoo-returned rows only; gaps are not filled; is_complete validates an individual returned bar, not session continuity",
    }


def build_ledger(
    trading_date: date,
    retrieved_at: datetime,
    rows_by_symbol: dict[str, list[dict[str, Any]]],
    hashes: dict[str, str],
    symbol_reports: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Write twelve explicit slots using contract-valid model or labeled recovery outputs."""
    records: list[dict[str, Any]] = []
    root = Path.cwd()
    symbol_reports = symbol_reports or {}
    try:
        target_trade_date = load_calendar().next_trading_day(trading_date).isoformat()
        calendar_error = None
    except Exception as error:
        target_trade_date, calendar_error = None, f"{type(error).__name__}: {error}"
    for task in ("task1", "task2", "task3"):
        for symbol in OUTPUT_SYMBOLS:
            for timing in ("intraday", "next_day"):
                release = release_for(task, timing)
                # The real Task 1 feature pipeline needs seven symbols. Today’s
                # target-compatible persistence/zero-change baselines only use
                # the output symbol, so their provenance must not imply otherwise.
                required_symbols = (symbol,)
                cutoff = datetime.combine(trading_date, CUTOFFS[(task, timing)], tzinfo=THAI)
                source_rows = {
                    item: [row for row in rows_by_symbol.get(item, [])
                           if datetime.fromisoformat(row["bar_end"]) <= cutoff]
                    for item in required_symbols
                }
                latest = [rows[-1]["bar_end"] if rows else None for rows in source_rows.values()]
                data_max = min(latest) if latest and all(latest) else None
                source_hashes = {f"{item}.BK": hashes[item] for item in required_symbols if item in hashes}
                snapshot = {item: source_rows[item] for item in required_symbols}
                input_hash = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest() if any(snapshot.values()) else None
                artifact_symbol = symbol if task == "task2" else "ADVANC"
                artifact_hash = _artifact_hash(_MODEL_PATHS[(task, timing)], root, artifact_symbol)
                status, prediction, reason = "BLOCKED", None, "no_contract_validated_inference_path_for_yfinance"
                prediction_label = None
                baseline_method = None
                prediction_source = None

                if task == "task1" and timing == "intraday":
                    reason = "task1_250_session_feature_and_official_close_history_unavailable"
                elif task == "task1" and timing == "next_day":
                    reason = "task1_preopen_v2_release_development_only"
                elif task == "task2" and timing == "intraday":
                    reason = "task2_intraday_release_requires_production_refit"
                elif task == "task2" and timing == "next_day":
                    reason = "task2_nextday_official_close_history_and_contract_matching_feature_builder_unavailable"
                elif task == "task3" and timing == "intraday":
                    reason = "task3_intraday_requires_20_prior_official_closes_and_validated_feature_snapshot"
                elif task == "task3" and timing == "next_day":
                    final_row = next((row for row in source_rows[symbol] if row["bar_end"] == cutoff.isoformat()), None)
                    if final_row is not None and target_trade_date is not None:
                        prediction = final_row["close"]
                        status = "BASELINE"
                        reason = f"B0_NO_CHANGE for {target_trade_date}: last eligible complete 1m close at 15:59; replay generated after cutoff"
                    elif target_trade_date is None:
                        reason = f"SET calendar unavailable: {calendar_error}"
                    else:
                        reason = "task3_B0_requires_complete_1m_bar_ending_exactly_15:59"

                # The user-approved one-day recovery policy emits a number only
                # where its method matches the actual task target semantics.
                eligible_rows = source_rows[symbol]
                last_row = eligible_rows[-1] if eligible_rows else None
                if task == "task1" and last_row is not None:
                    try:
                        prediction = close_tick_parity(last_row["close"], trade_date=trading_date)
                        prediction_label = "Even" if prediction == 0 else "Odd"
                        status = "BASELINE" if last_row["bar_end"] == cutoff.isoformat() else "FALLBACK"
                        baseline_method = "persistence_last_valid_price_then_official_set_tick_parity"
                        reason += "; temporary parity persistence from last valid Yahoo close, not official close"
                    except ValueError as error:
                        reason += f"; temporary parity baseline unavailable: {error}"
                elif task == "task2":
                    # Task 2 defines Up as target close > prior official close;
                    # a zero-change forecast is therefore the defined Not Up class.
                    prediction = 0
                    prediction_label = "Not Up (Down)"
                    status = "BASELINE"
                    baseline_method = "zero_change_forecast_vs_prior_close_maps_to_not_up"
                    reason += "; temporary zero-change class baseline (equality is Not Up)"
                elif task == "task3" and timing == "intraday" and last_row is not None:
                    prediction = float(last_row["close"])
                    status = "BASELINE" if last_row["bar_end"] == cutoff.isoformat() else "FALLBACK"
                    baseline_method = "persistence_last_valid_1m_close"
                    reason += "; temporary raw-close persistence, not model inference"
                elif task == "task3" and timing == "next_day" and prediction is not None:
                    # Preserve the existing B0 value when its exact 15:59 bar
                    # contract passed; only make its temporary provenance explicit.
                    baseline_method = "task3_released_B0_no_change_last_eligible_1m_close"
                    prediction_label = None
                    reason += "; existing B0 baseline retained; not model inference"

                if prediction is not None:
                    prediction_source = "temporary_recovery_baseline"

                quality_flags = []
                if data_max is None:
                    quality_flags.append("no_usable_bar_at_or_before_cutoff")
                elif datetime.fromisoformat(data_max) < cutoff:
                    quality_flags.append("latest_usable_bar_precedes_required_cutoff")
                    reason += "; required cutoff data not fully available"
                for item in required_symbols:
                    report = symbol_reports.get(item, {})
                    missing = missing_minutes(source_rows[item], trading_date)
                    if missing:
                        quality_flags.append(f"{item}:missing_m1_minutes_through_cutoff={len(missing)}")
                    if report.get("error"):
                        quality_flags.append(f"{item}:fetch_or_validation_error")
                records.append({
                    "trading_date": trading_date.isoformat(), "task": task, "symbol": symbol, "timing": timing,
                    "prediction": prediction, "prediction_label": prediction_label,
                    "status": status, "prediction_source": prediction_source,
                    "baseline_method": baseline_method,
                    "include_in_model_accuracy": False,
                    "model_name": "Task 3 next-day B0" if task == "task3" and timing == "next_day" else MODEL_NAMES[task],
                    "model_version": release.model_version, "model_release": release.release_ref,
                    "target_trade_date": target_trade_date if timing == "next_day" else trading_date.isoformat(),
                    "required_cutoff": cutoff.isoformat(), "data_max_timestamp": data_max,
                    "feature_cutoff": cutoff.isoformat(),
                    "data_max_timestamp_role": "bar_end", "prediction_generated_at": retrieved_at.astimezone(THAI).isoformat(),
                    "execution_mode": "replay", "input_source": "yfinance",
                    "input_provider": "Yahoo Finance via yfinance", "source_type": "delayed_intraday_replay",
                    "input_file_hash": input_hash, "input_snapshot_hash": input_hash,
                    "input_file_hashes": source_hashes,
                    "model_artifact_hash": artifact_hash, "feature_snapshot_hash": None,
                    "required_input_symbols": list(required_symbols),
                    "quality_flags": quality_flags,
                    "reason": reason,
                })
    if len(records) != 12:
        raise AssertionError(f"expected 12 prediction slots, got {len(records)}")
    return records


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trading-date", type=date.fromisoformat)
    parser.add_argument("--raw-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/predictions"))
    parser.add_argument("--reuse-raw", action="store_true", help="rebuild ledger from existing per-symbol Yahoo CSVs without a network request")
    args = parser.parse_args()
    retrieval_started_at = datetime.now(THAI)
    trading_date = args.trading_date or retrieval_started_at.date()
    raw_dir = args.raw_dir or Path("data/raw/yfinance") / trading_date.isoformat()
    raw_dir.mkdir(parents=True, exist_ok=True)
    yf = None
    if not args.reuse_raw:
        try:
            import yfinance as yf
        except ImportError:
            parser.error("install optional dependency: python3.11 -m pip install -r src/data_ingestion/requirements_yfinance_intraday.txt")
    prior_manifest_path = raw_dir / "manifest.json"
    prior_manifest = json.loads(prior_manifest_path.read_text(encoding="utf-8")) if args.reuse_raw and prior_manifest_path.is_file() else {}
    rows_by_symbol: dict[str, list[dict[str, Any]]] = {}
    file_hashes: dict[str, str] = {}
    reports: dict[str, dict[str, Any]] = {}
    for symbol in SYMBOLS:
        ticker = f"{symbol}.BK"
        try:
            raw_path = raw_dir / f"{symbol}.BK_1m.csv"
            if args.reuse_raw:
                if not raw_path.is_file():
                    raise FileNotFoundError(f"cached raw file missing: {raw_path}")
                history = pd.read_csv(raw_path, index_col="timestamp")
                history.index = pd.DatetimeIndex(pd.to_datetime(history.index, utc=True).tz_convert(THAI))
            else:
                history = yf.download(
                    ticker, start=trading_date.isoformat(),
                    end=(trading_date + timedelta(days=1)).isoformat(),
                    interval="1m", prepost=False, auto_adjust=False, actions=False,
                    repair=False, keepna=True, threads=False, progress=False, timeout=20,
                    multi_level_index=False,
                )
                history.to_csv(raw_path, index_label="timestamp")
            file_hashes[symbol] = sha256(raw_path)
            rows, report = normalize_history(symbol, history, trading_date)
            rows_by_symbol[symbol] = rows
            report.update({"ticker": ticker, "raw_file": str(raw_path), "sha256": file_hashes[symbol]})
            reports[symbol] = report
        except Exception as error:  # preserve per-symbol failures while still emitting all twelve slots
            rows_by_symbol[symbol] = []
            reports[symbol] = {"ticker": ticker, "error": f"{type(error).__name__}: {error}", "rows": 0}

    manifest = {
        "trading_date": trading_date.isoformat(),
        "retrieval_started_at": prior_manifest.get("retrieval_started_at", retrieval_started_at.isoformat()),
        "retrieved_at": prior_manifest.get("retrieved_at", datetime.now(THAI).isoformat()),
        "ledger_rebuilt_at": datetime.now(THAI).isoformat(),
        "source": "Yahoo Finance via yfinance",
        "library_version": prior_manifest.get("library_version", getattr(yf, "__version__", "from_cached_export")),
        "ticker_suffix": ".BK", "interval": "1m", "timezone": "Asia/Bangkok",
        "timestamp_role": "open", "adjusted_prices": False, "prepost": False,
        "note": "Yahoo SET data is delayed; unofficial endpoint, no completeness/SLA guarantee. Raw response exports are retained; no missing candles synthesized.",
        "symbols": reports,
    }
    _write_json(raw_dir / "manifest.json", manifest)
    generated_at = datetime.now(THAI)
    records = build_ledger(trading_date, generated_at, rows_by_symbol, file_hashes, reports)
    statuses: dict[str, int] = {}
    for record in records:
        statuses[record["status"]] = statuses.get(record["status"], 0) + 1
    output_dir = args.output_dir / trading_date.isoformat()
    _write_json(output_dir / "predictions.json", records)
    _write_json(output_dir / "manifest.json", {
        "run_id": "yfinance_one_shot_replay", "trading_date": trading_date.isoformat(),
        "prediction_generated_at": generated_at.isoformat(), "input_retrieval_started_at": retrieval_started_at.isoformat(), "execution_mode": "replay",
        "input_source": "yfinance_manual_one_shot", "expected_slots": 12,
        "status_counts": statuses, "input_manifest": str(raw_dir / "manifest.json"),
        "prediction_values_written": sum(record["prediction"] is not None for record in records),
        "input_retrieval_started_at": manifest["retrieval_started_at"],
        "predictions_written_to_supabase": False,
        "provider_warning": "Yahoo Finance SET quotes are delayed and this is not proof of on-time live forecasting.",
    })
    print(json.dumps({"raw_manifest": str(raw_dir / "manifest.json"),
                      "predictions": str(output_dir / "predictions.json"),
                      "slots": len(records), "status_counts": statuses,
                      "numeric_predictions": sum(record["prediction"] is not None for record in records)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
