"""Stable per-symbol inference API; no labels or experiment-result files needed."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from ..minute_research.data import sha256
from ..movement_target_v36.models import movement_to_final_odd_probability
from ..pooled_flip_v3.models import final_odd_probability
from ..soft_regime_v310.gate import apply_gate


def load_bundle(directory):
    """Load ONLY a trusted local joblib. Manifest checksum detects accidental changes."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    path = directory / "task1_bundle.joblib"
    if sha256(path) != manifest["bundle_sha256"]:
        raise ValueError("Model checksum mismatch")
    if manifest["sklearn"] != sklearn.__version__:
        raise ValueError("scikit-learn version differs; recreate the environment or refit")
    return joblib.load(path)


def component_probability(model, frame):
    """Pure inference, also used to replay historical folds during verification."""
    features = model["features"]
    if model["kind"] == "history":
        return final_odd_probability(model["model"], frame, features, model["target_type"])
    if model["kind"] != "soft_gate":
        raise ValueError("Unsupported model bundle")
    binary = final_odd_probability(model["binary"], frame, features, "flip")
    movement = movement_to_final_odd_probability(model["movement"], frame, features)
    state = np.column_stack([np.log1p(frame.variation_30.to_numpy(dtype=float)),
                             frame.coverage_30.to_numpy(dtype=float)])
    return apply_gate(model["gate"], state, binary, movement)[0]


def predict_features(bundle, frame):
    """Predict one or both stocks, with strict dates and cutoff availability checks.

    Extra columns (including labels in offline input) are never model inputs.
    Callers supplying prebuilt features remain responsible for their lineage.
    Use build_snapshot for canonical bars plus completed historical observations.
    """
    meta = bundle["metadata"]
    required = {"symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity"}
    if not required.issubset(frame.columns):
        raise ValueError(f"Missing input metadata: {sorted(required - set(frame.columns))}")
    frame = frame.copy()
    if frame.empty or frame.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Empty or duplicate prediction rows")
    if not set(frame.symbol).issubset(bundle["models"]):
        raise ValueError("Only ADVANC and KBANK are supported")
    dates = pd.to_datetime(frame.trade_date)
    if dates.dt.tz is not None or not dates.eq(dates.dt.normalize()).all():
        raise ValueError("trade_date must be timezone-naive midnight dates")
    if not (dates > pd.Timestamp(meta["train_end"])).all():
        raise ValueError("Prediction date must follow final training date; historical replay is not live inference")
    cutoff = pd.to_datetime(frame.cutoff)
    ends = pd.to_datetime(frame.max_used_end)
    if cutoff.dt.tz is None or ends.dt.tz is None:
        raise ValueError("Cutoff and max_used_end must be timezone-aware")
    cutoff = cutoff.dt.tz_convert(meta["timezone"])
    ends = ends.dt.tz_convert(meta["timezone"])
    expected = dates.dt.tz_localize(meta["timezone"]) + pd.Timedelta(meta["cutoff"] + ":00")
    if not cutoff.eq(expected).all() or not (ends <= cutoff).all():
        raise ValueError("Cutoff or future-feature violation")
    if not ends.dt.date.eq(dates.dt.date).all():
        raise ValueError("Missing current-day observation")
    if not frame.cutoff_parity.isin([0, 1]).all():
        raise ValueError("Invalid cutoff parity")
    rows = []
    for symbol, stock in frame.groupby("symbol", sort=True):
        model = bundle["models"][symbol]
        missing = set(model["features"]) - set(stock.columns)
        if missing:
            raise ValueError(f"Missing features for {symbol}: {sorted(missing)}")
        numeric = stock[model["features"]].to_numpy(dtype=float)
        if np.isinf(numeric).any():
            raise ValueError("Infinite feature values")
        probability = component_probability(model, stock)
        if not (np.isfinite(probability).all() and ((0 <= probability) & (probability <= 1)).all()):
            raise ValueError("Invalid output probability")
        for row, p in zip(stock.itertuples(), probability, strict=True):
            predicted = int(p >= meta["threshold"])
            rows.append({"task": "task1", "symbol": symbol,
                         "trade_date": str(pd.Timestamp(row.trade_date).date()),
                         "prediction_at": pd.Timestamp(row.cutoff).isoformat(),
                         "predicted_class": predicted, "predicted_label": "Odd" if predicted else "Even",
                         "probability_odd": float(p), "probability_even": float(1-p),
                         "model_version": meta["release_id"], "status": meta["status"]})
    return pd.DataFrame(rows).sort_values(["trade_date", "symbol"]).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--features", required=True, help="Label-free snapshot Parquet")
    parser.add_argument("--output", required=True, help="New JSON prediction file")
    args = parser.parse_args()
    result = predict_features(load_bundle(args.bundle), pd.read_parquet(args.features))
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
