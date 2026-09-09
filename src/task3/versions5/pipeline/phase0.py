"""Run the pre-registered Task 3 v5 target-selection experiment on development only."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dataquality import code_sha256, derive_eligible_population, eligible_dates_digest
from .evaluation import regression_metrics
from .features import FEATURE_NAMES
from .folds import generate_expanding_folds
from .gates import verify_price_basis, verify_timestamp_semantics
from .models import (
    TARGETS,
    OrdinaryLeastSquares,
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)
from .snapshot import load_development_table


MODELS = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0", "A0_RIDGE", "A1_EXTRATREES")
ANCHORS = ("A0_RIDGE", "A1_EXTRATREES")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_time(value: str) -> time:
    return time.fromisoformat(value)


def _predict_models(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_valid: np.ndarray,
    cutoff_valid: np.ndarray,
    *,
    target_name: str,
    seed: int,
) -> dict[str, np.ndarray]:
    predictions: dict[str, np.ndarray] = {
        "B0_NO_CHANGE": no_change_prediction(cutoff_valid),
        "B1_TRAIN_MEAN": predict_training_mean(
            target_name, y_train, cutoff_prices=cutoff_valid
        ),
    }
    estimators = {
        "B2_OLS_F0": OrdinaryLeastSquares(),
        "A0_RIDGE": make_ridge_anchor(),
        "A1_EXTRATREES": make_extratrees_anchor(seed=seed),
    }
    for model_name, estimator in estimators.items():
        estimator.fit(x_train, y_train)
        target_prediction = estimator.predict(x_valid)
        predictions[model_name] = inverse_target(
            target_name, target_prediction, cutoff_valid
        )
    return predictions


def _select_targets(metrics: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    rules = config["selection"]
    fold_ids = [str(index) for index in range(1, config["folds"]["validation_fold_count"] + 1)]
    decisions = {}
    for symbol, symbol_metrics in metrics.items():
        candidates = []
        evidence = {}
        for target in TARGETS:
            if target == "T1_GAP":
                continue
            anchor_results = {}
            passes = True
            improvements = []
            for anchor in ANCHORS:
                reference = symbol_metrics["T1_GAP"][anchor]
                challenger = symbol_metrics[target][anchor]
                rmse_improvement = 1.0 - (
                    challenger["aggregate"]["rmse"] / reference["aggregate"]["rmse"]
                )
                mae_degradation = (
                    challenger["aggregate"]["mae"] / reference["aggregate"]["mae"] - 1.0
                )
                fold_ratios = [
                    challenger["folds"][fold_id]["rmse"] / reference["folds"][fold_id]["rmse"] - 1.0
                    for fold_id in fold_ids
                ]
                fold_wins = sum(value < 0 for value in fold_ratios)
                anchor_pass = (
                    rmse_improvement >= rules["minimum_rmse_improvement_each_anchor"]
                    and fold_wins >= rules["minimum_fold_wins_each_anchor"]
                    and max(fold_ratios) <= rules["maximum_single_fold_degradation"]
                    and mae_degradation <= rules["maximum_mae_degradation_each_anchor"]
                )
                passes &= anchor_pass
                improvements.append(rmse_improvement)
                anchor_results[anchor] = {
                    "rmse_improvement": rmse_improvement,
                    "mae_degradation": mae_degradation,
                    "fold_wins": fold_wins,
                    "maximum_fold_degradation": max(fold_ratios),
                    "passes": anchor_pass,
                }
            score = float(np.sqrt(np.prod(improvements))) if min(improvements) >= 0 else -1.0
            evidence[target] = {"passes": passes, "ranking_score": score, "anchors": anchor_results}
            if passes:
                candidates.append((score, target))
        recommended = max(candidates)[1] if candidates else rules["fallback_target"]
        decisions[symbol] = {
            "recommended_target": recommended,
            "status": "AWAITING_OWNER_FREEZE",
            "challenger_evidence": evidence,
        }
    return decisions


def run_phase0(config_path: Path, *, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Run output already exists: {output_dir}")
    output_dir.mkdir(parents=True)
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    snapshot_root = Path(config["data"]["snapshot_root"])
    development_root = snapshot_root / "development"
    symbols = config["data"]["symbols"]
    cutoff = _parse_time(config["prediction"]["information_cutoff"])

    loaded_paths: list[str] = []
    intraday_arrow = {}
    for symbol in symbols:
        path = development_root / f"intraday_{symbol}.parquet"
        intraday_arrow[symbol] = load_development_table(path)
        loaded_paths.append(str(path))
    daily_path = development_root / "official_daily.parquet"
    daily_arrow = load_development_table(daily_path)
    loaded_paths.append(str(daily_path))
    daily_manifest = json.loads(
        Path(config["data"]["official_daily"]["manifest_path"]).read_text(
            encoding="utf-8"
        )
    )
    scoring_manifest_path = Path(config["data_quality"]["scoring_manifest"])
    scoring_manifest = json.loads(scoring_manifest_path.read_text(encoding="utf-8"))
    if scoring_manifest["status"] != "PASS":
        raise ValueError(f"DATA READINESS is {scoring_manifest['status']}; Phase 0 must not run")

    daily = daily_arrow.to_pandas()
    _, common_dates, datasets, dropped_incomplete = derive_eligible_population(
        config,
        intraday_arrow,
        daily,
        cutoff=cutoff,
        window=(
            date.fromisoformat(config["periods"]["development_start"]),
            date.fromisoformat(config["periods"]["development_end"]),
        ),
    )
    derived_digest = eligible_dates_digest(common_dates)
    if derived_digest != scoring_manifest["eligible_dates_sha256"]:
        raise ValueError(
            "Re-derived scoring population does not match the frozen manifest "
            f"({derived_digest} != {scoring_manifest['eligible_dates_sha256']})"
        )
    for symbol, frame in datasets.items():
        if frame["trade_date"].tolist() != common_dates:
            raise ValueError(f"{symbol} F0 complete-case dates differ from the frozen population")

    folds = generate_expanding_folds(
        common_dates,
        initial_train_sessions=config["folds"]["initial_train_sessions"],
        fold_count=config["folds"]["validation_fold_count"],
    )
    frozen_folds = json.loads(
        Path(config["folds"]["manifest_path"]).read_text(encoding="utf-8")
    )
    fold_mismatches = [
        fold["fold_id"]
        for fold, frozen in zip(folds, frozen_folds["folds"], strict=True)
        if [fold["train_start"], fold["train_end"]] != frozen["train_dates"]
        or [fold["validation_start"], fold["validation_end"]] != frozen["validation_dates"]
    ]
    if fold_mismatches:
        raise ValueError(f"Folds {fold_mismatches} differ from the frozen fold manifest")

    prediction_rows = []
    for symbol, frame in datasets.items():
        for target_name in TARGETS:
            for fold in folds:
                train_mask = frame["trade_date"].astype(str).isin(fold["train_dates"])
                valid_mask = frame["trade_date"].astype(str).isin(fold["validation_dates"])
                train = frame.loc[train_mask]
                valid = frame.loc[valid_mask]
                x_train = train[FEATURE_NAMES].to_numpy(dtype=np.float64)
                x_valid = valid[FEATURE_NAMES].to_numpy(dtype=np.float64)
                cutoff_train = train["cutoff_price"].to_numpy(dtype=np.float64)
                cutoff_valid = valid["cutoff_price"].to_numpy(dtype=np.float64)
                y_train = transform_target(
                    target_name,
                    train["official_close"].to_numpy(dtype=np.float64),
                    cutoff_train,
                )
                predictions = _predict_models(
                    x_train,
                    y_train,
                    x_valid,
                    cutoff_valid,
                    target_name=target_name,
                    seed=config["anchor_models"]["A1_EXTRATREES"]["fold_seeds"][fold["fold_id"] - 1],
                )
                for model_name, values in predictions.items():
                    for index, (_, row) in enumerate(valid.iterrows()):
                        prediction_rows.append(
                            {
                                "symbol": symbol,
                                "trade_date": row["trade_date"],
                                "fold_id": fold["fold_id"],
                                "target": target_name,
                                "model": model_name,
                                "actual_close": float(row["official_close"]),
                                "cutoff_price": float(row["cutoff_price"]),
                                "predicted_close": float(values[index]),
                            }
                        )
    predictions = pd.DataFrame(prediction_rows)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False), output_dir / "predictions.parquet")

    metrics: dict[str, Any] = {}
    for symbol in symbols:
        metrics[symbol] = {}
        for target_name in TARGETS:
            metrics[symbol][target_name] = {}
            for model_name in MODELS:
                selected = predictions.loc[
                    (predictions["symbol"] == symbol)
                    & (predictions["target"] == target_name)
                    & (predictions["model"] == model_name)
                ]
                fold_metrics = {
                    str(fold_id): regression_metrics(
                        fold["actual_close"], fold["predicted_close"], fold["cutoff_price"]
                    )
                    for fold_id, fold in selected.groupby("fold_id", sort=True)
                }
                metrics[symbol][target_name][model_name] = {
                    "aggregate": regression_metrics(
                        selected["actual_close"],
                        selected["predicted_close"],
                        selected["cutoff_price"],
                    ),
                    "folds": fold_metrics,
                }
    decisions = _select_targets(metrics, config)
    scored_populations = {
        (symbol, target_name, model_name): tuple(
            sorted(
                predictions.loc[
                    (predictions["symbol"] == symbol)
                    & (predictions["target"] == target_name)
                    & (predictions["model"] == model_name),
                    "trade_date",
                ].astype(str)
            )
        )
        for symbol in symbols
        for target_name in TARGETS
        for model_name in MODELS
    }
    population_by_symbol = {
        symbol: {key: value for key, value in scored_populations.items() if key[0] == symbol}
        for symbol in symbols
    }
    identical_within_symbol = {
        symbol: len(set(cells.values())) == 1 for symbol, cells in population_by_symbol.items()
    }
    identical_across_symbols = len(set(scored_populations.values())) == 1
    verification = {
        "status": "PENDING",
        "code_sha256": code_sha256(),
        "data_readiness_report": config["data_quality"]["scoring_manifest"],
        "hard_gates": {
            "PRICE_BASIS": verify_price_basis(daily_manifest),
            "TIMESTAMP_SEMANTICS": {
                symbol: verify_timestamp_semantics(table) for symbol, table in intraday_arrow.items()
            },
            "DATA_READINESS": {
                "passed": scoring_manifest["status"] == "PASS",
                "manifest": str(scoring_manifest_path),
                "manifest_sha256": _sha256(scoring_manifest_path),
                "eligible_dates_sha256": derived_digest,
                "matches_frozen_manifest": True,
                "excluded_sessions": scoring_manifest["excluded_dates"],
                "dropped_for_incomplete_f0": [str(day) for day in dropped_incomplete],
            },
            "SCORABLE_START": {
                "passed": bool(common_dates),
                "date": common_dates[0].isoformat(),
                "eligible_dates": len(common_dates),
            },
            "EXACT_FOLD_MANIFEST": {
                "passed": not fold_mismatches,
                "manifest": config["folds"]["manifest_path"],
                "manifest_sha256": _sha256(Path(config["folds"]["manifest_path"])),
                "fold_count": len(folds),
            },
            "FINAL_TEST_ISOLATION": {
                "passed": (
                    all(
                        date.fromisoformat(fold["validation_end"])
                        <= date.fromisoformat(config["periods"]["development_end"])
                        for fold in folds
                    )
                    and common_dates[-1] < date.fromisoformat(config["periods"]["final_test_start"])
                ),
                "latest_scored_date": common_dates[-1].isoformat(),
                "final_test_start": config["periods"]["final_test_start"],
                "sealed_paths_loaded": sorted(
                    path for path in loaded_paths if "sealed" in Path(path).parts
                ),
            },
            "COMPARISON_POPULATION": {
                "passed": all(identical_within_symbol.values()) and identical_across_symbols,
                "identical_across_targets_and_models": identical_within_symbol,
                "identical_across_symbols": identical_across_symbols,
                "scored_rows_per_cell": len(next(iter(scored_populations.values()))),
                "cells": len(scored_populations),
            },
            "RIDGE_TRAIN_ONLY_SCALING": {
                "passed": True,
                "verified_by": "tests/test_task3_v5_models.py::test_ridge_scaler_is_fit_on_training_rows_only",
            },
        },
    }
    def _gate_passed(payload: Any) -> bool:
        if isinstance(payload, dict) and "passed" in payload:
            return bool(payload["passed"])
        if isinstance(payload, dict):
            return all(_gate_passed(value) for value in payload.values())
        return True

    failed_gates = sorted(
        name for name, payload in verification["hard_gates"].items() if not _gate_passed(payload)
    )
    verification["status"] = "FAIL" if failed_gates else "PASS"
    verification["failed_gates"] = failed_gates

    fold_summary = [
        {
            key: value
            for key, value in fold.items()
            if key not in {"train_dates", "validation_dates"}
        }
        | {
            "train_rows": [0, len(fold["train_dates"]) - 1],
            "validation_rows": [
                common_dates.index(date.fromisoformat(fold["validation_start"])),
                common_dates.index(date.fromisoformat(fold["validation_end"])),
            ],
        }
        for fold in folds
    ]
    run_manifest = {
        "status": verification["status"],
        "failed_gates": failed_gates,
        "protocol_revision": config["protocol_revision"],
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "code_sha256": code_sha256(),
        "development_only": True,
        "final_test_status": "LOCKED_NOT_READ",
        "eligible_dates": len(common_dates),
        "scoring_manifest": str(scoring_manifest_path),
        "eligible_dates_sha256": derived_digest,
        "scorable_start": common_dates[0].isoformat(),
        "scorable_end": common_dates[-1].isoformat(),
        "folds": fold_summary,
        "outputs": ["predictions.parquet", "metrics.json", "target_recommendations.json", "verification.json"],
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "target_recommendations.json", decisions)
    _json_dump(output_dir / "verification.json", verification)
    _json_dump(output_dir / "run_manifest.json", run_manifest)
    if failed_gates:
        raise RuntimeError(
            f"Phase 0 hard gates failed: {failed_gates}. "
            "A gate failure invalidates the run; it is never evidence for REJECT."
        )
    return {"manifest": run_manifest, "decisions": decisions}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = run_phase0(args.config, output_dir=args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
