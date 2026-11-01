"""Explicitly pinned provisional bundles and append-only pre-13:00 scores."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .audit import sha256
from .contract import ContractError
from .experiment import selection_probability


def predict_row(bundle: dict, row: pd.Series, created_at) -> dict:
    """Score supplied as-of features, without loading actual afternoon prices."""
    if bundle.get("status") != "PROVISIONAL_RESEARCH_ONLY" or bundle.get("actual_auction_open_verified") is not False:
        raise ContractError("Expected an explicitly provisional, pinned research bundle")
    created = pd.Timestamp(created_at)
    if created.tzinfo is None:
        raise ContractError("created_at must be timezone-aware")
    created = created.tz_convert(bundle["timezone"])
    deadline = pd.Timestamp(f"{created.date()} {bundle['prediction_deadline_exclusive']}", tz=bundle["timezone"])
    if created >= deadline:
        raise ContractError("Prediction must be completed strictly before 13:00")
    day = pd.Timestamp(row["trade_date"])
    if day.date() != created.date() or row["symbol"] != bundle["symbol"]:
        raise ContractError("Feature stock/date does not match this prediction")
    if pd.Timestamp(bundle["training_max_date"]).date() >= day.date():
        raise ContractError("Bundle already trained on this date or future dates")
    end = pd.Timestamp(row["feature_max_bar_end"])
    if end.tzinfo is None or pd.isna(end) or end > created:
        raise ContractError("Feature bar was not complete at prediction time")
    morning_end = pd.Timestamp(f"{created.date()} {bundle['morning_end']}", tz=bundle["timezone"])
    if end > morning_end or created < morning_end:
        raise ContractError("Use this full-morning model only after morning close and before 13:00")
    if end.tz_convert(bundle["timezone"]).date() != created.date():
        raise ContractError("Stale morning features")
    if row["morning_observed_bars"] < bundle["minimum_morning_bars"]:
        raise ContractError("Too few observed morning bars")
    history = pd.Timestamp(row["daily_history_date"])
    if pd.isna(history) or history.date() >= day.date():
        raise ContractError("Daily history must be strictly earlier than prediction day")
    columns = bundle["feature_columns"]
    values = pd.DataFrame([{c: row[c] for c in columns}])
    if not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ContractError("Incomplete prediction features")
    probability = float(selection_probability(bundle, values)[0])
    return {"trade_date": str(created.date()), "symbol": bundle["symbol"], "task": "task2_afternoon",
            "created_at": created.isoformat(), "probability_up": probability,
            "threshold": float(bundle["threshold"]), "prediction": "UP" if probability >= bundle["threshold"] else "Not Up",
            "status": "PROVISIONAL_RESEARCH_ONLY", "actual_auction_open_verified": False,
            "config_sha256": bundle["config_sha256"], "training_max_date": bundle["training_max_date"]}


def append_record(path: str | Path, record: dict) -> None:
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            existing = json.loads(line)
            if (existing["trade_date"], existing["symbol"]) == (record["trade_date"], record["symbol"]):
                raise ContractError("A prediction already exists for this stock/day; no overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def check_completion_time(record: dict, completed_at, deadline_clock: str, buffer_seconds: float) -> None:
    """A pre-deadline start does not authorize publication after the deadline."""
    completed = pd.Timestamp(completed_at)
    origin = pd.Timestamp(record["created_at"])
    if completed.tzinfo is None or origin.tzinfo is None or not np.isfinite(buffer_seconds) or buffer_seconds < 0:
        raise ContractError("Completion clock must be aware and buffer non-negative")
    completed = completed.tz_convert(origin.tz)
    if str(completed.date()) != record["trade_date"]:
        raise ContractError("Prediction completion crossed the prediction date")
    deadline = pd.Timestamp(f"{completed.date()} {deadline_clock}", tz=completed.tz)
    if completed + pd.Timedelta(seconds=buffer_seconds) >= deadline:
        raise ContractError("Inference completed too late to publish before the exclusive deadline")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="Explicit trusted local joblib path; never chooses newest mtime")
    parser.add_argument("--features", required=True, help="As-of feature Parquet supplied by the data pipeline")
    parser.add_argument("--output", required=True, help="Append-only JSONL")
    parser.add_argument("--publication-buffer-seconds", type=float, default=5.0)
    args = parser.parse_args()
    bundle = joblib.load(args.bundle)
    now = pd.Timestamp.now(tz=bundle["timezone"])
    needed = list(dict.fromkeys(["symbol", "trade_date", "feature_max_bar_end", "daily_history_date", "morning_observed_bars", *bundle["feature_columns"]]))
    rows = pd.read_parquet(args.features, columns=needed)
    rows = rows.loc[(rows.symbol == bundle["symbol"]) & (pd.to_datetime(rows.trade_date).dt.date == now.date())]
    if len(rows) != 1:
        raise ContractError("Expected one as-of feature row for this stock/today")
    result = predict_row(bundle, rows.iloc[0], now)
    result["bundle_sha256"] = sha256(Path(args.bundle))
    completed = pd.Timestamp.now(tz=bundle["timezone"])
    check_completion_time(result, completed, bundle["prediction_deadline_exclusive"], args.publication_buffer_seconds)
    result["feature_asof_checked_at"] = result["created_at"]
    result["created_at"] = completed.isoformat()
    append_record(args.output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
