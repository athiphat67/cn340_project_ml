"""Fit separate pre-open models using prior-session features and next-session labels."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import joblib
import sklearn
from sklearn.metrics import accuracy_score, balanced_accuracy_score
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..pooled_flip_v3.models import final_odd_probability, fit
from .data import FEATURES, PRIMARY_SYMBOLS, make_next_session_rows, read_frozen_inputs


def train(features_path: str | Path, daily_path: str | Path, output: str | Path) -> dict:
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Choose a new output directory; refusing to overwrite {output}")
    features, daily, selection, config = read_frozen_inputs(features_path, daily_path)
    rows = make_next_session_rows(
        features,
        daily,
        sealed_start=config["sealed_start"],
        feature_cutoff=config["feature_cutoff"],
        timezone=config["timezone"],
    )
    models, fits, validation = {}, {}, {}
    specs = config["models"]
    with threadpool_limits(limits=1):
        for symbol in PRIMARY_SYMBOLS:
            training = rows.loc[rows.symbol == symbol].sort_values("target_date").copy()
            if training.next_flip_target.nunique() != 2:
                raise ValueError(f"Both next-session flip classes are required for {symbol}")
            unique_dates = training.target_date.drop_duplicates().sort_values()
            validation_count = max(1, int(len(unique_dates) * config["validation_fraction"]))
            validation_dates = set(unique_dates.iloc[-validation_count:])
            fit_rows = training.loc[~training.target_date.isin(validation_dates)].copy()
            valid_rows = training.loc[training.target_date.isin(validation_dates)].copy()
            if fit_rows.next_flip_target.nunique() != 2 or valid_rows.empty:
                raise ValueError(f"Insufficient chronological Development rows for {symbol}")
            check_model, converged = fit(
                specs[symbol], config["seed"], fit_rows, FEATURES, "next_flip_target"
            )
            if not converged:
                raise ValueError(f"Validation fit did not converge for {symbol}")
            validation_probability = final_odd_probability(
                check_model, valid_rows, FEATURES, "flip"
            )
            validation_prediction = (validation_probability >= 0.5).astype(int)
            baseline_prediction = valid_rows.previous_target.to_numpy(dtype=int)
            validation[symbol] = {
                "period_start": str(valid_rows.target_date.min().date()),
                "period_end": str(valid_rows.target_date.max().date()),
                "rows": len(valid_rows),
                "model_accuracy": float(accuracy_score(valid_rows.next_target, validation_prediction)),
                "model_balanced_accuracy": float(balanced_accuracy_score(valid_rows.next_target, validation_prediction)),
                "previous_close_persistence_accuracy": float(accuracy_score(valid_rows.next_target, baseline_prediction)),
                "previous_close_persistence_balanced_accuracy": float(balanced_accuracy_score(valid_rows.next_target, baseline_prediction)),
                "selection_used_validation": False,
            }
            model, converged = fit(specs[symbol], config["seed"], training, FEATURES, "next_flip_target")
            if not converged:
                raise ValueError(f"Model fit did not converge for {symbol}")
            models[symbol] = {"model": model, "features": FEATURES, "target_type": "next_flip"}
            fits[symbol] = {
                "estimator": specs[symbol],
                "rows": len(training),
                "target_start": str(training.target_date.min().date()),
                "target_end": str(training.target_date.max().date()),
                "latest_feature_date": str(training.feature_date.max().date()),
                "positive_next_flip_rows": int(training.next_flip_target.sum()),
            }

    metadata = {
        "release_id": config["release_id"],
        "status": config["status"],
        "prediction_contract": "Use the latest completed feature snapshot before target-day market open",
        "feature_cutoff": config["feature_cutoff"],
        "timezone": config["timezone"],
        "threshold": config["threshold"],
        "seed": config["seed"],
        "train_end": str(rows.target_date.max().date()),
        "sealed_start": config["sealed_start"],
        "python": platform.python_version(),
        "sklearn": sklearn.__version__,
        "features_sha256": sha256(Path(features_path)),
        "daily_sha256": sha256(Path(daily_path)),
        "selection_sha256": sha256(Path(__file__).resolve().parents[1] / "submission" / "selection.json"),
        "fits": fits,
        "chronological_development_validation": validation,
        "validation_protocol": f"Last {config['validation_fraction']:.0%} of target dates per symbol; no model selection",
        "metric_scope": "Chronological Development diagnostic only; validation was not used to select the fixed model",
    }
    output.mkdir(parents=True, exist_ok=False)
    bundle_path = output / "task1_preopen_bundle.joblib"
    joblib.dump({"metadata": metadata, "models": models}, bundle_path, compress=3)
    metadata["bundle_sha256"] = sha256(bundle_path)
    write_json(output / "manifest.json", metadata)
    write_json(output / "feature_schema.json", {
        "features": FEATURES,
        "class_mapping": {"0": "Even", "1": "Odd"},
        "prediction_date_is_after_feature_date": True,
        "required_input_metadata": ["symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity"],
    })
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", default="data/processed/task1-pooled-flip-v3/features.parquet")
    parser.add_argument("--daily", default="data/processed/task1-pooled-flip-v3/daily_reference.parquet")
    parser.add_argument("--output", default="result/task1/task1-preopen-v1")
    args = parser.parse_args()
    metadata = train(args.features, args.daily, args.output)
    print(json.dumps({"output": str(args.output), "train_end": metadata["train_end"], "fits": metadata["fits"]}, indent=2))


if __name__ == "__main__":
    main()
