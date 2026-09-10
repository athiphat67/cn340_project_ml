"""Run the M1 reference baseline on the frozen target, population and folds.

Phase 1 measures correctness, not accuracy: it proves the simplest end-to-end
pipeline produces a complete, reproducible, leak-free set of predictions that
Phase 2 challengers can be compared against. It scores only the three baselines;
the Ridge and ExtraTrees anchors belong to the Phase 0 target screen.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time as clock
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .dataquality import code_digests, load_frozen_context
from .evaluation import regression_metrics
from .features import FEATURE_NAMES
from .models import (
    OrdinaryLeastSquares,
    inverse_target,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)


BASELINES = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


def _fit_predict(
    target_name: str,
    train: pd.DataFrame,
    valid: pd.DataFrame,
) -> tuple[dict[str, np.ndarray], dict[str, dict[str, float]]]:
    """Return price predictions per baseline plus wall-clock fit and predict seconds."""
    cutoff_train = train["cutoff_price"].to_numpy(dtype=np.float64)
    cutoff_valid = valid["cutoff_price"].to_numpy(dtype=np.float64)
    y_train = transform_target(
        target_name, train["official_close"].to_numpy(dtype=np.float64), cutoff_train
    )
    predictions: dict[str, np.ndarray] = {}
    timing: dict[str, dict[str, float]] = {}

    start = clock.perf_counter()
    predictions["B0_NO_CHANGE"] = no_change_prediction(cutoff_valid)
    timing["B0_NO_CHANGE"] = {"fit_seconds": 0.0, "predict_seconds": clock.perf_counter() - start}

    start = clock.perf_counter()
    predictions["B1_TRAIN_MEAN"] = predict_training_mean(
        target_name, y_train, cutoff_prices=cutoff_valid
    )
    timing["B1_TRAIN_MEAN"] = {"fit_seconds": 0.0, "predict_seconds": clock.perf_counter() - start}

    x_train = train[FEATURE_NAMES].to_numpy(dtype=np.float64)
    x_valid = valid[FEATURE_NAMES].to_numpy(dtype=np.float64)
    start = clock.perf_counter()
    estimator = OrdinaryLeastSquares().fit(x_train, y_train)
    fitted = clock.perf_counter()
    predictions["B2_OLS_F0"] = inverse_target(
        target_name, estimator.predict(x_valid), cutoff_valid
    )
    timing["B2_OLS_F0"] = {
        "fit_seconds": fitted - start,
        "predict_seconds": clock.perf_counter() - fitted,
    }
    return predictions, timing


def run_phase1(config_path: Path, *, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Run output already exists: {output_dir}")
    context = load_frozen_context(config_path)
    config = context.config

    target_manifest_path = Path(config["target"]["manifest_path"])
    target_manifest = json.loads(target_manifest_path.read_text(encoding="utf-8"))
    if target_manifest["status"] != "FROZEN":
        raise ValueError(f"Target manifest is {target_manifest['status']}; Phase 1 must not run")
    frozen_targets = target_manifest["frozen_target"]
    if set(frozen_targets) != set(context.symbols):
        raise ValueError("Target manifest does not cover exactly the configured symbols")
    if len(set(frozen_targets.values())) != 1:
        raise ValueError(
            "Per-symbol targets differ; Phase 1 needs one reference configuration per symbol "
            "and the shared-model rule has not been declared"
        )
    target_name = next(iter(frozen_targets.values()))

    output_dir.mkdir(parents=True)
    rows: list[dict[str, Any]] = []
    timing_rows: list[dict[str, Any]] = []
    for symbol, frame in context.datasets.items():
        for fold in context.folds:
            keys = frame["trade_date"].astype(str)
            train = frame.loc[keys.isin(fold["train_dates"])]
            valid = frame.loc[keys.isin(fold["validation_dates"])]
            predictions, timing = _fit_predict(target_name, train, valid)
            for model_name, values in predictions.items():
                timing_rows.append({"symbol": symbol, "fold_id": fold["fold_id"],
                                    "model": model_name, "train_rows": int(len(train)),
                                    "validation_rows": int(len(valid)), **timing[model_name]})
                for position, (_, row) in enumerate(valid.iterrows()):
                    rows.append({
                        "symbol": symbol,
                        "trade_date": row["trade_date"],
                        "fold_id": fold["fold_id"],
                        "target": target_name,
                        "model": model_name,
                        "actual_close": float(row["official_close"]),
                        "cutoff_price": float(row["cutoff_price"]),
                        "predicted_close": float(values[position]),
                    })
    predictions_frame = pd.DataFrame(rows)
    pq.write_table(
        pa.Table.from_pandas(predictions_frame, preserve_index=False),
        output_dir / "predictions.parquet",
    )

    metrics: dict[str, Any] = {}
    coverage: dict[str, Any] = {}
    for symbol in context.symbols:
        metrics[symbol] = {}
        coverage[symbol] = {}
        for model_name in BASELINES:
            selected = predictions_frame.loc[
                (predictions_frame["symbol"] == symbol) & (predictions_frame["model"] == model_name)
            ]
            metrics[symbol][model_name] = {
                "aggregate": regression_metrics(
                    selected["actual_close"], selected["predicted_close"], selected["cutoff_price"]
                ),
                "folds": {
                    str(fold_id): regression_metrics(
                        group["actual_close"], group["predicted_close"], group["cutoff_price"]
                    )
                    for fold_id, group in selected.groupby("fold_id", sort=True)
                },
            }
            expected = {
                fold["fold_id"]: len(fold["validation_dates"]) for fold in context.folds
            }
            produced = selected.groupby("fold_id").size().to_dict()
            finite = int(np.isfinite(selected["predicted_close"].to_numpy()).sum())
            coverage[symbol][model_name] = {
                "expected_rows": expected,
                "produced_rows": {int(key): int(value) for key, value in produced.items()},
                "coverage_ratio": len(selected) / sum(expected.values()),
                "missing_predictions": sum(expected.values()) - len(selected),
                "non_finite_predictions": len(selected) - finite,
                "fallbacks_used": 0,
                "rows_deleted_for_this_model": 0,
            }

    populations = {
        (symbol, model_name): tuple(sorted(
            predictions_frame.loc[
                (predictions_frame["symbol"] == symbol)
                & (predictions_frame["model"] == model_name), "trade_date"
            ].astype(str)
        ))
        for symbol in context.symbols
        for model_name in BASELINES
    }
    full_coverage = all(
        entry["missing_predictions"] == 0
        and entry["non_finite_predictions"] == 0
        and entry["coverage_ratio"] == 1.0
        for symbol_entry in coverage.values()
        for entry in symbol_entry.values()
    )
    verification = {
        "status": "PENDING",
        "experiment_id": "EXP_M1_BASELINE",
        "code_digests": code_digests(),
        "hard_gates": {
            "TARGET_FROZEN": {
                "passed": True,
                "target": target_name,
                "inverse_to_price": target_manifest["definition"]["inverse_to_price"],
                "manifest": str(target_manifest_path),
                "manifest_sha256": _sha256(target_manifest_path),
            },
            "DATA_READINESS": {
                "passed": context.scoring_manifest["status"] == "PASS",
                "manifest_sha256": _sha256(context.scoring_manifest_path),
                "eligible_dates_sha256": context.eligible_dates_digest,
                "owner_accept": context.scoring_manifest.get("owner_accept", "SEE_DECISION_REGISTRY"),
            },
            "EXACT_FOLD_MANIFEST": {
                "passed": True,
                "manifest_sha256": _sha256(context.fold_manifest_path),
                "fold_count": len(context.folds),
            },
            "FINAL_TEST_ISOLATION": {
                "passed": context.dates[-1] < date.fromisoformat(config["periods"]["final_test_start"]),
                "latest_scored_date": context.dates[-1].isoformat(),
                "final_test_start": config["periods"]["final_test_start"],
                "sealed_paths_loaded": sorted(
                    path for path in context.loaded_paths if "sealed" in Path(path).parts
                ),
            },
            "COMPARISON_POPULATION": {
                "passed": len(set(populations.values())) == 1,
                "cells": len(populations),
                "scored_rows_per_cell": len(next(iter(populations.values()))),
            },
            "FULL_COVERAGE_NO_FALLBACK": {
                "passed": full_coverage,
                "policy": config["scoring"]["fallback_on_missing_prediction"],
            },
        },
    }
    failed = sorted(name for name, gate in verification["hard_gates"].items() if not gate["passed"])
    verification["status"] = "FAIL" if failed else "PASS"
    verification["failed_gates"] = failed

    timing_frame = pd.DataFrame(timing_rows)
    timing_report = {
        "wall_clock_seconds_total": float(timing_frame[["fit_seconds", "predict_seconds"]].sum().sum()),
        "per_model": timing_frame.groupby("model")[["fit_seconds", "predict_seconds"]]
        .sum().round(6).reset_index().to_dict("records"),
        "per_fold": timing_frame.round(6).to_dict("records"),
    }
    run_manifest = {
        "status": verification["status"],
        "failed_gates": failed,
        "experiment_id": "EXP_M1_BASELINE",
        "milestone": "M1",
        "spec": "src/task3/versions5/experiment_specs/EXP_M1_BASELINE.md",
        "protocol_revision": config["protocol_revision"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "code_digests": code_digests(),
        "development_only": True,
        "final_test_status": "LOCKED_NOT_READ",
        "target": target_name,
        "models": list(BASELINES),
        "eligible_dates": len(context.dates),
        "eligible_dates_sha256": context.eligible_dates_digest,
        "scored_rows_per_cell": len(next(iter(populations.values()))),
        "scorable_start": context.dates[0].isoformat(),
        "scorable_end": context.dates[-1].isoformat(),
        "outputs": ["predictions.parquet", "metrics.json", "coverage.json",
                    "timing.json", "verification.json"],
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "coverage.json", coverage)
    _json_dump(output_dir / "timing.json", timing_report)
    _json_dump(output_dir / "verification.json", verification)
    _json_dump(output_dir / "run_manifest.json", run_manifest)
    if failed:
        raise RuntimeError(
            f"Phase 1 hard gates failed: {failed}. This is a technical failure to fix, "
            "not evidence about the research question."
        )
    return {"manifest": run_manifest, "metrics": metrics, "coverage": coverage}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = run_phase1(args.config, output_dir=args.output_dir)
    print(json.dumps({"status": result["manifest"]["status"],
                      "target": result["manifest"]["target"],
                      "rows_per_cell": result["manifest"]["scored_rows_per_cell"],
                      "rmse": {symbol: {model: round(payload["aggregate"]["rmse"], 4)
                                        for model, payload in models.items()}
                               for symbol, models in result["metrics"].items()}},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
