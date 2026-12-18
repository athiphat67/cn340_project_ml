"""Predict from canonical current-day 1m bars and strictly previous-day history."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

from .predict import load_bundle, predict_features
from .snapshot import build_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--bars", required=True, help="Canonical 1m Parquet with trade_date")
    parser.add_argument("--history", required=True, help="Past cutoff_parity and official target by symbol/day")
    parser.add_argument("--daily-history", required=True, help="Completed daily raw closes")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD, after final training date")
    parser.add_argument("--output", required=True, help="New JSON prediction file")
    args = parser.parse_args()
    date = pd.Timestamp(args.date)
    bundle = load_bundle(args.bundle)
    if date <= pd.Timestamp(bundle["metadata"]["train_end"]):
        raise ValueError("Date must follow final training date")
    cutoff = date.tz_localize("Asia/Bangkok") + pd.Timedelta(hours=15, minutes=45)
    bars = ds.dataset(args.bars, format="parquet").to_table(
        filter=(ds.field("trade_date") == date) & (ds.field("bar_end") <= cutoff)).to_pandas()
    prior = ds.field("trade_date") < date
    history = ds.dataset(args.history, format="parquet").to_table(
        columns=["symbol", "trade_date", "cutoff_parity", "target"], filter=prior).to_pandas()
    daily = ds.dataset(args.daily_history, format="parquet").to_table(
        columns=["symbol", "trade_date", "close"], filter=prior).to_pandas()
    snapshot = build_snapshot(bars, history, daily, date)
    result = predict_features(bundle, snapshot.loc[snapshot.symbol.isin(bundle["models"])])
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
