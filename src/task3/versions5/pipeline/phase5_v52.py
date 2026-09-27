"""Nested chronological tuning and benchmark shrinkage for Task 3 v5.2 M5-R."""

from __future__ import annotations

import argparse
import itertools
import json
import platform
import time as clock
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml
import sklearn
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge

from .dataquality import code_digests
from .evaluation import regression_metrics
from .features_v52 import FEATURE_NAMES_V52
from .models import inverse_target, transform_target
from .models_m4 import Scaler
from .peer_snapshot import sha256, write_json
from .phase4_v52 import _build_matrices, _registry_gate
from .v52_runner import Context

PROCEDURES = ("M5_RIDGE", "M5_ET")
M4_REFERENCE_NAMES = {"A01_RIDGE": "M4_A01_RIDGE", "A03_ET": "M4_A03_ET"}


def inner_slices(length: int, initial: int, folds: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding chronological folds covering every row after the initial prefix."""
    if initial <= 0 or folds <= 0 or length <= initial:
        raise ValueError("inner split needs a positive initial prefix and validation rows")
    quotient, remainder = divmod(length - initial, folds)
    sizes = [quotient + (index < remainder) for index in range(folds)]
    if min(sizes) <= 0:
        raise ValueError("inner validation blocks must be non-empty")
    result, stop = [], initial
    for size in sizes:
        valid = np.arange(stop, stop + size)
        result.append((np.arange(stop), valid))
        stop += size
    if stop != length:
        raise AssertionError("inner folds did not consume the training prefix")
    return result


def mix_with_b0(cutoff: np.ndarray, base: np.ndarray, weight: float) -> np.ndarray:
    """Apply the registered price-space mixture with exact endpoint behavior."""
    cutoff = np.asarray(cutoff, dtype=np.float64)
    base = np.asarray(base, dtype=np.float64)
    if not 0.0 <= weight <= 1.0:
        raise ValueError("shrinkage weight must be inside [0, 1]")
    if weight == 0.0:
        return cutoff.copy()
    if weight == 1.0:
        return base.copy()
    return cutoff + weight * (base - cutoff)


def settings_from_config(config: dict[str, Any], procedure: str) -> list[dict[str, Any]]:
    block = config["procedures"][procedure]
    if procedure == "M5_RIDGE":
        return [
            {"setting_id": f"ridge-alpha-{alpha:g}", "alpha": float(alpha)}
            for alpha in block["alpha"]
        ]
    if procedure == "M5_ET":
        return [
            {
                "setting_id": f"et-leaf-{leaf}-depth-{depth if depth is not None else 'none'}-mf-{features:g}",
                "min_samples_leaf": int(leaf),
                "max_depth": depth,
                "max_features": float(features),
            }
            for leaf, depth, features in itertools.product(
                block["min_samples_leaf"], block["max_depth"], block["max_features"]
            )
        ]
    raise KeyError(procedure)


def _fit_base(
    procedure: str,
    setting: dict[str, Any],
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_valid: np.ndarray,
    cutoff_valid: np.ndarray,
    seed: int,
    config: dict[str, Any],
) -> tuple[np.ndarray, dict[str, Any]]:
    y_scaler = Scaler(np.asarray(y_train, dtype=np.float64).reshape(-1, 1))
    scaled_y = y_scaler.apply(np.asarray(y_train).reshape(-1, 1)).ravel()
    if procedure == "M5_RIDGE":
        x_scaler = Scaler(x_train)
        fixed = config["procedures"][procedure]["fixed"]
        estimator = Ridge(alpha=setting["alpha"], **fixed)
        estimator.fit(x_scaler.apply(x_train), scaled_y)
        predicted_scaled = estimator.predict(x_scaler.apply(x_valid))
        x_scaler_object = x_scaler
    else:
        fixed = config["procedures"][procedure]["fixed"]
        estimator = ExtraTreesRegressor(
            min_samples_leaf=setting["min_samples_leaf"],
            max_depth=setting["max_depth"],
            max_features=setting["max_features"],
            random_state=seed,
            **fixed,
        )
        estimator.fit(x_train, scaled_y)
        predicted_scaled = estimator.predict(x_valid)
        x_scaler_object = None
    predicted_target = y_scaler.undo(np.asarray(predicted_scaled).reshape(-1, 1)).ravel()
    predicted_price = inverse_target(config["target"], predicted_target, cutoff_valid)
    if not np.isfinite(predicted_price).all():
        raise FloatingPointError("non-finite base predictions")
    state = {"estimator": estimator, "x_scaler": x_scaler_object, "y_scaler": y_scaler}
    return predicted_price, state


def _metrics(frame: pd.DataFrame, fold_column: str) -> dict[str, Any]:
    return {
        "aggregate": regression_metrics(frame.actual_close, frame.predicted_close, frame.cutoff_price),
        "folds": {
            str(fold): regression_metrics(part.actual_close, part.predicted_close, part.cutoff_price)
            for fold, part in frame.groupby(fold_column, sort=True)
        },
    }


def _gate(candidate: dict[str, Any], baseline: dict[str, Any], gates: dict[str, Any]) -> dict[str, Any]:
    fold_ids = sorted(candidate["folds"], key=int)
    fold_wins = sum(
        candidate["folds"][fold]["rmse"] < baseline["folds"][fold]["rmse"]
        for fold in fold_ids
    )
    worst = max(
        candidate["folds"][fold]["rmse"] / baseline["folds"][fold]["rmse"] - 1.0
        for fold in fold_ids
    )
    mae_harm = candidate["aggregate"]["mae"] / baseline["aggregate"]["mae"] - 1.0
    result = {
        "pooled_rmse": candidate["aggregate"]["rmse"],
        "rmse_improvement_vs_b0": 1.0 - candidate["aggregate"]["rmse"] / baseline["aggregate"]["rmse"],
        "fold_wins": int(fold_wins),
        "worst_fold_degradation": float(worst),
        "pooled_mae_degradation": float(mae_harm),
    }
    result["eligible"] = bool(
        candidate["aggregate"]["rmse"] < baseline["aggregate"]["rmse"]
        and fold_wins >= gates["minimum_fold_wins_vs_b0"]
        and worst <= gates["maximum_single_fold_rmse_degradation"]
        and mae_harm <= gates["maximum_pooled_mae_degradation"]
    )
    return result


def _tie_key(procedure: str, setting: dict[str, Any], weight: float) -> tuple[Any, ...]:
    if procedure == "M5_RIDGE":
        return (weight, -setting["alpha"], setting["setting_id"])
    depth_order = 0 if setting["max_depth"] == 3 else 1
    return (
        weight,
        -setting["min_samples_leaf"],
        depth_order,
        setting["max_features"],
        setting["setting_id"],
    )


def select_inner(
    procedure: str,
    predictions: pd.DataFrame,
    settings: list[dict[str, Any]],
    weights: list[float],
    config: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Select a nonzero setting from complete inner OOF predictions, else B0."""
    b0 = predictions.drop_duplicates(["inner_fold", "row_index"]).copy()
    b0["predicted_close"] = b0["cutoff_price"]
    baseline = _metrics(b0, "inner_fold")
    ledger: list[dict[str, Any]] = [{
        "procedure": procedure, "setting_id": "B0", "lambda": 0.0,
        "metrics": baseline, "gate": {"eligible": False, "role": "declared_selection_outcome"},
    }]
    setting_by_id = {setting["setting_id"]: setting for setting in settings}
    feasible: list[tuple[float, tuple[Any, ...], dict[str, Any]]] = []
    for setting_id, base_rows in predictions.groupby("setting_id", sort=False):
        setting = setting_by_id[setting_id]
        for weight in weights:
            if weight == 0.0:
                continue
            candidate = base_rows.copy()
            candidate["predicted_close"] = mix_with_b0(
                candidate.cutoff_price.to_numpy(float),
                candidate.base_predicted_close.to_numpy(float),
                weight,
            )
            metrics = _metrics(candidate, "inner_fold")
            gate = _gate(metrics, baseline, config["inner"]["gates"])
            record = {
                "procedure": procedure, "setting_id": setting_id, "setting": setting,
                "lambda": float(weight), "metrics": metrics, "gate": gate,
            }
            ledger.append(record)
            if gate["eligible"]:
                feasible.append((gate["pooled_rmse"], _tie_key(procedure, setting, weight), record))
    if not feasible:
        return {"outcome": "B0_ONLY", "setting_id": "B0", "lambda": 0.0}, ledger
    best_rmse = min(item[0] for item in feasible)
    tolerance = config["inner"]["tie_tolerance_fraction"]
    band = [item for item in feasible if item[0] <= best_rmse * (1.0 + tolerance)]
    selected = min(band, key=lambda item: item[1])[2]
    return {
        "outcome": "NONZERO_MODEL", "setting_id": selected["setting_id"],
        "setting": selected["setting"], "lambda": selected["lambda"],
        "inner_gate": selected["gate"],
    }, ledger


def _search(
    procedure: str,
    x: np.ndarray,
    y: np.ndarray,
    close: np.ndarray,
    cutoff: np.ndarray,
    dates: np.ndarray,
    seeds: list[int],
    config: dict[str, Any],
    *,
    symbol: str,
    outer_fold: int | str,
) -> tuple[dict[str, Any], list[dict[str, Any]], pd.DataFrame, int, list[dict[str, Any]]]:
    settings = settings_from_config(config, procedure)
    folds = inner_slices(len(x), config["inner"]["initial_train_sessions"],
                         config["inner"]["validation_fold_count"])
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    fits = 0
    for setting in settings:
        setting_rows = []
        for inner_fold, ((train, valid), seed) in enumerate(zip(folds, seeds, strict=True), 1):
            fits += 1
            try:
                predicted, _ = _fit_base(
                    procedure, setting, x[train], y[train], x[valid], cutoff[valid], seed, config
                )
            except Exception as error:  # recorded; any technical failure invalidates the run
                failures.append({
                    "symbol": symbol, "outer_fold": str(outer_fold), "inner_fold": inner_fold,
                    "procedure": procedure, "setting_id": setting["setting_id"],
                    "error_type": type(error).__name__, "error": str(error),
                })
                setting_rows = []
                break
            for offset, index in enumerate(valid):
                setting_rows.append({
                    "symbol": symbol, "outer_fold": str(outer_fold), "inner_fold": inner_fold,
                    "procedure": procedure, "setting_id": setting["setting_id"],
                    "row_index": int(index), "trade_date": dates[index],
                    "actual_close": float(close[index]), "cutoff_price": float(cutoff[index]),
                    "base_predicted_close": float(predicted[offset]),
                })
        rows.extend(setting_rows)
    frame = pd.DataFrame(rows)
    complete_ids = set(frame.groupby("setting_id").size()[lambda values: values == sum(len(v) for _, v in folds)].index)
    complete_settings = [setting for setting in settings if setting["setting_id"] in complete_ids]
    if complete_settings:
        frame = frame.loc[frame.setting_id.isin(complete_ids)].reset_index(drop=True)
        selection, ledger = select_inner(
            procedure, frame, complete_settings, config["shrinkage_lambda"], config
        )
    else:
        selection = {"outcome": "B0_ONLY", "setting_id": "B0", "lambda": 0.0}
        ledger = []
    selection.update({
        "symbol": symbol, "outer_fold": str(outer_fold),
        "inner_validation_sizes": [int(len(valid)) for _, valid in folds],
    })
    return selection, ledger, frame, fits, failures


def _score_outer(predictions: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for (symbol, procedure), group in predictions.groupby(["symbol", "procedure"], sort=False):
        result.setdefault(symbol, {})[procedure] = _metrics(group, "outer_fold")
    return result


def _bootstrap(
    predictions: pd.DataFrame, procedures: list[str], *, seed: int = 5340, replicates: int = 2000
) -> dict[str, Any]:
    """Descriptive paired circular block bootstrap, resampled within each outer fold."""
    output: dict[str, Any] = {}
    for symbol in predictions.symbol.unique():
        baseline = predictions[(predictions.symbol == symbol) & (predictions.procedure == "B0_NO_CHANGE")]
        keys = ["outer_fold", "trade_date"]
        for procedure in procedures:
            candidate = predictions[(predictions.symbol == symbol) & (predictions.procedure == procedure)]
            merged = baseline.merge(candidate, on=keys, suffixes=("_b0", "_candidate"), validate="one_to_one")
            for block in (5, 10, 20):
                generator = np.random.default_rng(seed + block)
                values = []
                for _ in range(replicates):
                    pieces = []
                    for _, fold in merged.groupby("outer_fold", sort=True):
                        n = len(fold)
                        starts = generator.integers(0, n, size=int(np.ceil(n / block)))
                        positions = np.concatenate([(start + np.arange(block)) % n for start in starts])[:n]
                        pieces.append(fold.iloc[positions])
                    sample = pd.concat(pieces, ignore_index=True)
                    actual = sample.actual_close_b0.to_numpy(float)
                    b0_error = sample.predicted_close_b0.to_numpy(float) - actual
                    candidate_error = sample.predicted_close_candidate.to_numpy(float) - actual
                    b0_rmse = np.sqrt(np.mean(b0_error ** 2))
                    candidate_rmse = np.sqrt(np.mean(candidate_error ** 2))
                    b0_mae = np.mean(np.abs(b0_error))
                    candidate_mae = np.mean(np.abs(candidate_error))
                    values.append((
                        1.0 - candidate_rmse / b0_rmse,
                        candidate_mae / b0_mae - 1.0,
                        np.mean(b0_error ** 2 - candidate_error ** 2),
                    ))
                array = np.asarray(values)
                output[f"{symbol}/{procedure}/block{block}"] = {
                    "replicates": replicates,
                    "rmse_improvement_95pct": np.quantile(array[:, 0], [0.025, 0.975]).tolist(),
                    "mae_degradation_95pct": np.quantile(array[:, 1], [0.025, 0.975]).tolist(),
                    "mean_squared_loss_gain_95pct": np.quantile(array[:, 2], [0.025, 0.975]).tolist(),
                }
    return output


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, default=str, sort_keys=True) + "\n")


def run(
    config_path: Path,
    output_dir: Path,
    *,
    reproduction_reference: Path | None = None,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    started = clock.perf_counter()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    context = Context(Path(config["base_config"]))
    output_dir.mkdir(parents=True)
    matrices, pit_checks, label_checks, loaded_paths = _build_matrices(context, config)
    features = [*config["features"]["f0"], *config["features"]["f1"]]

    outer_rows: list[dict[str, Any]] = []
    inner_frames: list[pd.DataFrame] = []
    ledger: list[dict[str, Any]] = []
    selections: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    fit_count = 0
    matrix_checks: dict[str, Any] = {}

    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        x = frame[features].to_numpy(float)
        close = frame.official_close.to_numpy(float)
        cutoff = frame.cutoff_price.to_numpy(float)
        target = transform_target(config["target"], close, cutoff)
        dates = frame.trade_date.to_numpy()
        matrix_checks[symbol] = {
            "rows": len(frame), "columns": features,
            "finite": bool(np.isfinite(x).all()),
            "target_roundtrip_max_error": float(np.max(np.abs(
                inverse_target(config["target"], target, cutoff) - close
            ))),
        }
        for fold in context.folds:
            outer_fold = fold["fold_id"]
            train_count = len(fold["train_dates"])
            valid_count = len(fold["validation_dates"])
            train = np.arange(train_count)
            valid = np.arange(train_count, train_count + valid_count)
            if list(frame.trade_date.iloc[valid].astype(str)) != list(fold["validation_dates"]):
                raise AssertionError("outer validation indices do not match frozen fold manifest")
            for procedure in PROCEDURES:
                seeds = [config["fold_seeds"][outer_fold - 1] + config["inner_seed_offset"] + i
                         for i in range(1, 4)]
                selected, records, inner, fits, caught = _search(
                    procedure, x[train], target[train], close[train], cutoff[train], dates[train],
                    seeds, config, symbol=symbol, outer_fold=outer_fold,
                )
                fit_count += fits
                ledger.extend(records)
                selections.append(selected)
                failures.extend(caught)
                if not inner.empty:
                    inner_frames.append(inner)
                if selected["outcome"] == "B0_ONLY":
                    predicted = cutoff[valid].copy()
                else:
                    fit_count += 1
                    predicted_base, _ = _fit_base(
                        procedure, selected["setting"], x[train], target[train], x[valid],
                        cutoff[valid], config["fold_seeds"][outer_fold - 1], config,
                    )
                    predicted = mix_with_b0(cutoff[valid], predicted_base, selected["lambda"])
                for offset, index in enumerate(valid):
                    outer_rows.append({
                        "symbol": symbol, "procedure": procedure, "outer_fold": outer_fold,
                        "trade_date": dates[index], "actual_close": float(close[index]),
                        "cutoff_price": float(cutoff[index]), "predicted_close": float(predicted[offset]),
                    })
            for index in valid:
                outer_rows.append({
                    "symbol": symbol, "procedure": "B0_NO_CHANGE", "outer_fold": outer_fold,
                    "trade_date": dates[index], "actual_close": float(close[index]),
                    "cutoff_price": float(cutoff[index]), "predicted_close": float(cutoff[index]),
                })
        print(f"  {symbol} outer folds done", flush=True)

    predictions = pd.DataFrame(outer_rows)
    reference_cfg = config["m4_reference"]
    reference_path = Path(reference_cfg["predictions"])
    m4 = pq.read_table(reference_path).to_pandas()
    for source, renamed in M4_REFERENCE_NAMES.items():
        part = m4.loc[m4.model == source, [
            "symbol", "fold_id", "trade_date", "actual_close", "cutoff_price", "predicted_close"
        ]].rename(columns={"fold_id": "outer_fold"})
        part["procedure"] = renamed
        predictions = pd.concat([predictions, part[predictions.columns]], ignore_index=True)
    predictions = predictions.sort_values(
        ["symbol", "procedure", "outer_fold", "trade_date"]
    ).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False), output_dir / "predictions.parquet")
    if inner_frames:
        inner_predictions = pd.concat(inner_frames, ignore_index=True).sort_values(
            ["symbol", "outer_fold", "procedure", "setting_id", "inner_fold", "trade_date"]
        )
    else:
        inner_predictions = pd.DataFrame()
    pq.write_table(pa.Table.from_pandas(inner_predictions, preserve_index=False),
                   output_dir / "inner_predictions.parquet")
    _write_jsonl(output_dir / "trial_ledger.jsonl", ledger)
    write_json(output_dir / "selection_records.json", selections)
    write_json(output_dir / "technical_failures.json", failures)

    metrics = _score_outer(predictions)
    write_json(output_dir / "metrics.json", metrics)
    comparisons: dict[str, Any] = {"per_symbol": {}}
    champions: dict[str, Any] = {}
    for symbol in context.symbols:
        b0 = metrics[symbol]["B0_NO_CHANGE"]
        rows = {procedure: _gate(metrics[symbol][procedure], b0, config["outer"]["gates"])
                for procedure in PROCEDURES}
        eligible = [name for name in PROCEDURES if rows[name]["eligible"]]
        chosen = None
        if eligible:
            best = min(rows[name]["pooled_rmse"] for name in eligible)
            band = [name for name in eligible if rows[name]["pooled_rmse"] <= best * (
                1.0 + config["outer"]["tie_tolerance_fraction"])]
            chosen = min(band, key=config["outer"]["family_order"].index)
        comparisons["per_symbol"][symbol] = {
            "procedures": rows, "eligible": eligible, "proposed_champion": chosen,
            "terminal_outcome": None if chosen else "NO_ELIGIBLE_CHAMPION",
        }
        champions[symbol] = chosen
    write_json(output_dir / "comparisons.json", comparisons)
    write_json(output_dir / "uncertainty.json", _bootstrap(predictions, list(PROCEDURES)))

    calibration: dict[str, Any] = {}
    calibrated_models: dict[str, Any] = {}
    for symbol, procedure in champions.items():
        if procedure is None:
            calibration[symbol] = {"outcome": "NOT_RUN_NO_ELIGIBLE_CHAMPION"}
            continue
        frame = matrices[symbol].reset_index(drop=True)
        x = frame[features].to_numpy(float)
        close = frame.official_close.to_numpy(float)
        cutoff = frame.cutoff_price.to_numpy(float)
        target = transform_target(config["target"], close, cutoff)
        dates = frame.trade_date.to_numpy()
        selected, records, inner, fits, caught = _search(
            procedure, x, target, close, cutoff, dates, config["calibration_inner_seeds"],
            config, symbol=symbol, outer_fold="CALIBRATION",
        )
        fit_count += fits
        ledger.extend(records)
        failures.extend(caught)
        if not inner.empty:
            inner_frames.append(inner)
        calibration[symbol] = selected
        if selected["outcome"] == "NONZERO_MODEL":
            fit_count += 1
            _, state = _fit_base(
                procedure, selected["setting"], x, target, x[-1:], cutoff[-1:],
                config["calibration_final_seed"], config,
            )
            calibrated_models[symbol] = {
                "procedure": procedure, "setting": selected["setting"],
                "lambda": selected["lambda"], **state,
            }
        else:
            calibration[symbol]["terminal_outcome"] = "NO_NONZERO_CALIBRATED_MODEL"
    # Rewrite ledgers if calibration added records.
    _write_jsonl(output_dir / "trial_ledger.jsonl", ledger)
    if inner_frames:
        inner_predictions = pd.concat(inner_frames, ignore_index=True).sort_values(
            ["symbol", "outer_fold", "procedure", "setting_id", "inner_fold", "trade_date"]
        )
        pq.write_table(pa.Table.from_pandas(inner_predictions, preserve_index=False),
                       output_dir / "inner_predictions.parquet")
    write_json(output_dir / "technical_failures.json", failures)
    write_json(output_dir / "calibration.json", calibration)
    joblib.dump(calibrated_models, output_dir / "calibrated_models.joblib", compress=3)

    expected_rows = 741
    coverage = {
        f"{symbol}/{procedure}": int(len(group))
        for (symbol, procedure), group in predictions.groupby(["symbol", "procedure"])
    }
    write_json(output_dir / "coverage.json", coverage)
    reproduction = {"requested": reproduction_reference is not None, "matches": None}
    if reproduction_reference is not None:
        compared = {
            "predictions": "predictions.parquet",
            "inner_predictions": "inner_predictions.parquet",
            "metrics": "metrics.json",
            "comparisons": "comparisons.json",
            "trial_ledger": "trial_ledger.jsonl",
            "selection_records": "selection_records.json",
            "calibration": "calibration.json",
            "uncertainty": "uncertainty.json",
        }
        for key, name in compared.items():
            reproduction[f"{key}_sha256_reference"] = sha256(reproduction_reference / name)
            reproduction[f"{key}_sha256_current"] = sha256(output_dir / name)
        reproduction["matches"] = all(
            reproduction[f"{key}_sha256_reference"] == reproduction[f"{key}_sha256_current"]
            for key in compared
        )

    gates = {
        "FEATURE_REGISTRY_PINNED_AND_ACCEPTED": _registry_gate(config["feature_registry"]),
        "ACCEPTED_INFORMATION_SET_PINNED": _registry_gate(config["accepted_information_set"]),
        "POPULATION_INVARIANT": context.digest == "b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477",
        "FEATURE_ROWS_AND_COLUMNS_EXACT": all(
            value["rows"] == 1119 and value["columns"] == features and value["finite"]
            for value in matrix_checks.values()
        ),
        "FULL_EQUALS_TRUNCATED": all(value["full_equals_truncated"] for value in pit_checks.values()),
        "FUTURE_BAR_PERTURBATION_INVARIANT": all(
            value["future_bar_perturbation_invariant"] for value in pit_checks.values()
        ),
        "SAME_DAY_LABEL_PERTURBATION_INVARIANT": all(
            not value["same_day_label_perturbation_violations"] for value in label_checks.values()
        ),
        "TARGET_ROUNDTRIP_EXACT": all(
            value["target_roundtrip_max_error"] < 1e-10 for value in matrix_checks.values()
        ),
        "INNER_FOLDS_AS_PLANNED": len(selections) == 16 and all(
            record["inner_validation_sizes"] in ([63, 63, 63], [125, 125, 125],
                                                  [187, 187, 186], [249, 248, 248])
            for record in selections
        ),
        "CALIBRATION_FOLDS_AS_PLANNED": all(
            value.get("inner_validation_sizes") == [310, 310, 310]
            for value in calibration.values()
            if value.get("outcome") != "NOT_RUN_NO_ELIGIBLE_CHAMPION"
        ),
        "OUTER_COVERAGE_741": all(value == expected_rows for value in coverage.values()),
        "PREDICTIONS_FINITE": bool(np.isfinite(predictions.predicted_close).all()),
        "M4_REFERENCE_PINNED": sha256(reference_path) == reference_cfg["predictions_sha256"],
        "M4_FINAL_TEST_WAS_LOCKED": json.loads(Path(reference_cfg["manifest"]).read_text())["final_test_status"] == "LOCKED_NOT_READ",
        "NO_TECHNICAL_FAILURES": not failures,
        "FIT_BUDGET_WITHIN_MAXIMUM": fit_count <= config["budget"]["fits_per_pass_maximum"],
        "NO_ROUNDING_CLIPPING_OR_IMPUTATION": (
            config["rounding"] == "none" and config["clipping"] == "none"
            and config["missing_policy"] == "fail_closed_no_imputation_no_population_change"
        ),
        "SEALED_ISOLATION": not any("sealed" in Path(path).parts for path in loaded_paths),
        "FINAL_TEST_LOCKED_NOT_READ": config["final_test"] == "LOCKED_NOT_READ",
        "REPRODUCTION_MATCHES_IF_REQUESTED": reproduction["matches"] is not False,
    }
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {
        "status": "PASS" if not failed else "FAIL", "gates": gates, "failed": failed,
        "fit_count": fit_count, "maximum_fit_count": config["budget"]["fits_per_pass_maximum"],
        "matrix_checks": matrix_checks, "pit_checks": pit_checks,
        "same_day_label_checks": label_checks, "loaded_paths": loaded_paths,
        "reproduction": reproduction,
    }
    write_json(output_dir / "verification.json", verification)
    registry = {
        "status": "AWAITING_OWNER_ACCEPTANCE" if not failed else "INVALID",
        "milestone": "M5-R", "revision": config["revision"],
        "provisional_research_entrants": list(PROCEDURES),
        "per_symbol_proposed_champion": champions,
        "calibration": {symbol: value["outcome"] for symbol, value in calibration.items()},
        "eligible_dates_sha256": context.digest, "final_test_status": "LOCKED_NOT_READ",
    }
    write_json(output_dir / "candidate_model_registry.json", registry)

    artifacts = [
        "predictions.parquet", "inner_predictions.parquet", "metrics.json", "comparisons.json",
        "trial_ledger.jsonl", "selection_records.json", "technical_failures.json",
        "calibration.json", "calibrated_models.joblib", "uncertainty.json", "coverage.json",
        "verification.json", "candidate_model_registry.json",
    ]
    manifest = {
        "status": verification["status"], "acceptance_status": registry["status"],
        "run_id": output_dir.name, "created_at": datetime.now(timezone.utc).isoformat(),
        "revision": config["revision"], "config": str(config_path),
        "config_sha256": sha256(config_path), "spec_sha256": sha256(Path(config["spec"])),
        "plan_sha256": sha256(Path(config["plan"])), "base_config_sha256": sha256(Path(config["base_config"])),
        "code_digests": code_digests(), "target": config["target"],
        "environment": {
            "python": platform.python_version(), "platform": platform.platform(),
            "numpy": np.__version__, "pandas": pd.__version__,
            "scikit_learn": sklearn.__version__, "pyarrow": pa.__version__,
        },
        "procedures": list(PROCEDURES), "fit_count": fit_count,
        "timing_seconds": round(clock.perf_counter() - started, 2),
        "eligible_dates_sha256": context.digest, "rows_per_cell": expected_rows,
        "artifact_sha256": {name: sha256(output_dir / name) for name in artifacts},
        "loaded_paths": loaded_paths, "failed_gates": failed,
        "proposed_champions": champions, "final_test_status": "LOCKED_NOT_READ",
    }
    write_json(output_dir / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M5 v5.2 verification failed: {failed}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reproduction-reference", type=Path)
    arguments = parser.parse_args()
    manifest = run(
        arguments.config, arguments.output_dir,
        reproduction_reference=arguments.reproduction_reference,
    )
    print(json.dumps({
        "status": manifest["status"], "run_id": manifest["run_id"],
        "proposed_champions": manifest["proposed_champions"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
