#!/usr/bin/env python3
"""Run a clearly labelled, local event-time replay for the two Batch E weeks.

This tool never writes prediction attempts or outcomes to Supabase. Imported
historical bars and Yahoo rows have later receipt times; it therefore tests
feature/event-time behavior only and cannot prove historical live availability.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, time, timedelta
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import torch
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
THAI = ZoneInfo("Asia/Bangkok")
DATASET_ID = "f20ffe8c70788b5bb87c2f50e9c06b50958ff952e692ff13ddc0563e16dc65f2"
DEFAULT_BARS = ROOT / "data/processed/mt5_batch_e" / DATASET_ID / "bars.csv"
CNN_ROOT = ROOT / "src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src"
CNN_CANDIDATES = CNN_ROOT / "task2/session_cnn/live_candidates"
AFTERNOON_ROOT = ROOT / "src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40"
TASK3_ROOT = ROOT / "src/live_fetcher/model_bundles/batch_e/task3_v9"
CONTRACT = "cn340-two-round-v1"
EXTERNAL_NAMES = {"^GSPC": "spx", "THD": "thd", "THB=X": "thb", "^N225": "n225", "^HSI": "hsi"}


def _read_bars(path: Path) -> pd.DataFrame:
    rows = pd.read_csv(path)
    rows = rows.loc[(rows["interval"] == "1m") & ~rows["is_imputed"] & rows["is_complete"]].copy()
    rows["available_at"] = rows["bar_end"]
    for field in ("timestamp", "bar_end", "available_at"):
        rows[field] = pd.to_datetime(rows[field], utc=True).dt.tz_convert(THAI)
    values = rows[["open", "high", "low", "close"]].to_numpy(dtype="float64")
    if not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("MT5 input includes invalid OHLC")
    return rows


def _daily_rows(storage, start: date, end: date) -> list[dict]:
    rows: list[dict] = []
    for symbol in ("ADVANC", "KBANK"):
        cursor = start
        while cursor <= end:
            chunk_end = min(end, cursor + timedelta(days=30))
            rows.extend(storage.daily_market_rows(symbol, cursor.isoformat(), chunk_end.isoformat(), limit=31))
            cursor = chunk_end + timedelta(days=1)
    return rows


def _external_rows(storage, start: date, end: date) -> list[dict]:
    return storage.yahoo_external_daily_rows(
        ("^GSPC", "^IXIC", "^VIX", "THD", "THB=X", "^N225", "^HSI"),
        start.isoformat(), end.isoformat(),
    )


def _eventtime_markets(rows: list[dict]) -> dict[str, pd.DataFrame]:
    result = {}
    for ticker, name in (("^GSPC", "SP500"), ("^IXIC", "NASDAQCOM"), ("^VIX", "VIX")):
        selected = [row for row in rows if row["symbol"] == ticker]
        frame = pd.DataFrame(selected).rename(columns={"trade_date": "observed_date"})
        if frame.empty:
            raise ValueError(f"external daily history missing: {ticker}")
        frame["observed_date"] = pd.to_datetime(frame["observed_date"])
        close_time = "16:15" if ticker == "^VIX" else "16:00"
        # This is an event-time proxy used solely for retrospective diagnostics.
        frame["available_at"] = (
            pd.to_datetime(frame["observed_date"].dt.strftime("%Y-%m-%d") + " " + close_time)
            .dt.tz_localize("America/New_York").dt.tz_convert(THAI) + pd.Timedelta(minutes=60)
        )
        result[name] = frame
    return result


def _write_task3_inputs(directory: Path, bars: pd.DataFrame, daily: list[dict], external: list[dict]) -> None:
    official = pd.DataFrame(daily)
    if official.empty:
        raise ValueError("SET daily history is empty")
    official = official.rename(columns={"trade_date": "trade_date"})
    official[["symbol", "trade_date", "open", "high", "low", "close", "volume"]].to_csv(
        directory / "daily.csv", index=False
    )

    m1 = bars.copy()
    m1["timestamp"] = m1["timestamp"].map(lambda x: x.isoformat())
    m1["bar_end"] = m1["bar_end"].map(lambda x: x.isoformat())
    # The v9 handoff accepts bars labelled by end time and does not use volume
    # for inference, but retains the source volume column for feature parity.
    m1["session"] = np.where(m1["bar_end"].str[11:16] <= "12:30", "morning", "afternoon")
    m1.loc[m1["bar_end"].str[11:16].between("12:31", "14:00"), "session"] = "intermission"
    m1.loc[m1["bar_end"].str[11:16] > "16:30", "session"] = "closing_label"
    m1[["symbol", "bar_end", "open", "high", "low", "close", "volume", "session"]].to_csv(
        directory / "bars_1m.csv", index=False
    )

    yahoo_rows = []
    for row in external:
        name = EXTERNAL_NAMES.get(row["symbol"])
        if name:
            yahoo_rows.append({"name": name, "date": row["trade_date"], "open": row["open"], "close": row["close"]})
    pd.DataFrame(yahoo_rows, columns=("name", "date", "open", "close")).to_csv(directory / "yahoo.csv", index=False)
    # No valid 16:15/16:45 bar pair is present in this export. An empty table
    # deliberately forces the handoff's documented ATC fallback where valid.
    pd.DataFrame(columns=("trade_date", "fut_1645", "fut_1655")).to_csv(directory / "futures.csv", index=False)
    # The replay range has no verified new XD events after the latest SET-listed
    # ADVANC/KBANK dates. A separate event ledger is still supplied for model
    # reproducibility; no future/past announcement is synthesized.
    xd = [
        {"symbol": "ADVANC", "xd_date": "2026-02-27", "dividend_thb": 27.41, "announce_datetime": "2026-02-03T19:09:00+07:00"},
        {"symbol": "ADVANC", "xd_date": "2026-08-19", "dividend_thb": 8.69, "announce_datetime": "2026-08-06T12:57:00+07:00"},
        {"symbol": "KBANK", "xd_date": "2026-04-21", "dividend_thb": 12.00, "announce_datetime": "2026-02-26T17:20:00+07:00"},
        {"symbol": "KBANK", "xd_date": "2026-09-09", "dividend_thb": 2.00, "announce_datetime": "2026-08-27T12:55:00+07:00"},
    ]
    pd.DataFrame(xd, columns=("symbol", "xd_date", "dividend_thb", "announce_datetime")).to_csv(
        directory / "xd.csv", index=False
    )


def _calendar_days(daily: list[dict], start: date, end: date) -> list[str]:
    return sorted({row["trade_date"] for row in daily if start.isoformat() <= row["trade_date"] <= end.isoformat()})


def _first_open(bars: pd.DataFrame, symbol: str, day: str, *, start: time, end: time) -> float | None:
    local = bars.loc[bars["symbol"].eq(symbol) & bars["timestamp"].dt.strftime("%Y-%m-%d").eq(day)].copy()
    clock = local["timestamp"].dt.time
    local = local.loc[clock.ge(start) & clock.lt(end)].sort_values("timestamp")
    return float(local.iloc[0]["open"]) if not local.empty else None


def _at_close(bars: pd.DataFrame, symbol: str, day: str, start: time) -> float | None:
    local = bars.loc[bars["symbol"].eq(symbol) & bars["timestamp"].dt.strftime("%Y-%m-%d").eq(day)
                     & bars["timestamp"].dt.time.eq(start)]
    return float(local.iloc[0]["close"]) if len(local) == 1 else None


def _official_close(daily: list[dict], symbol: str, day: str) -> float | None:
    matched = [row for row in daily if row["symbol"] == symbol and row["trade_date"] == day]
    return float(matched[0]["close"]) if len(matched) == 1 else None


def _load_task3_runtime():
    """Load v9 under isolated names; peer packages both use a top-level `predict` module."""
    cached = getattr(_load_task3_runtime, "modules", None)
    if cached:
        return cached
    sys.path.insert(0, str(TASK3_ROOT))
    feature_spec = importlib.util.spec_from_file_location("cn340_task3_v9_features", TASK3_ROOT / "v9_features.py")
    feature_module = importlib.util.module_from_spec(feature_spec)
    sys.modules[feature_spec.name] = feature_module
    feature_spec.loader.exec_module(feature_module)
    prediction_spec = importlib.util.spec_from_file_location("cn340_task3_v9_predict", TASK3_ROOT / "predict.py")
    prediction_module = importlib.util.module_from_spec(prediction_spec)
    sys.modules[prediction_spec.name] = prediction_module
    prediction_spec.loader.exec_module(prediction_module)
    old_predict = sys.modules.get("predict")
    old_features = sys.modules.get("v9_features")
    sys.modules["predict"] = prediction_module
    sys.modules["v9_features"] = feature_module
    try:
        live_spec = importlib.util.spec_from_file_location("cn340_task3_v9_live", TASK3_ROOT / "live.py")
        live_module = importlib.util.module_from_spec(live_spec)
        sys.modules[live_spec.name] = live_module
        live_spec.loader.exec_module(live_module)
    finally:
        if old_predict is None:
            sys.modules.pop("predict", None)
        else:
            sys.modules["predict"] = old_predict
        if old_features is None:
            sys.modules.pop("v9_features", None)
        else:
            sys.modules["v9_features"] = old_features
    result = (live_module, prediction_module, feature_module)
    _load_task3_runtime.modules = result
    return result


def _task3_predict(symbol: str, round_name: str, day: str, cached_inputs: dict) -> dict:
    live_v9, predict_v9, feature_module, source_days, raw = cached_inputs[symbol]
    target_day = date.fromisoformat(day)
    cutoff_time = time(9, 20) if round_name == "morning" else time(12, 30)
    cutoff = pd.Timestamp(datetime.combine(target_day, cutoff_time), tz=feature_module.BKK)
    days = [value for value in source_days if value < target_day] + [target_day]
    morning, afternoon = feature_module.build(feature_module.truncate(raw, cutoff), days)
    row = (morning if round_name == "morning" else afternoon).loc[target_day]
    used = {column for key, model in predict_v9.models().items()
            if key.startswith(round_name + "/") for column in model["cols"]}
    definitions = feature_module.MORNING if round_name == "morning" else feature_module.AFTERNOON
    features = {column: (None if pd.isna(row[column]) else float(row[column]))
                for column in definitions if column in used}
    anchors = ({"C_prev": row["C_prev"], "D": row["D"]}
               if round_name == "morning" else {"P": row["P"]})
    anchors = {key: (None if pd.isna(value) else float(value)) for key, value in anchors.items()}
    if any(value is None for value in anchors.values()):
        raise ValueError("target anchor unavailable")
    request = {"round": round_name, "symbol": symbol, "date": day, **anchors, "features": features}
    return predict_v9.predict(request)


def _metrics(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        if row.get("prediction") is not None and row.get("actual") is not None:
            groups[(row["task"], row["round"], row["symbol"])].append(row)
    result = []
    for (task, round_name, symbol), samples in sorted(groups.items()):
        if task == "task2":
            actual = np.asarray([r["actual"] for r in samples], dtype=object)
            predicted = np.asarray([r["prediction"] for r in samples], dtype=object)
            labels = ("Not Up", "Up")
            matrix = [[int(np.sum((actual == a) & (predicted == p))) for p in labels] for a in labels]
            tp, fp, fn = matrix[1][1], matrix[0][1], matrix[1][0]
            result.append({"task": task, "round": round_name, "symbol": symbol, "n": len(samples),
                "accuracy": float(np.mean(actual == predicted)),
                "f1_up": (2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else None,
                "confusion_matrix": {"labels": list(labels), "rows_are": "actual", "columns_are": "predicted", "values": matrix},
                "population": "retrospective_event_time_diagnostic"})
        else:
            actual = np.asarray([float(r["actual"]) for r in samples])
            predicted = np.asarray([float(r["prediction"]) for r in samples])
            error = predicted - actual
            result.append({"task": task, "round": round_name, "symbol": symbol, "n": len(samples),
                "mae": float(np.mean(np.abs(error))), "rmse": float(np.sqrt(np.mean(error ** 2))),
                "mape": float(np.mean(np.abs(error / actual)) * 100),
                "model_used": samples[0].get("model_used"),
                "fallback": any(sample.get("fallback") for sample in samples),
                "population": "retrospective_event_time_diagnostic"})
    return result


def run_replay(*, bars_path: Path, start: date, end: date, storage) -> dict:
    bars = _read_bars(bars_path)
    # Fetch the minimum history from SET daily for v9's daily references and the
    # full replay interval. Yahoo rows are event-time inputs, not historical
    # receipt-time evidence.
    input_start = start - timedelta(days=100)
    daily = _daily_rows(storage, input_start, end)
    external = _external_rows(storage, input_start, end)
    days = _calendar_days(daily, start, end)
    if not days:
        raise ValueError("No SET daily rows in requested replay interval")
    markets = _eventtime_markets(external)
    bar_sha = hashlib.sha256(bars_path.read_bytes()).hexdigest()
    results = []
    with TemporaryDirectory(prefix="cn340-batch-e-replay-") as temp:
        input_dir = Path(temp)
        _write_task3_inputs(input_dir, bars, daily, external)

        # Task 2 Morning uses only completed, non-imputed M1 data; cutoff is
        # adapted to the shared 09:20 boundary. The upstream frozen code gives
        # identical Oct 26 scores at 09:20 and 09:59, verified separately.
        sys.path.insert(0, str(CNN_ROOT))
        from task2.session_cnn.predict_live import CANDIDATES, load_manifest, predict as cnn_predict
        for day in days:
            for symbol in ("ADVANC", "KBANK"):
                manifest = load_manifest(symbol, root=CNN_CANDIDATES)
                manifest["label_and_execution_sessions"]["morning"]["cutoff"] = "09:20"
                try:
                    output = cnn_predict(bars.loc[bars["symbol"].eq(symbol)], pd.Series(_calendar_days(daily, input_start, end)),
                        manifest, date=day, session="morning", as_of=f"{day}T09:22:00+07:00",
                        device=torch.device("cpu"), root=CNN_CANDIDATES)
                    prediction = output.get("decision") if output.get("status") == "forecast" else None
                    actual_close = _at_close(bars, symbol, day, time(12, 29))
                    # The released CNN was trained against the 10:00 opening
                    # bar. Its central-contract opening reference is retained
                    # separately; both references should now be the trained
                    # and approved 10:00 opening bar.
                    opening_1000 = _first_open(bars, symbol, day, start=time(10, 0), end=time(10, 1))
                    actual = ("Up" if actual_close > opening_1000 else "Not Up") if actual_close is not None and opening_1000 else None
                    central_open = _first_open(bars, symbol, day, start=time(10, 0), end=time(10, 1))
                    central_label = ("Up" if actual_close > central_open else "Not Up") if actual_close is not None and central_open else None
                    row = {"task":"task2","round":"morning","symbol":symbol,"trade_date":day,
                        "release_id":"task2-signed-stft-shadow-v1","status":output.get("status"),"prediction":prediction,
                        "probability_up":output.get("score_up"),"actual":actual,"central_contract_actual":central_label,
                        "target_compatible":actual == central_label if actual is not None and central_label is not None else False,
                        "reason":output.get("reason"),"cutoff":"09:20 Asia/Bangkok"}
                except Exception as error:
                    row = {"task":"task2","round":"morning","symbol":symbol,"trade_date":day,
                           "status":"BLOCKED","prediction":None,"actual":None,"reason":type(error).__name__}
                results.append(row)

        # Model package inference is called directly, never through the LIVE
        # ledger. All source availability is labelled as event-time-only.
        sys.path.insert(0, str(AFTERNOON_ROOT))
        import predict as afternoon_predict
        task3_live, task3_predict, task3_features = _load_task3_runtime()
        task3_inputs = {}
        for model_symbol in ("ADVANC", "KBANK"):
            model_raw, model_days = task3_live.raw_for(input_dir, model_symbol)
            task3_inputs[model_symbol] = (task3_live, task3_predict, task3_features, model_days, model_raw)

        for day in days:
            for symbol in ("ADVANC", "KBANK"):
                try:
                    output = afternoon_predict.predict(symbol, bars, markets, day,
                        f"{day}T12:30:00+07:00", pd.Series(_calendar_days(daily, input_start, end)), package=AFTERNOON_ROOT)
                    prediction = output.get("prediction") if output.get("status") == "forecast" else None
                    close = _official_close(daily, symbol, day)
                    opening = _first_open(bars, symbol, day, start=time(13,55), end=time(16,30))
                    actual = ("Up" if close > opening else "Not Up") if close is not None and opening is not None else None
                    results.append({"task":"task2","round":"afternoon","symbol":symbol,"trade_date":day,
                        "release_id":afternoon_predict.load_model(symbol, AFTERNOON_ROOT)["candidate"],
                        "status":output.get("status"),"prediction":("Up" if prediction == "Up" else "Not Up") if prediction else None,
                        "probability_up":output.get("score_up"),"actual":actual,"reason":output.get("reason"),
                        "cutoff":"12:30 Asia/Bangkok","source_parity":"UNVERIFIED: Yahoo versus trained FRED/Cboe"})
                except Exception as error:
                    results.append({"task":"task2","round":"afternoon","symbol":symbol,"trade_date":day,
                    "status":"BLOCKED","prediction":None,"actual":None,
                    "reason":f"{type(error).__name__}: {str(error)[:180]}"})

            for symbol in ("ADVANC", "KBANK"):
                for round_name in ("morning", "afternoon"):
                    try:
                        output = _task3_predict(symbol, round_name, day, task3_inputs)
                        actual = _at_close(bars, symbol, day, time(12, 29)) if round_name == "morning" else _official_close(daily, symbol, day)
                        results.append({"task":"task3","round":round_name,"symbol":symbol,"trade_date":day,
                            "release_id":"task3-v9","status":"PREDICTED","prediction":output["prediction"],
                            "actual":actual,"model_used":output["model"],"fallback":output["model"] != ("huber" if round_name == "morning" else "hgb"),
                            "reason":output.get("missing_for_primary"),"cutoff":"09:20" if round_name == "morning" else "12:30"})
                    except Exception as error:
                        results.append({"task":"task3","round":round_name,"symbol":symbol,"trade_date":day,
                            "status":"BLOCKED","prediction":None,"actual":None,
                            "reason":f"{type(error).__name__}: {str(error)[:180]}"})

    prediction_rows = [row for row in results if row.get("prediction") is not None]
    return {
        "status":"complete_with_gates","contract_version":CONTRACT,"execution_mode":"REPLAY_EVENT_TIME_ONLY",
        "availability_claim":"none; downloaded/imported values are filtered by event time only",
        "window":{"start":days[0],"end":days[-1],"trading_dates":days,"date_count":len(days)},
        "source_evidence":{"mt5_dataset_id":DATASET_ID,"mt5_bars_sha256":bar_sha,
            "yahoo_received_later":True,"set_daily_source":"set_web_daily",
            "target2_external_source_parity":"UNVERIFIED: Yahoo versus FRED/Cboe",
            "s50f27_used":False,"xd_source":"SET filings listed by symbol; no replay-date XD events"},
        "slot_counts":{"expected":len(days)*8,"predicted":len(prediction_rows),
            "blocked":sum(r.get("status")=="BLOCKED" for r in results),
            "target2_morning_contract_mismatch":sum(r.get("target_compatible") is False for r in results if r["task"]=="task2" and r["round"]=="morning")},
        "metrics":_metrics(results),"slots":results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026,10,26))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026,11,6))
    parser.add_argument("--bars", type=Path, default=DEFAULT_BARS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.start > args.end or (args.end - args.start).days > 31:
        parser.error("replay interval must be ordered and at most 32 calendar days")
    load_dotenv(ROOT / ".env")
    from src.live_fetcher.market_data.supabase_storage import SupabaseStorage

    storage = SupabaseStorage(os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""))
    report = run_replay(bars_path=args.bars, start=args.start, end=args.end, storage=storage)
    destination = args.output
    if destination is None:
        destination = ROOT / "outputs/batch_e/replays" / f"{datetime.now(THAI):%Y%m%dT%H%M%S%z}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        parser.error("output already exists; choose a new path to preserve replay evidence")
    destination.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status":report["status"],"output":str(destination),"slots":report["slot_counts"],
                      "metric_groups":len(report["metrics"])}, sort_keys=True))


if __name__ == "__main__":
    main()
