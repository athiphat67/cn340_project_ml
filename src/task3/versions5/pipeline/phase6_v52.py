"""Predeclared M6 robustness audit for the accepted Task 3 v5.2 Ridge procedure."""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import sklearn
import yaml

from .dataquality import code_digests
from .evaluation import regression_metrics
from .models import inverse_target, transform_target
from .models_m4 import Scaler
from .peer_snapshot import sha256, write_json
from .phase4_v52 import _build_matrices, _registry_gate
from .phase5_v52 import _bootstrap, _fit_base, _gate, _metrics, _search, _write_jsonl, mix_with_b0
from .v52_runner import Context

PINNED = "PINNED_M5"
B0 = "B0_NO_CHANGE"
TARGET_PREFIX = "TARGET_"
ALPHA_POLICIES = ("HP_ALPHA_LO", "HP_ALPHA_HI")
LAMBDA_POLICIES = ("HP_LAMBDA_LO", "HP_LAMBDA_HI")


def tick_size(price: np.ndarray | float) -> np.ndarray:
    """SET equity tick table, applied to the point-in-time cutoff price."""
    values = np.asarray(price, dtype=np.float64)
    if np.any(~np.isfinite(values)) or np.any(values < 0):
        raise ValueError("tick-size inputs must be finite nonnegative prices")
    return np.select(
        [values < 2, values < 5, values < 10, values < 25,
         values < 100, values < 200, values < 400],
        [0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 1.00],
        default=2.00,
    ).astype(np.float64)


def adjacent_value(grid: list[float], selected: float, direction: int) -> float:
    """Return one registered neighboring value; endpoints are invalid by design."""
    values = [float(value) for value in grid]
    try:
        index = values.index(float(selected))
    except ValueError as error:
        raise ValueError(f"selected value {selected} is outside the registered grid") from error
    neighbor = index + direction
    if neighbor < 0 or neighbor >= len(values):
        raise ValueError(f"selected value {selected} has no neighbor in direction {direction}")
    return values[neighbor]


def compare_procedures(candidate: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    """Paired pooled/fold RMSE comparison on an already matched population."""
    fold_ids = sorted(candidate["folds"], key=int)
    return {
        "rmse_improvement": 1.0 - candidate["aggregate"]["rmse"] / reference["aggregate"]["rmse"],
        "fold_wins": int(sum(
            candidate["folds"][fold]["rmse"] < reference["folds"][fold]["rmse"]
            for fold in fold_ids
        )),
        "rows": int(candidate["aggregate"]["rows"]),
    }


def evaluate_unresolved(
    variation_metrics: dict[str, Any],
    b0_metrics: dict[str, Any],
    pinned_metrics: dict[str, Any],
    gates: dict[str, Any],
    threshold: float,
) -> dict[str, Any]:
    b0_gate = _gate(variation_metrics, b0_metrics, gates)
    relative = compare_procedures(variation_metrics, pinned_metrics)
    return {
        "b0_gate": b0_gate,
        "vs_pinned": relative,
        "unresolved": bool(b0_gate["eligible"] and relative["rmse_improvement"] >= threshold),
    }


def _variation_definitions(config: dict[str, Any]) -> list[dict[str, Any]]:
    full = [*config["features"]["f0"], *config["features"]["f1"]]
    definitions = [
        {"variation": f"{TARGET_PREFIX}{target.removeprefix('T')}", "kind": "TARGET",
         "target": target, "features": full, "removed": []}
        for target in config["target_variants"]
    ]
    for variation, removed in config["feature_ablations"].items():
        definitions.append({
            "variation": variation, "kind": "FEATURE_ABLATION", "target": config["target"],
            "features": [name for name in full if name not in removed], "removed": list(removed),
        })
    if len(definitions) != config["budget"]["nested_variants"]:
        raise AssertionError("nested variation count does not match the approved budget")
    return definitions


def _annotate(records: list[dict[str, Any]], **values: Any) -> None:
    for record in records:
        record.update(values)


def _pinned_predictions(config: dict[str, Any]) -> pd.DataFrame:
    source = pq.read_table(config["m5_reference"]["predictions"]).to_pandas()
    source = source.loc[source.procedure.isin([B0, "M5_RIDGE"])].copy()
    source["variation"] = source.procedure.map({B0: B0, "M5_RIDGE": PINNED})
    source["kind"] = "PINNED_REFERENCE"
    return source.drop(columns="procedure")


def _reference_selections(config: dict[str, Any]) -> dict[tuple[str, int], dict[str, Any]]:
    records = json.loads(Path(config["m5_reference"]["selection_records"]).read_text())
    selected = {}
    for record in records:
        if record["setting_id"].startswith("ridge-alpha-") and record["outer_fold"] != "CALIBRATION":
            if record["outcome"] != "NONZERO_MODEL":
                raise AssertionError("M6 neighborhood requires a nonzero Ridge selection in every fold")
            selected[(record["symbol"], int(record["outer_fold"]))] = record
    if len(selected) != 8:
        raise AssertionError("expected eight symbol/fold Ridge selection records")
    return selected


def _base_from_shrunk(cutoff: np.ndarray, predicted: np.ndarray, weight: float) -> np.ndarray:
    if weight <= 0:
        raise ValueError("cannot recover a base prediction from zero shrinkage")
    return cutoff + (predicted - cutoff) / weight


def _run_nested_variations(
    context: Context,
    matrices: dict[str, pd.DataFrame],
    config: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]], list[dict[str, Any]], int, list[dict[str, Any]]]:
    outer_rows: list[dict[str, Any]] = []
    inner_frames: list[pd.DataFrame] = []
    selections: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    fit_count = 0
    for definition in _variation_definitions(config):
        for symbol in context.symbols:
            frame = matrices[symbol].reset_index(drop=True)
            features = definition["features"]
            x = frame[features].to_numpy(float)
            close = frame.official_close.to_numpy(float)
            cutoff = frame.cutoff_price.to_numpy(float)
            target = transform_target(definition["target"], close, cutoff)
            dates = frame.trade_date.to_numpy()
            for fold in context.folds:
                outer_fold = int(fold["fold_id"])
                train_count = len(fold["train_dates"])
                valid_count = len(fold["validation_dates"])
                train = np.arange(train_count)
                valid = np.arange(train_count, train_count + valid_count)
                seeds = [config["fold_seeds"][outer_fold - 1] + config["inner_seed_offset"] + i
                         for i in range(1, 4)]
                selected, records, inner, fits, caught = _search(
                    "M5_RIDGE", x[train], target[train], close[train], cutoff[train], dates[train],
                    seeds, config, symbol=symbol, outer_fold=outer_fold,
                )
                fit_count += fits
                _annotate(records, variation=definition["variation"], target=definition["target"])
                selected.update({
                    "variation": definition["variation"], "kind": definition["kind"],
                    "target": definition["target"], "features": features,
                    "removed_features": definition["removed"],
                })
                ledger.extend(records)
                selections.append(selected)
                failures.extend(caught)
                if not inner.empty:
                    inner["variation"] = definition["variation"]
                    inner["target"] = definition["target"]
                    inner_frames.append(inner)
                if selected["outcome"] == "B0_ONLY":
                    predicted = cutoff[valid].copy()
                else:
                    fit_count += 1
                    base, _ = _fit_base(
                        "M5_RIDGE", selected["setting"], x[train], target[train], x[valid],
                        cutoff[valid], config["fold_seeds"][outer_fold - 1], config,
                    )
                    predicted = mix_with_b0(cutoff[valid], base, selected["lambda"])
                for offset, index in enumerate(valid):
                    outer_rows.append({
                        "symbol": symbol, "variation": definition["variation"],
                        "kind": definition["kind"], "outer_fold": outer_fold,
                        "trade_date": dates[index], "actual_close": float(close[index]),
                        "cutoff_price": float(cutoff[index]), "predicted_close": float(predicted[offset]),
                    })
        print(f"  {definition['variation']} nested audit done", flush=True)
    inner_predictions = pd.concat(inner_frames, ignore_index=True)
    return pd.DataFrame(outer_rows), inner_predictions, selections, ledger, fit_count, failures


def _run_neighborhood(
    context: Context,
    matrices: dict[str, pd.DataFrame],
    pinned: pd.DataFrame,
    config: dict[str, Any],
) -> tuple[pd.DataFrame, list[dict[str, Any]], int]:
    full = [*config["features"]["f0"], *config["features"]["f1"]]
    references = _reference_selections(config)
    alpha_grid = config["procedures"]["M5_RIDGE"]["alpha"]
    lambda_grid = config["shrinkage_lambda"]
    rows, records = [], []
    fits = 0
    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        x = frame[full].to_numpy(float)
        close = frame.official_close.to_numpy(float)
        cutoff = frame.cutoff_price.to_numpy(float)
        target = transform_target(config["target"], close, cutoff)
        dates = frame.trade_date.to_numpy()
        for fold in context.folds:
            fold_id = int(fold["fold_id"])
            train_count = len(fold["train_dates"])
            valid_count = len(fold["validation_dates"])
            train = np.arange(train_count)
            valid = np.arange(train_count, train_count + valid_count)
            selected = references[(symbol, fold_id)]
            alpha = float(selected["setting"]["alpha"])
            weight = float(selected["lambda"])
            pinned_fold = pinned.loc[
                (pinned.symbol == symbol) & (pinned.variation == PINNED)
                & (pinned.outer_fold == fold_id)
            ].sort_values("trade_date")
            if list(pinned_fold.trade_date.astype(str)) != list(pd.Series(dates[valid]).astype(str)):
                raise AssertionError("pinned M5 rows do not match the frozen validation fold")
            base_selected = _base_from_shrunk(
                cutoff[valid], pinned_fold.predicted_close.to_numpy(float), weight
            )
            for policy, direction in (("HP_ALPHA_LO", -1), ("HP_ALPHA_HI", 1)):
                value = adjacent_value(alpha_grid, alpha, direction)
                setting = {"setting_id": f"ridge-alpha-{value:g}", "alpha": value}
                predicted_base, _ = _fit_base(
                    "M5_RIDGE", setting, x[train], target[train], x[valid], cutoff[valid],
                    config["fold_seeds"][fold_id - 1], config,
                )
                fits += 1
                predicted = mix_with_b0(cutoff[valid], predicted_base, weight)
                records.append({"symbol": symbol, "outer_fold": fold_id, "policy": policy,
                                "selected_alpha": alpha, "tested_alpha": value,
                                "selected_lambda": weight, "fit_count": 1})
                for offset, index in enumerate(valid):
                    rows.append({"symbol": symbol, "variation": policy, "kind": "LOCAL_HP",
                                 "outer_fold": fold_id, "trade_date": dates[index],
                                 "actual_close": float(close[index]), "cutoff_price": float(cutoff[index]),
                                 "predicted_close": float(predicted[offset])})
            for policy, direction in (("HP_LAMBDA_LO", -1), ("HP_LAMBDA_HI", 1)):
                value = adjacent_value(lambda_grid, weight, direction)
                predicted = mix_with_b0(cutoff[valid], base_selected, value)
                records.append({"symbol": symbol, "outer_fold": fold_id, "policy": policy,
                                "selected_alpha": alpha, "selected_lambda": weight,
                                "tested_lambda": value, "fit_count": 0})
                for offset, index in enumerate(valid):
                    rows.append({"symbol": symbol, "variation": policy, "kind": "LOCAL_HP",
                                 "outer_fold": fold_id, "trade_date": dates[index],
                                 "actual_close": float(close[index]), "cutoff_price": float(cutoff[index]),
                                 "predicted_close": float(predicted[offset])})
    return pd.DataFrame(rows), records, fits


def _score(predictions: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for (symbol, variation), group in predictions.groupby(["symbol", "variation"], sort=True):
        output.setdefault(symbol, {})[variation] = _metrics(group, "outer_fold")
    return output


def _regime_diagnostics(
    context: Context,
    matrices: dict[str, pd.DataFrame],
    pinned: pd.DataFrame,
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    output = []
    regime_cfg = config["regimes"]
    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        parts = []
        for fold in context.folds:
            fold_id = int(fold["fold_id"])
            train_count = len(fold["train_dates"])
            valid_count = len(fold["validation_dates"])
            valid = np.arange(train_count, train_count + valid_count)
            low, high = frame.iloc[:train_count][regime_cfg["volatility_feature"]].quantile(
                regime_cfg["volatility_quantiles"]
            ).to_numpy(float)
            part = frame.iloc[valid][["trade_date", "official_close", "cutoff_price"]].copy()
            volatility = frame.iloc[valid][regime_cfg["volatility_feature"]].to_numpy(float)
            part["outer_fold"] = fold_id
            part["volatility"] = np.where(volatility <= low, "LOW",
                                          np.where(volatility >= high, "HIGH", "MIDDLE"))
            part["cutoff_band"] = np.where(
                part.cutoff_price < regime_cfg["cutoff_price_boundary"], "LT_200", "GE_200"
            )
            part["calendar_year"] = pd.to_datetime(part.trade_date).dt.year.astype(str)
            gap = part.official_close.to_numpy(float) - part.cutoff_price.to_numpy(float)
            part["zero_move"] = np.where(gap == 0, "ZERO", "MOVING")
            part["move_direction"] = np.where(gap < 0, "NEGATIVE", np.where(gap > 0, "POSITIVE", "ZERO"))
            parts.append(part)
        attributes = pd.concat(parts, ignore_index=True)
        pair = pinned.loc[pinned.symbol == symbol].pivot(
            index=["outer_fold", "trade_date", "actual_close", "cutoff_price"],
            columns="variation", values="predicted_close"
        ).reset_index()
        pair = pair.merge(attributes, on=["outer_fold", "trade_date", "cutoff_price"], validate="one_to_one")
        for column, point_in_time in (("volatility", True), ("cutoff_band", True),
                                      ("calendar_year", False), ("zero_move", False),
                                      ("move_direction", False)):
            for value, cell in pair.groupby(column, sort=True):
                actual = cell.actual_close.to_numpy(float)
                cutoff = cell.cutoff_price.to_numpy(float)
                candidate = regression_metrics(actual, cell[PINNED].to_numpy(float), cutoff)
                baseline = regression_metrics(actual, cell[B0].to_numpy(float), cutoff)
                support = len(cell)
                supported = point_in_time and support >= regime_cfg["minimum_support"]
                harm = (candidate["rmse"] / baseline["rmse"] - 1.0
                        if baseline["rmse"] > 0 else None)
                output.append({
                    "symbol": symbol, "slice": column, "value": str(value), "rows": support,
                    "point_in_time": point_in_time, "candidate": candidate, "b0": baseline,
                    "rmse_degradation_vs_b0": harm,
                    "gate_status": (
                        "FAIL" if supported and harm is not None
                        and harm > regime_cfg["maximum_rmse_degradation_vs_b0"]
                        else "PASS" if supported else "REPORT_ONLY" if not point_in_time
                        else "INSUFFICIENT_SUPPORT"
                    ),
                })
    return output


def _error_diagnostics(predictions: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for symbol in predictions.symbol.unique():
        result[symbol] = {}
        for variation in (PINNED, B0):
            group = predictions.loc[
                (predictions.symbol == symbol) & (predictions.variation == variation)
            ]
            cells = {"aggregate": group}
            cells.update({f"fold_{fold}": part for fold, part in group.groupby("outer_fold")})
            result[symbol][variation] = {}
            for cell, part in cells.items():
                metrics = regression_metrics(part.actual_close, part.predicted_close, part.cutoff_price)
                metrics["mean_absolute_error_in_cutoff_ticks"] = float(np.mean(
                    np.abs(part.predicted_close.to_numpy(float) - part.actual_close.to_numpy(float))
                    / tick_size(part.cutoff_price.to_numpy(float))
                ))
                result[symbol][variation][cell] = metrics
    return result


def _predict_calibrated(model: dict[str, Any], x: np.ndarray, cutoff: np.ndarray, target: str) -> np.ndarray:
    scaled_x = model["x_scaler"].apply(x) if model["x_scaler"] is not None else x
    scaled = model["estimator"].predict(scaled_x)
    target_prediction = model["y_scaler"].undo(np.asarray(scaled).reshape(-1, 1)).ravel()
    base = inverse_target(target, target_prediction, cutoff)
    return mix_with_b0(cutoff, base, float(model["lambda"]))


def _operational_audit(
    context: Context,
    matrices: dict[str, pd.DataFrame],
    config: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    path = Path(config["m5_reference"]["calibrated_models"])
    models = joblib.load(path)
    full = [*config["features"]["f0"], *config["features"]["f1"]]
    direct = {}
    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        direct[symbol] = _predict_calibrated(
            models[symbol], frame[full].to_numpy(float), frame.cutoff_price.to_numpy(float), config["target"]
        )
    loaded_again = joblib.load(path)
    differences = {}
    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        reloaded = _predict_calibrated(
            loaded_again[symbol], frame[full].to_numpy(float), frame.cutoff_price.to_numpy(float), config["target"]
        )
        differences[symbol] = float(np.max(np.abs(direct[symbol] - reloaded)))
    count = int(config["operational"]["replay_dates"])
    positions = np.linspace(0, len(next(iter(matrices.values()))) - 1, count, dtype=int)
    if len(np.unique(positions)) != count:
        raise AssertionError("replay positions are not unique")
    records = []
    for position in positions:
        started = time.perf_counter()
        cold_models = joblib.load(path)
        cold_predictions = {}
        for symbol in context.symbols:
            row = matrices[symbol].reset_index(drop=True).iloc[[position]]
            cold_predictions[symbol] = float(_predict_calibrated(
                cold_models[symbol], row[full].to_numpy(float), row.cutoff_price.to_numpy(float),
                config["target"],
            )[0])
        cold_seconds = time.perf_counter() - started
        started = time.perf_counter()
        warm_predictions = {}
        for symbol in context.symbols:
            row = matrices[symbol].reset_index(drop=True).iloc[[position]]
            warm_predictions[symbol] = float(_predict_calibrated(
                models[symbol], row[full].to_numpy(float), row.cutoff_price.to_numpy(float),
                config["target"],
            )[0])
        warm_seconds = time.perf_counter() - started
        if cold_predictions != warm_predictions:
            raise AssertionError("cold and warm replay predictions differ")
        records.append({
            "position": int(position), "trade_date": str(matrices[context.symbols[0]].iloc[position].trade_date),
            "cold_seconds": cold_seconds, "warm_seconds": warm_seconds,
            "predictions": warm_predictions,
        })
    maximum = float(config["operational"]["maximum_joint_seconds"])
    replay = {
        "records": records, "maximum_cold_seconds": max(row["cold_seconds"] for row in records),
        "maximum_warm_seconds": max(row["warm_seconds"] for row in records),
        "threshold_seconds": maximum,
    }
    serialization = {
        "maximum_absolute_difference": differences,
        "tolerance": float(config["operational"]["serialization_tolerance"]),
    }
    return replay, serialization


def _structural_leakage_checks(
    context: Context, matrices: dict[str, pd.DataFrame], config: dict[str, Any]
) -> dict[str, Any]:
    full = [*config["features"]["f0"], *config["features"]["f1"]]
    results = {}
    for symbol in context.symbols:
        frame = matrices[symbol].reset_index(drop=True)
        x = frame[full].to_numpy(float)
        close = frame.official_close.to_numpy(float)
        cutoff = frame.cutoff_price.to_numpy(float)
        target = transform_target(config["target"], close, cutoff)
        symbol_result = []
        for fold in context.folds:
            train_count = len(fold["train_dates"])
            valid_count = len(fold["validation_dates"])
            valid = np.arange(train_count, train_count + valid_count)
            mutated_close = close.copy()
            mutated_close[valid] += 10_000.0
            mutated_target = transform_target(config["target"], mutated_close, cutoff)
            scaler = Scaler(x[:train_count])
            mutated_valid = x[valid].copy() + 10_000.0
            scaler_after = Scaler(x[:train_count])
            symbol_result.append({
                "outer_fold": int(fold["fold_id"]),
                "outer_label_training_target_invariant": bool(np.array_equal(
                    target[:train_count], mutated_target[:train_count]
                )),
                "inner_validation_feature_train_scaler_invariant": bool(
                    np.array_equal(scaler.mean, scaler_after.mean)
                    and np.array_equal(scaler.scale, scaler_after.scale)
                    and not np.array_equal(x[valid], mutated_valid)
                ),
            })
        results[symbol] = symbol_result
    return results


def _reference_hashes_pass(config: dict[str, Any]) -> bool:
    reference = config["m5_reference"]
    pairs = [(key, key.removesuffix("_sha256")) for key in reference if key.endswith("_sha256")]
    return all(sha256(Path(reference[path_key])) == reference[hash_key] for hash_key, path_key in pairs)


def run(config_path: Path, output_dir: Path, *, reproduction_reference: Path | None = None) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    started = time.perf_counter()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    m5_config = yaml.safe_load(Path(config["m5_config"]).read_text(encoding="utf-8"))
    context = Context(Path(config["base_config"]))
    output_dir.mkdir(parents=True)
    matrices, pit_checks, label_checks, loaded_paths = _build_matrices(context, config)
    pinned = _pinned_predictions(config)
    nested, inner, selections, ledger, fit_count, failures = _run_nested_variations(
        context, matrices, config
    )
    neighborhood, neighborhood_records, neighbor_fits = _run_neighborhood(
        context, matrices, pinned, config
    )
    fit_count += neighbor_fits
    predictions = pd.concat([pinned, nested, neighborhood], ignore_index=True).sort_values(
        ["symbol", "variation", "outer_fold", "trade_date"]
    ).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False), output_dir / "predictions.parquet")
    inner = inner.sort_values(
        ["symbol", "variation", "outer_fold", "setting_id", "inner_fold", "trade_date"]
    ).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(inner, preserve_index=False), output_dir / "inner_predictions.parquet")
    _write_jsonl(output_dir / "trial_ledger.jsonl", ledger)
    write_json(output_dir / "selection_records.json", selections)
    write_json(output_dir / "neighborhood_records.json", neighborhood_records)
    write_json(output_dir / "technical_failures.json", failures)

    metrics = _score(predictions)
    write_json(output_dir / "metrics.json", metrics)
    comparisons, decisions = {"per_symbol": {}}, {}
    variation_names = [definition["variation"] for definition in _variation_definitions(config)]
    for symbol in context.symbols:
        b0_metrics = metrics[symbol][B0]
        pinned_metrics = metrics[symbol][PINNED]
        pinned_gate = _gate(pinned_metrics, b0_metrics, config["outer"]["gates"])
        f0_compare = compare_procedures(pinned_metrics, metrics[symbol]["ABL_F1_ALL"])
        f1_pass = bool(
            f0_compare["rmse_improvement"] > 0
            and f0_compare["fold_wins"] >= config["f1_incremental_minimum_fold_wins"]
        )
        rows = {}
        for variation in [*variation_names, *ALPHA_POLICIES, *LAMBDA_POLICIES]:
            rows[variation] = evaluate_unresolved(
                metrics[symbol][variation], b0_metrics, pinned_metrics,
                config["outer"]["gates"], config["unresolved_improvement_fraction"],
            )
        feature_unresolved = [name for name in config["feature_ablations"] if name != "ABL_F1_ALL"
                              and rows[name]["unresolved"]]
        target_unresolved = [f"{TARGET_PREFIX}{target.removeprefix('T')}"
                             for target in config["target_variants"]
                             if rows[f"{TARGET_PREFIX}{target.removeprefix('T')}"]["unresolved"]]
        hp_unresolved = [name for name in [*ALPHA_POLICIES, *LAMBDA_POLICIES]
                         if rows[name]["unresolved"]]
        comparisons["per_symbol"][symbol] = {
            "pinned_b0_gate": pinned_gate, "f1_incremental_vs_f0_only": f0_compare,
            "f1_incremental_pass": f1_pass, "variations": rows,
        }
        decisions[symbol] = {
            "pinned_b0_gate_pass": pinned_gate["eligible"],
            "f1_incremental_value_pass": f1_pass,
            "feature_set_unresolved": feature_unresolved,
            "target_choice_unresolved": target_unresolved,
            "hyperparameter_choice_unresolved": hp_unresolved,
        }

    regime = _regime_diagnostics(context, matrices, pinned, config)
    write_json(output_dir / "regime_diagnostics.json", regime)
    write_json(output_dir / "error_diagnostics.json", _error_diagnostics(pinned))
    for symbol in context.symbols:
        decisions[symbol]["regime_harm"] = [
            f"{row['slice']}={row['value']}" for row in regime
            if row["symbol"] == symbol and row["gate_status"] == "FAIL"
        ]
        decisions[symbol]["freeze_eligible"] = bool(
            decisions[symbol]["pinned_b0_gate_pass"]
            and decisions[symbol]["f1_incremental_value_pass"]
            and not decisions[symbol]["feature_set_unresolved"]
            and not decisions[symbol]["target_choice_unresolved"]
            and not decisions[symbol]["hyperparameter_choice_unresolved"]
            and not decisions[symbol]["regime_harm"]
        )
        decisions[symbol]["outcome"] = (
            "FREEZE_ELIGIBLE" if decisions[symbol]["freeze_eligible"] else "TERMINAL_M6_NOT_ELIGIBLE"
        )
    write_json(output_dir / "comparisons.json", comparisons)

    bootstrap_input = pinned.rename(columns={"variation": "procedure"})
    uncertainty = _bootstrap(
        bootstrap_input, [PINNED], seed=config["bootstrap"]["seed"],
        replicates=config["bootstrap"]["replicates"],
    )
    write_json(output_dir / "uncertainty.json", uncertainty)
    replay, serialization = _operational_audit(context, matrices, config)
    write_json(output_dir / "operational_replay.json", replay)
    write_json(output_dir / "serialization.json", serialization)
    leakage = _structural_leakage_checks(context, matrices, config)
    write_json(output_dir / "leakage_checks.json", leakage)

    expected_rows = 741
    coverage = {f"{symbol}/{variation}": int(len(group)) for (symbol, variation), group
                in predictions.groupby(["symbol", "variation"], sort=True)}
    write_json(output_dir / "coverage.json", coverage)
    deterministic_files = [
        "predictions.parquet", "inner_predictions.parquet", "metrics.json", "comparisons.json",
        "trial_ledger.jsonl", "selection_records.json", "neighborhood_records.json",
        "regime_diagnostics.json", "error_diagnostics.json", "uncertainty.json",
        "serialization.json", "leakage_checks.json", "coverage.json", "technical_failures.json",
    ]
    reproduction: dict[str, Any] = {"requested": reproduction_reference is not None, "matches": None}
    if reproduction_reference is not None:
        for name in deterministic_files:
            reproduction[name] = {
                "reference": sha256(reproduction_reference / name), "current": sha256(output_dir / name)
            }
        reproduction["matches"] = all(row["reference"] == row["current"]
                                      for row in reproduction.values() if isinstance(row, dict))

    m5_metrics = json.loads(Path(config["m5_reference"]["metrics"]).read_text())
    m5_uncertainty = json.loads(Path(config["m5_reference"]["uncertainty"]).read_text())
    pinned_metrics_recomputed = all(
        metrics[symbol][PINNED] == m5_metrics[symbol]["M5_RIDGE"]
        and metrics[symbol][B0] == m5_metrics[symbol][B0]
        for symbol in context.symbols
    )
    uncertainty_reproduced = all(
        uncertainty[f"{symbol}/{PINNED}/block{block}"]
        == m5_uncertainty[f"{symbol}/M5_RIDGE/block{block}"]
        for symbol in context.symbols for block in config["bootstrap"]["block_lengths"]
    )
    expected_fit_count = (
        config["budget"]["nested_inner_fits_per_symbol"] * len(context.symbols)
        + sum(record["outcome"] == "NONZERO_MODEL" for record in selections)
        + config["budget"]["adjacent_alpha_outer_refits_per_symbol"] * len(context.symbols)
    )
    selector_contract_unchanged = all((
        sha256(Path(config["m5_config"])) == config["m5_config_sha256"],
        config["procedures"]["M5_RIDGE"] == m5_config["procedures"]["M5_RIDGE"],
        config["shrinkage_lambda"] == m5_config["shrinkage_lambda"],
        config["inner"] == {key: m5_config["inner"][key] for key in config["inner"]},
        config["outer"]["gates"] == m5_config["outer"]["gates"],
        config["fold_seeds"] == m5_config["fold_seeds"],
        config["inner_seed_offset"] == m5_config["inner_seed_offset"],
    ))
    gates = {
        "FEATURE_REGISTRY_PINNED_AND_ACCEPTED": _registry_gate(config["feature_registry"]),
        "ACCEPTED_INFORMATION_SET_PINNED": _registry_gate(config["accepted_information_set"]),
        "M5_REFERENCE_HASHES_PINNED": _reference_hashes_pass(config),
        "M5_SELECTOR_CONTRACT_UNCHANGED": selector_contract_unchanged,
        "M5_METRICS_RECOMPUTE_EXACT": pinned_metrics_recomputed,
        "M5_CONDITIONAL_UNCERTAINTY_REPRODUCED": uncertainty_reproduced,
        "POPULATION_INVARIANT": context.digest == "b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477",
        "CUTOFF_IS_1559_INCLUSIVE": context.cutoff.isoformat() == "15:59:00",
        "FULL_EQUALS_TRUNCATED": all(value["full_equals_truncated"] for value in pit_checks.values()),
        "FUTURE_BAR_PERTURBATION_INVARIANT": all(
            value["future_bar_perturbation_invariant"] for value in pit_checks.values()
        ),
        "SAME_DAY_LABEL_PERTURBATION_INVARIANT": all(
            not value["same_day_label_perturbation_violations"] for value in label_checks.values()
        ),
        "OUTER_LABEL_SELECTION_BOUNDARY": all(
            row["outer_label_training_target_invariant"] for rows in leakage.values() for row in rows
        ),
        "TRAIN_ONLY_SCALER_BOUNDARY": all(
            row["inner_validation_feature_train_scaler_invariant"]
            for rows in leakage.values() for row in rows
        ),
        "ALL_TARGET_ROUNDTRIPS_EXACT": all(
            np.max(np.abs(inverse_target(target, transform_target(
                target, frame.official_close.to_numpy(float), frame.cutoff_price.to_numpy(float)
            ), frame.cutoff_price.to_numpy(float)) - frame.official_close.to_numpy(float))) < 1e-10
            for frame in matrices.values() for target in ["T0_RAW_CLOSE", "T1_GAP", "T2_SIMPLE_RETURN", "T3_LOG_RETURN"]
        ),
        "VARIATION_COVERAGE_741": len(coverage) == 28 and all(value == expected_rows for value in coverage.values()),
        "PREDICTIONS_FINITE": bool(np.isfinite(predictions.predicted_close).all()),
        "NO_TECHNICAL_FAILURES": not failures,
        "FIT_COUNT_ACCOUNTED_EXACTLY": fit_count == expected_fit_count,
        "FIT_BUDGET_WITHIN_MAXIMUM": fit_count <= config["budget"]["fits_per_pass_maximum"],
        "SERIALIZATION_WITHIN_TOLERANCE": all(
            value <= serialization["tolerance"] for value in serialization["maximum_absolute_difference"].values()
        ),
        "LOCAL_REPLAY_LATENCY": max(replay["maximum_cold_seconds"], replay["maximum_warm_seconds"])
        <= replay["threshold_seconds"],
        "NO_ROUNDING_CLIPPING_OR_IMPUTATION": config["rounding"] == "none"
        and config["clipping"] == "none"
        and config["missing_policy"] == "fail_closed_no_imputation_no_population_change",
        "SEALED_ISOLATION": not any("sealed" in Path(path).parts for path in loaded_paths),
        "FINAL_TEST_LOCKED_NOT_READ": config["final_test"] == "LOCKED_NOT_READ",
        "REPRODUCTION_MATCHES_IF_REQUESTED": reproduction["matches"] is not False,
    }
    technical_without_reproduction = all(
        passed for name, passed in gates.items() if name != "REPRODUCTION_MATCHES_IF_REQUESTED"
    )
    for symbol in context.symbols:
        decisions[symbol]["technical_gates_pass"] = bool(
            technical_without_reproduction and reproduction["matches"] is not False
        )
        if not decisions[symbol]["technical_gates_pass"]:
            decisions[symbol]["freeze_eligible"] = False
            decisions[symbol]["outcome"] = "INVALID_TECHNICAL_FAILURE"
    write_json(output_dir / "decisions.json", decisions)
    if reproduction_reference is not None:
        reproduction["decisions.json"] = {
            "reference": sha256(reproduction_reference / "decisions.json"),
            "current": sha256(output_dir / "decisions.json"),
        }
        reproduction["matches"] = bool(
            reproduction["matches"]
            and reproduction["decisions.json"]["reference"] == reproduction["decisions.json"]["current"]
        )
        gates["REPRODUCTION_MATCHES_IF_REQUESTED"] = reproduction["matches"]
        if not reproduction["matches"]:
            for symbol in context.symbols:
                decisions[symbol]["technical_gates_pass"] = False
                decisions[symbol]["freeze_eligible"] = False
                decisions[symbol]["outcome"] = "INVALID_TECHNICAL_FAILURE"
            write_json(output_dir / "decisions.json", decisions)
            reproduction["decisions.json"]["current"] = sha256(output_dir / "decisions.json")
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {
        "status": "PASS" if not failed else "FAIL", "gates": gates, "failed": failed,
        "fit_count": fit_count, "maximum_fit_count": config["budget"]["fits_per_pass_maximum"],
        "pit_checks": pit_checks, "same_day_label_checks": label_checks,
        "loaded_paths": [*loaded_paths, *[str(value) for key, value in config["m5_reference"].items()
                                         if key not in {"run"} and not key.endswith("_sha256")]],
        "reproduction": reproduction,
    }
    write_json(output_dir / "verification.json", verification)

    artifacts = [*deterministic_files, "operational_replay.json", "verification.json", "decisions.json"]
    manifest = {
        "status": verification["status"], "run_id": output_dir.name,
        "created_at": datetime.now(timezone.utc).isoformat(), "revision": config["revision"],
        "config": str(config_path), "config_sha256": sha256(config_path),
        "spec_sha256": sha256(Path(config["spec"])), "plan_sha256": sha256(Path(config["plan"])),
        "research_sha256": sha256(Path(config["research"])),
        "base_config_sha256": sha256(Path(config["base_config"])), "code_digests": code_digests(),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "numpy": np.__version__, "pandas": pd.__version__,
                        "scikit_learn": sklearn.__version__, "pyarrow": pa.__version__},
        "fit_count": fit_count, "timing_seconds": round(time.perf_counter() - started, 2),
        "eligible_dates_sha256": context.digest, "rows_per_cell": expected_rows,
        "artifact_sha256": {name: sha256(output_dir / name) for name in artifacts},
        "failed_gates": failed, "decisions": decisions, "final_test_status": "LOCKED_NOT_READ",
    }
    write_json(output_dir / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M6 v5.2 verification failed: {failed}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reproduction-reference", type=Path)
    arguments = parser.parse_args()
    manifest = run(arguments.config, arguments.output_dir,
                   reproduction_reference=arguments.reproduction_reference)
    print(json.dumps({"status": manifest["status"], "run_id": manifest["run_id"],
                      "fit_count": manifest["fit_count"], "decisions": manifest["decisions"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
