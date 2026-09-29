"""Pre-open inference API for the next session's Even/Odd close parity."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from ..minute_research.data import sha256
from ..pooled_flip_v3.features import SYMBOLS
from ..pooled_flip_v3.models import final_odd_probability


def load_bundle(directory: str | Path) -> dict:
    """Load a checksum-verified local bundle created by this package."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    bundle_path = directory / "task1_preopen_bundle.joblib"
    if sha256(bundle_path) != manifest["bundle_sha256"]:
        raise ValueError("Model checksum mismatch")
    if manifest["sklearn"] != sklearn.__version__:
        raise ValueError("scikit-learn version differs; install the training constraints or refit")
    return joblib.load(bundle_path)


def _validate_snapshot(
    snapshot: pd.DataFrame, target_date, *, feature_cutoff: str = "15:45", timezone: str = "Asia/Bangkok"
) -> tuple[pd.DataFrame, pd.Timestamp]:
    required = {"symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity"}
    if not required.issubset(snapshot.columns):
        raise ValueError(f"Missing snapshot metadata: {sorted(required - set(snapshot.columns))}")
    if snapshot.empty or snapshot.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Snapshot must contain one non-empty row per symbol")
    snapshot = snapshot.copy()
    dates = pd.to_datetime(snapshot.trade_date)
    if dates.dt.tz is not None or not dates.eq(dates.dt.normalize()).all() or dates.nunique() != 1:
        raise ValueError("Snapshot must describe one timezone-naive completed session")
    feature_date = dates.iloc[0]
    target = pd.Timestamp(target_date)
    if target.tzinfo is not None or target != target.normalize():
        raise ValueError("target_date must be a timezone-naive calendar date")
    if feature_date >= target:
        raise ValueError("Pre-open prediction requires a feature date strictly before target_date")
    if set(snapshot.symbol) != set(SYMBOLS):
        raise ValueError(f"Snapshot must cover exactly the seven configured symbols: {SYMBOLS}")
    cutoff = pd.to_datetime(snapshot.cutoff)
    ends = pd.to_datetime(snapshot.max_used_end)
    if cutoff.dt.tz is None or ends.dt.tz is None:
        raise ValueError("Snapshot cutoff timestamps must include a timezone")
    cutoff = cutoff.dt.tz_convert(timezone)
    ends = ends.dt.tz_convert(timezone)
    expected = feature_date.tz_localize(timezone) + pd.Timedelta(f"{feature_cutoff}:00")
    if not cutoff.eq(expected).all() or (ends > cutoff).any():
        raise ValueError("Snapshot contains data after its 15:45 feature cutoff")
    if not snapshot.cutoff_parity.isin([0, 1]).all():
        raise ValueError("Invalid cutoff parity")
    return snapshot, feature_date


def predict_preopen(bundle: dict, snapshot: pd.DataFrame, target_date) -> pd.DataFrame:
    """Predict close parity for target_date from the immediately prior completed snapshot.

    The caller must supply the latest completed session before target_date. The
    function verifies strict chronology and cutoff metadata but cannot establish
    whether the supplied snapshot is the latest exchange session without a calendar.
    """
    meta = bundle["metadata"]
    snapshot, feature_date = _validate_snapshot(
        snapshot,
        target_date,
        feature_cutoff=meta["feature_cutoff"],
        timezone=meta["timezone"],
    )
    target = pd.Timestamp(target_date)
    if target <= pd.Timestamp(meta["train_end"]):
        raise ValueError("target_date must follow the final training target date")
    records = []
    for symbol in sorted(bundle["models"]):
        stock = snapshot.loc[snapshot.symbol == symbol]
        model_info = bundle["models"][symbol]
        missing = set(model_info["features"]) - set(stock.columns)
        if missing:
            raise ValueError(f"Missing model features for {symbol}: {sorted(missing)}")
        numeric = stock[model_info["features"]].to_numpy(dtype=float)
        if np.isinf(numeric).any():
            raise ValueError(f"Infinite input feature value for {symbol}")
        probability = final_odd_probability(
            model_info["model"], stock, model_info["features"], "flip"
        )
        if len(probability) != 1 or not np.isfinite(probability).all() or not (0 <= probability[0] <= 1):
            raise ValueError(f"Invalid model probability for {symbol}")
        p_odd = float(probability[0])
        predicted = int(p_odd >= float(meta["threshold"]))
        records.append({
            "task": "task1",
            "symbol": symbol,
            "trade_date": target.date().isoformat(),
            "prediction_deadline": f"before_market_open:{target.date().isoformat()}",
            "input_feature_date": feature_date.date().isoformat(),
            "input_cutoff": pd.Timestamp(stock.cutoff.iloc[0]).isoformat(),
            "predicted_class": predicted,
            "predicted_label": "Odd" if predicted else "Even",
            "probability_odd": p_odd,
            "probability_even": 1.0 - p_odd,
            "model_version": meta["release_id"],
            "status": meta["status"],
        })
    return pd.DataFrame(records).sort_values(["trade_date", "symbol"]).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="Directory produced by preopen_v1.train")
    parser.add_argument("--snapshot", required=True, help="Previous completed-session feature snapshot Parquet")
    parser.add_argument("--date", required=True, help="Target session YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="New JSON output path; existing files are preserved")
    args = parser.parse_args()
    result = predict_preopen(load_bundle(args.bundle), pd.read_parquet(args.snapshot), args.date)
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
