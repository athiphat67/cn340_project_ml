"""Run and freeze the Task 3 v5.3 next-session reference baselines."""

from __future__ import annotations

import argparse
import json
import time as clock
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.features_v52 import FEATURE_NAMES_V52, derive_population_v52
from src.task3.versions5.pipeline.models import (
    OrdinaryLeastSquares,
    inverse_target,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)
from src.task3.versions5.pipeline.snapshot import load_development_table
from src.task3.versions5_3.pipeline.m0 import (
    _digest_lines,
    _json_dump,
    _load_calendar,
    _method_digests,
    _pair_digest,
    _publish_json,
    _sha256,
    attach_next_session_labels,
    build_next_session_mapping,
)


BASELINES = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0")


def _load_pinned(spec: dict[str, str]) -> dict[str, Any]:
    path = Path(spec["path"])
    actual = _sha256(path)
    if actual != spec["sha256"]:
        raise ValueError(f"pinned input changed: {path} ({actual} != {spec['sha256']})")
    return json.loads(path.read_text(encoding="utf-8"))


def _fit_predict(
    target_name: str,
    train: pd.DataFrame,
    valid: pd.DataFrame,
) -> tuple[dict[str, np.ndarray], dict[str, dict[str, float]], dict[str, dict[str, Any]]]:
    cutoff_train = train["cutoff_price"].to_numpy(dtype=np.float64)
    cutoff_valid = valid["cutoff_price"].to_numpy(dtype=np.float64)
    y_train = transform_target(
        target_name, train["target_close"].to_numpy(dtype=np.float64), cutoff_train
    )
    predictions: dict[str, np.ndarray] = {}
    timing: dict[str, dict[str, float]] = {}
    states: dict[str, dict[str, Any]] = {}

    start = clock.perf_counter()
    predictions["B0_NO_CHANGE"] = no_change_prediction(cutoff_valid)
    timing["B0_NO_CHANGE"] = {
        "fit_seconds": 0.0,
        "predict_seconds": clock.perf_counter() - start,
    }
    states["B0_NO_CHANGE"] = {"kind": "no_fit"}

    start = clock.perf_counter()
    target_mean = float(np.mean(y_train))
    fitted = clock.perf_counter()
    predictions["B1_TRAIN_MEAN"] = predict_training_mean(
        target_name, y_train, cutoff_prices=cutoff_valid
    )
    timing["B1_TRAIN_MEAN"] = {
        "fit_seconds": fitted - start,
        "predict_seconds": clock.perf_counter() - fitted,
    }
    states["B1_TRAIN_MEAN"] = {"kind": "target_mean", "target_mean": target_mean}

    x_train = train[FEATURE_NAMES_V52].to_numpy(dtype=np.float64)
    x_valid = valid[FEATURE_NAMES_V52].to_numpy(dtype=np.float64)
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
    states["B2_OLS_F0"] = {
        "kind": "ols_f0",
        "intercept": estimator.intercept_,
        "coefficients": estimator.coef_.tolist(),
        "feature_names": FEATURE_NAMES_V52,
    }
    return predictions, timing, states


def _predict_from_state(
    target_name: str, model: str, state: dict[str, Any], valid: pd.DataFrame
) -> np.ndarray:
    cutoff = valid["cutoff_price"].to_numpy(dtype=np.float64)
    if model == "B0_NO_CHANGE":
        return no_change_prediction(cutoff)
    if model == "B1_TRAIN_MEAN":
        values = np.full(len(valid), state["target_mean"], dtype=np.float64)
        return inverse_target(target_name, values, cutoff)
    if model == "B2_OLS_F0":
        if state["feature_names"] != FEATURE_NAMES_V52:
            raise ValueError("serialized OLS feature order differs from the frozen registry")
        features = valid[FEATURE_NAMES_V52].to_numpy(dtype=np.float64)
        values = state["intercept"] + features @ np.asarray(
            state["coefficients"], dtype=np.float64
        )
        return inverse_target(target_name, values, cutoff)
    raise ValueError(f"unknown baseline: {model}")


def _load_context(
    config: dict[str, Any], protocol: dict[str, Any]
) -> tuple[
    dict[str, pd.DataFrame],
    list[date],
    pd.DataFrame,
    list[str],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
]:
    scoring = _load_pinned(config["inputs"]["scoring_manifest"])
    fold_manifest = _load_pinned(config["inputs"]["fold_manifest"])
    target_manifest = _load_pinned(config["inputs"]["target_manifest"])
    if scoring["status"] != "PASS" or fold_manifest["status"] != "FROZEN":
        raise ValueError("M1 requires PASS scoring and FROZEN fold manifests")
    if target_manifest["status"] != "FROZEN":
        raise ValueError("M1 requires a FROZEN target manifest")

    calendar_dates, _ = _load_calendar(protocol["data"]["calendar"])
    start = date.fromisoformat(protocol["periods"]["development_start"])
    end = date.fromisoformat(protocol["periods"]["development_end"])
    mapping = build_next_session_mapping(
        calendar_dates,
        [day for day in calendar_dates if start <= day <= end],
        partition_end=end,
    )
    cutoff = time.fromisoformat(protocol["prediction"]["information_cutoff"])
    development_root = Path(protocol["data"]["snapshot_root"]) / "development"
    loaded_paths = []
    intraday = {}
    for symbol in protocol["data"]["symbols"]:
        path = development_root / f"intraday_{symbol}.parquet"
        intraday[symbol] = load_development_table(path)
        loaded_paths.append(str(path))
    daily_path = development_root / "official_daily.parquet"
    daily = load_development_table(daily_path).to_pandas()
    loaded_paths.append(str(daily_path))

    _, base_dates, base_datasets, _ = derive_population_v52(
        protocol, intraday, daily, cutoff=cutoff, window=(start, end)
    )
    scoring_dates = sorted(
        set(base_dates)
        & set(mapping.loc[mapping["mapping_status"] == "OK", "origin_trade_date"])
    )
    pair_frame = mapping[
        mapping["origin_trade_date"].isin(scoring_dates)
        & (mapping["mapping_status"] == "OK")
    ]
    if len(scoring_dates) != scoring["scoring_sessions"]:
        raise ValueError("re-derived scoring row count differs from the frozen manifest")
    if _digest_lines([day.isoformat() for day in scoring_dates]) != scoring["origin_dates_sha256"]:
        raise ValueError("re-derived origin digest differs from the frozen manifest")
    if _pair_digest(pair_frame) != scoring["origin_target_pair_sha256"]:
        raise ValueError("re-derived origin/target digest differs from the frozen manifest")

    datasets = {
        symbol: attach_next_session_labels(frame, mapping, daily, symbol=symbol)
        for symbol, frame in base_datasets.items()
    }
    datasets = {
        symbol: frame[frame["origin_trade_date"].isin(scoring_dates)]
        .sort_values("origin_trade_date")
        .reset_index(drop=True)
        for symbol, frame in datasets.items()
    }
    if any(frame["target_close"].isna().any() for frame in datasets.values()):
        raise ValueError("a frozen M1 scoring pair has no target label")
    return (
        datasets,
        scoring_dates,
        mapping,
        loaded_paths,
        scoring,
        fold_manifest,
        target_manifest,
    )


def _metrics(predictions: pd.DataFrame, symbols: list[str]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for symbol in symbols:
        output[symbol] = {}
        for model in BASELINES:
            cell = predictions[
                (predictions["symbol"] == symbol) & (predictions["model"] == model)
            ]
            output[symbol][model] = {
                "aggregate": regression_metrics(
                    cell["actual_close"], cell["predicted_close"], cell["cutoff_price"]
                ),
                "folds": {
                    str(fold_id): regression_metrics(
                        fold["actual_close"], fold["predicted_close"], fold["cutoff_price"]
                    )
                    for fold_id, fold in cell.groupby("fold_id", sort=True)
                },
            }
    return output


def run(config_path: Path, *, run_id: str, publish_registry: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    protocol_path = Path(config["protocol_config"]["path"])
    if _sha256(protocol_path) != config["protocol_config"]["sha256"]:
        raise ValueError("frozen protocol config digest changed")
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if protocol["protocol_revision"] != config["protocol_revision"]:
        raise ValueError("M1 and protocol revisions differ")
    code_digests = _method_digests(protocol)
    code_digests[str(Path(__file__))] = _sha256(Path(__file__))

    output_dir = Path(config["artifacts_root"]) / run_id / "m1_baseline"
    if output_dir.exists():
        raise FileExistsError(f"run output already exists: {output_dir}")
    output_dir.mkdir(parents=True)

    (
        datasets,
        scoring_dates,
        mapping,
        loaded_paths,
        scoring_manifest,
        fold_manifest,
        target_manifest,
    ) = _load_context(config, protocol)
    symbols = list(protocol["data"]["symbols"])
    frozen_targets = target_manifest["frozen_targets"]
    if set(frozen_targets) != set(symbols):
        raise ValueError("frozen target manifest does not cover the configured symbols")
    folds = fold_manifest["folds"]

    rows = []
    timing_rows = []
    state_rows = []
    train_timing_ok = True
    for symbol, frame in datasets.items():
        target_name = frozen_targets[symbol]
        for fold in folds:
            train = frame[frame["origin_trade_date"].astype(str).isin(fold["train_dates"])]
            valid = frame[frame["origin_trade_date"].astype(str).isin(fold["validation_dates"])]
            validation_start = date.fromisoformat(fold["validation_boundary"][0])
            train_timing_ok &= bool(
                len(train) and (train["target_trade_date"] < validation_start).all()
            )
            predictions, timing, states = _fit_predict(target_name, train, valid)
            for model, values in predictions.items():
                timing_rows.append(
                    {
                        "symbol": symbol,
                        "fold_id": fold["fold_id"],
                        "model": model,
                        "train_rows": len(train),
                        "validation_rows": len(valid),
                        **timing[model],
                    }
                )
                state_rows.append(
                    {
                        "symbol": symbol,
                        "fold_id": fold["fold_id"],
                        "model": model,
                        "target": target_name,
                        "train_rows": len(train),
                        "train_origin_end": str(train["origin_trade_date"].max()),
                        "train_target_end": str(train["target_trade_date"].max()),
                        "state": states[model],
                    }
                )
                for position, (_, item) in enumerate(valid.iterrows()):
                    rows.append(
                        {
                            "symbol": symbol,
                            "origin_trade_date": item["origin_trade_date"],
                            "target_trade_date": item["target_trade_date"],
                            "fold_id": fold["fold_id"],
                            "target": target_name,
                            "model": model,
                            "actual_close": float(item["target_close"]),
                            "cutoff_price": float(item["cutoff_price"]),
                            "predicted_close": float(values[position]),
                        }
                    )
    predictions = pd.DataFrame(rows)
    pq.write_table(
        pa.Table.from_pandas(predictions, preserve_index=False),
        output_dir / "predictions.parquet",
    )
    _json_dump(output_dir / "fitted_states.json", state_rows)

    serialized_states = json.loads((output_dir / "fitted_states.json").read_text())
    state_index = {
        (item["symbol"], item["fold_id"], item["model"]): item for item in serialized_states
    }
    replay_max_abs_diff = 0.0
    tolerance = float(config["serialization_tolerance"])
    for symbol, frame in datasets.items():
        for fold in folds:
            valid = frame[frame["origin_trade_date"].astype(str).isin(fold["validation_dates"])]
            for model in BASELINES:
                item = state_index[(symbol, fold["fold_id"], model)]
                replay = _predict_from_state(item["target"], model, item["state"], valid)
                original = predictions.loc[
                    (predictions["symbol"] == symbol)
                    & (predictions["fold_id"] == fold["fold_id"])
                    & (predictions["model"] == model),
                    "predicted_close",
                ].to_numpy()
                replay_max_abs_diff = max(
                    replay_max_abs_diff, float(np.max(np.abs(replay - original)))
                )

    metrics = _metrics(predictions, symbols)
    coverage = {}
    expected_rows = sum(fold["validation_sessions"] for fold in folds)
    for symbol in symbols:
        coverage[symbol] = {}
        for model in BASELINES:
            cell = predictions[
                (predictions["symbol"] == symbol) & (predictions["model"] == model)
            ]
            coverage[symbol][model] = {
                "expected_rows": expected_rows,
                "produced_rows": len(cell),
                "coverage_ratio": len(cell) / expected_rows,
                "missing_predictions": expected_rows - len(cell),
                "non_finite_predictions": int(
                    (~np.isfinite(cell["predicted_close"].to_numpy())).sum()
                ),
                "fallbacks_used": 0,
                "rows_deleted_for_this_model": 0,
                "per_fold_rows": {
                    str(key): int(value)
                    for key, value in cell.groupby("fold_id").size().items()
                },
            }
    full_coverage = all(
        cell["coverage_ratio"] == 1.0 and cell["non_finite_predictions"] == 0
        for models in coverage.values()
        for cell in models.values()
    )
    populations = {
        (symbol, model): tuple(
            predictions.loc[
                (predictions["symbol"] == symbol) & (predictions["model"] == model),
                ["origin_trade_date", "target_trade_date"],
            ].astype(str).itertuples(index=False, name=None)
        )
        for symbol in symbols
        for model in BASELINES
    }
    inverse_ok = all(
        np.allclose(
            inverse_target(
                frozen_targets[symbol],
                transform_target(
                    frozen_targets[symbol],
                    frame["target_close"].to_numpy(dtype=np.float64),
                    frame["cutoff_price"].to_numpy(dtype=np.float64),
                ),
                frame["cutoff_price"].to_numpy(dtype=np.float64),
            ),
            frame["target_close"].to_numpy(dtype=np.float64),
            rtol=0,
            atol=1e-12,
        )
        for symbol, frame in datasets.items()
    )
    gates = {
        "TARGET_FROZEN": target_manifest["status"] == "FROZEN",
        "DATA_READINESS": scoring_manifest["status"] == "PASS",
        "EXACT_FOLD_MANIFEST": fold_manifest["status"] == "FROZEN",
        "FINAL_TEST_ISOLATION": (
            scoring_dates[-1] < date.fromisoformat(protocol["periods"]["final_test_start"])
            and not any("sealed" in Path(path).parts for path in loaded_paths)
        ),
        "COMPARISON_POPULATION": len(set(populations.values())) == 1,
        "FULL_COVERAGE_NO_FALLBACK": full_coverage,
        "TRAIN_LABEL_AVAILABILITY": train_timing_ok,
        "TARGET_INVERSE": inverse_ok,
        "SERIALIZATION_REPLAY": replay_max_abs_diff <= tolerance,
    }
    failed = [name for name, passed in gates.items() if not passed]
    verification = {
        "status": "PASS" if not failed else "FAIL",
        "failed_gates": failed,
        "hard_gates": {name: "PASS" if passed else "FAIL" for name, passed in gates.items()},
        "input_manifest_sha256": {
            name: spec["sha256"] for name, spec in config["inputs"].items()
        },
        "origin_target_pair_sha256": scoring_manifest["origin_target_pair_sha256"],
        "scored_rows_per_cell": expected_rows,
        "serialization_replay_max_abs_diff": replay_max_abs_diff,
        "serialization_tolerance": tolerance,
        "sealed_paths_loaded": [path for path in loaded_paths if "sealed" in Path(path).parts],
        "code_digests": code_digests,
    }

    timing_frame = pd.DataFrame(timing_rows)
    timing = {
        "wall_clock_seconds_total": float(
            timing_frame[["fit_seconds", "predict_seconds"]].sum().sum()
        ),
        "per_model": timing_frame.groupby("model")[["fit_seconds", "predict_seconds"]]
        .sum()
        .reset_index()
        .to_dict("records"),
        "per_fold": timing_rows,
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "coverage.json", coverage)
    _json_dump(output_dir / "timing.json", timing)
    _json_dump(output_dir / "verification.json", verification)

    run_manifest = {
        "status": verification["status"],
        "run_id": run_id,
        "experiment_id": config["experiment_id"],
        "protocol_revision": config["protocol_revision"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "development_only": True,
        "final_test_status": "SEALED_NOT_LOADED",
        "test_exposure": scoring_manifest["test_exposure"],
        "targets": frozen_targets,
        "models": list(BASELINES),
        "scoring_sessions": len(scoring_dates),
        "scored_rows_per_cell": expected_rows,
        "origin_target_pair_sha256": scoring_manifest["origin_target_pair_sha256"],
        "outputs": [
            "predictions.parquet",
            "metrics.json",
            "coverage.json",
            "timing.json",
            "fitted_states.json",
            "verification.json",
        ],
    }
    _json_dump(output_dir / "run_manifest.json", run_manifest)
    if failed:
        raise RuntimeError(f"M1 technical gates failed: {failed}")

    reference_manifest = {
        "manifest_id": "task3-v5.3-baseline-reference",
        "status": "AWAITING_OWNER_ACCEPTANCE",
        "milestone": "M1",
        "experiment_id": config["experiment_id"],
        "protocol_revision": config["protocol_revision"],
        "run_id": run_id,
        "role": "Frozen reference procedures and scores for v5.3 M2 challengers.",
        "configuration": {
            "targets": frozen_targets,
            "features": FEATURE_NAMES_V52,
            "models": list(BASELINES),
            "scoring_sessions": len(scoring_dates),
            "scored_rows_per_cell": expected_rows,
            "origin_target_pair_sha256": scoring_manifest["origin_target_pair_sha256"],
            "input_manifest_sha256": verification["input_manifest_sha256"],
            "config": str(config_path),
            "config_sha256": _sha256(config_path),
            "code_digests": code_digests,
        },
        "reference_metrics": metrics,
        "coverage": coverage,
        "verification": verification,
        "artifacts": {
            name: {
                "path": str(output_dir / name),
                "sha256": _sha256(output_dir / name),
            }
            for name in (
                "run_manifest.json",
                "predictions.parquet",
                "metrics.json",
                "coverage.json",
                "fitted_states.json",
                "verification.json",
            )
        },
        "owner_acceptance": None,
    }
    _json_dump(output_dir / "baseline_reference_manifest_v53.json", reference_manifest)
    if publish_registry:
        _publish_json(Path(config["reference_manifest"]), reference_manifest)
    return {"run": run_manifest, "reference": reference_manifest}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--publish-registry", action="store_true")
    args = parser.parse_args()
    result = run(args.config, run_id=args.run_id, publish_registry=args.publish_registry)
    metrics = result["reference"]["reference_metrics"]
    print(
        json.dumps(
            {
                "status": result["run"]["status"],
                "reference_status": result["reference"]["status"],
                "rows_per_cell": result["run"]["scored_rows_per_cell"],
                "rmse": {
                    symbol: {
                        model: round(payload["aggregate"]["rmse"], 6)
                        for model, payload in models.items()
                    }
                    for symbol, models in metrics.items()
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
