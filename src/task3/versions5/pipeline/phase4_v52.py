"""Run the approved Task 3 v5.2 M4 model comparison (Track A + Track B)."""

from __future__ import annotations

import argparse
import json
import time as clock
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch
import yaml

from .dataquality import code_digests
from .evaluation import regression_metrics
from .features_m3 import FAMILY_FEATURES, build_m3_feature_families
from .features_v52 import FEATURE_NAMES_V52
from .models import (
    OrdinaryLeastSquares,
    inverse_target,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)
from .models_m4 import (
    RAW_FEATURE_CANDIDATES,
    Scaler,
    SupportFailure,
    fit_predict_track_a,
    fit_predict_track_b,
    receptive_field,
)
from .peer_snapshot import sha256, write_json
from .phase2_v52 import _fit
from .snapshot import load_development_table
from .v52_runner import Context

REFERENCE_MODELS = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0", "ANCHOR_A0_RIDGE", "ANCHOR_A1_EXTRATREES")
ANCHOR_SOURCE = {"ANCHOR_A0_RIDGE": "A0_RIDGE", "ANCHOR_A1_EXTRATREES": "A1_EXTRATREES"}


# ---------------------------------------------------------------- feature build


def _build_matrices(context: Context, config: dict) -> tuple[dict[str, pd.DataFrame], dict, dict, list[str]]:
    """The frozen 11-column M4 input plus the point-in-time evidence for it."""
    root = Path(context.config["data"]["snapshot_root"]) / "development"
    daily_path = root / "official_daily.parquet"
    daily = load_development_table(daily_path).to_pandas()
    loaded = [str(daily_path)]
    matrices, pit_checks, label_checks = {}, {}, {}
    cutoff_seconds = context.cutoff.hour * 3600 + context.cutoff.minute * 60 + context.cutoff.second
    family = "F1_MOMENTUM_REVERSAL"

    for symbol in context.symbols:
        intraday_path = root / f"intraday_{symbol}.parquet"
        intraday = load_development_table(intraday_path).to_pandas()
        loaded.append(str(intraday_path))
        block = build_m3_feature_families(
            intraday, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )[family]

        ends = pd.to_datetime(intraday["bar_end"])
        seconds = ends.dt.hour * 3600 + ends.dt.minute * 60 + ends.dt.second
        truncated = build_m3_feature_families(
            intraday.loc[seconds <= cutoff_seconds].copy(),
            daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates,
        )[family]
        poisoned_source = intraday.copy()
        future = seconds > cutoff_seconds
        for column in ("open", "high", "low", "close", "tick_volume", "volume"):
            poisoned_source.loc[future, column] = poisoned_source.loc[future, column].astype(float) * 1000.0
        poisoned = build_m3_feature_families(
            poisoned_source, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )[family]
        equal = lambda left, right: bool(
            list(left.columns) == list(right.columns)
            and np.array_equal(left.to_numpy(float), right.to_numpy(float), equal_nan=True)
        )
        pit_checks[symbol] = {
            "full_equals_truncated": equal(block, truncated),
            "future_bar_perturbation_invariant": equal(block, poisoned),
        }

        probes = [context.dates[index] for index in np.linspace(0, len(context.dates) - 1, 5, dtype=int)]
        violations = []
        for probe in probes:
            poisoned_daily = daily.copy()
            mask = (poisoned_daily["symbol"] == symbol) & (poisoned_daily["trade_date"] == probe)
            poisoned_daily.loc[mask, "close"] = poisoned_daily.loc[mask, "close"].astype(float) * 1.5
            candidate = build_m3_feature_families(
                intraday, poisoned_daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
            )[family]
            position = context.dates.index(probe)
            if not np.array_equal(
                block.iloc[position].to_numpy(float),
                candidate.iloc[position].to_numpy(float),
                equal_nan=True,
            ):
                violations.append(probe.isoformat())
        label_checks[symbol] = {
            "probed_dates": [probe.isoformat() for probe in probes],
            "same_day_label_perturbation_violations": violations,
        }

        own = context.datasets[symbol].reset_index(drop=True)
        matrix = pd.concat([own[FEATURE_NAMES_V52], block.reset_index(drop=True)], axis=1)
        matrices[symbol] = pd.concat(
            [own[["trade_date", "cutoff_price", "official_close"]], matrix], axis=1
        )
    return matrices, pit_checks, label_checks, loaded


# ---------------------------------------------------------------- fitting


def _reference_predictions(
    model: str, x: np.ndarray, x_f0: np.ndarray, train: np.ndarray, valid: np.ndarray,
    closes: np.ndarray, cutoff: np.ndarray, target: str, seed: int,
) -> np.ndarray:
    y_train = transform_target(target, closes[train], cutoff[train])
    if model == "B0_NO_CHANGE":
        return no_change_prediction(cutoff[valid])
    if model == "B1_TRAIN_MEAN":
        return predict_training_mean(target, y_train, cutoff_prices=cutoff[valid])
    if model == "B2_OLS_F0":
        estimator = OrdinaryLeastSquares().fit(x_f0[train], y_train)
        return inverse_target(target, estimator.predict(x_f0[valid]), cutoff[valid])
    return _fit(ANCHOR_SOURCE[model], x[train], y_train, x[valid], cutoff[valid], target, seed)


def _windows(scaled: np.ndarray, context_sessions: int) -> np.ndarray:
    """windows[i] is rows i-context+1..i, so window i ends on session i."""
    strides = np.lib.stride_tricks.sliding_window_view(scaled, context_sessions, axis=0)
    return np.ascontiguousarray(strides.transpose(0, 2, 1))


# ---------------------------------------------------------------- scoring


def score(predictions: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for (symbol, model), group in predictions.groupby(["symbol", "model"], sort=False):
        output.setdefault(symbol, {})[model] = {
            "aggregate": regression_metrics(group.actual_close, group.predicted_close, group.cutoff_price),
            "folds": {
                str(fold): regression_metrics(part.actual_close, part.predicted_close, part.cutoff_price)
                for fold, part in group.groupby("fold_id", sort=True)
            },
        }
    return output


def _gate_row(candidate: dict, baseline: dict, rules: dict) -> dict[str, Any]:
    pooled = candidate["aggregate"]["rmse"]
    b0_pooled = baseline["aggregate"]["rmse"]
    folds = sorted(candidate["folds"])
    wins = sum(candidate["folds"][f]["rmse"] < baseline["folds"][f]["rmse"] for f in folds)
    worst = max(candidate["folds"][f]["rmse"] / baseline["folds"][f]["rmse"] - 1.0 for f in folds)
    mae_degradation = candidate["aggregate"]["mae"] / baseline["aggregate"]["mae"] - 1.0
    checks = {
        "pooled_rmse_below_b0": bool(pooled < b0_pooled),
        "fold_wins": int(wins),
        "meets_minimum_fold_wins": bool(wins >= rules["minimum_fold_wins_vs_b0"]),
        "worst_fold_degradation": round(float(worst), 6),
        "within_fold_degradation_limit": bool(worst <= rules["maximum_single_fold_rmse_degradation"]),
        "pooled_mae_degradation": round(float(mae_degradation), 6),
        "within_mae_limit": bool(mae_degradation <= rules["maximum_pooled_mae_degradation"]),
    }
    checks["pooled_rmse"] = float(pooled)
    checks["rmse_improvement_vs_b0"] = round(1.0 - pooled / b0_pooled, 6)
    return checks


def select(metrics: dict[str, Any], candidates: list[str], config: dict) -> dict[str, Any]:
    selection = config["selection"]
    rules = selection["gates"]
    baseline = metrics["B0_NO_CHANGE"]
    order = {name: index for index, name in enumerate(selection["simplicity_order"])}
    families = selection["families"]
    extra = selection["sequence_extra_gate"]

    rows: dict[str, Any] = {}
    for name in candidates:
        row = _gate_row(metrics[name], baseline, rules)
        row["eligible"] = bool(
            row["pooled_rmse_below_b0"]
            and row["meets_minimum_fold_wins"]
            and row["within_fold_degradation_limit"]
            and row["within_mae_limit"]
        )
        if name in extra["applies_to"]:
            comparator = metrics[extra["must_beat"]]["aggregate"]["rmse"]
            row["beats_matched_history_comparator"] = bool(row["pooled_rmse"] < comparator)
            row["matched_comparator_rmse"] = float(comparator)
            if not row["beats_matched_history_comparator"]:
                row["eligible"] = False
                row["ineligible_reason"] = "sequence architecture benefit not demonstrated"
        rows[name] = row

    eligible = [name for name in candidates if rows[name]["eligible"]]
    decision: dict[str, Any] = {
        "per_candidate": rows,
        "eligible": eligible,
        "raw_rmse_order": sorted(candidates, key=lambda name: rows[name]["pooled_rmse"]),
        "finalists": [],
    }
    if not eligible:
        decision["reason"] = "no candidate satisfied all four B0 gates; no automatic advance to M5"
        return decision

    def pick(pool: list[str]) -> str:
        best = min(rows[name]["pooled_rmse"] for name in pool)
        band = [n for n in pool if rows[n]["pooled_rmse"] <= best + selection["tie_tolerance_fraction_of_rmin"] * best]
        return min(band, key=lambda name: order[name])

    r_min = min(rows[name]["pooled_rmse"] for name in eligible)
    first = pick(eligible)
    decision["r_min"] = float(r_min)
    decision["finalists"].append({"candidate": first, "family": families[first], "rank": 1,
                                  "pooled_rmse": rows[first]["pooled_rmse"]})
    remaining = [
        name for name in eligible
        if name != first
        and families[name] != families[first]
        and rows[name]["pooled_rmse"] <= selection["second_finalist_maximum_rmse_ratio"] * r_min
    ]
    if remaining:
        second = pick(remaining)
        decision["finalists"].append({"candidate": second, "family": families[second], "rank": 2,
                                      "pooled_rmse": rows[second]["pooled_rmse"]})
    else:
        decision["second_finalist_reason"] = (
            "no eligible candidate of a different family is within 1.01 * r_min"
        )
    return decision


# ---------------------------------------------------------------- runner


def run(config_path: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    started = clock.perf_counter()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    context = Context(Path(config["base_config"]))
    output_dir.mkdir(parents=True)

    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)

    target = config["target"]
    settings = config["settings"]
    seeds = config["fold_seeds"]
    context_sessions = config["track_b"]["context_sessions"]
    track_a = list(config["track_a"]["candidates"]) if config["track_a"]["enabled"] else []
    track_b = list(config["track_b"]["candidates"]) if config["track_b"]["enabled"] else []
    candidates = track_a + track_b
    track_of = {name: "A" for name in track_a} | {name: "B" for name in track_b}

    matrices, pit_checks, label_checks, loaded_paths = _build_matrices(context, config)
    feature_names = [*config["features"]["f0"], *config["features"]["f1"]]

    rows: list[dict[str, Any]] = []
    evidence: dict[str, Any] = {}
    support_failures: dict[str, Any] = {}
    matrix_checks: dict[str, Any] = {}
    scaler_checks: dict[str, Any] = {}
    window_checks: dict[str, Any] = {}
    roundtrip_checks: dict[str, Any] = {}

    for symbol in context.symbols:
        frame = matrices[symbol]
        matrix = frame[feature_names]
        matrix_checks[symbol] = {
            "rows": int(len(matrix)),
            "columns": list(matrix.columns),
            "finite": bool(np.isfinite(matrix.to_numpy(float)).all()),
        }
        x = matrix.to_numpy(float)
        x_f0 = frame[config["features"]["f0"]].to_numpy(float)
        closes = frame["official_close"].to_numpy(float)
        cutoff = frame["cutoff_price"].to_numpy(float)
        keys = frame["trade_date"].astype(str)
        raw_target = transform_target(target, closes, cutoff)
        roundtrip_checks[symbol] = float(
            np.max(np.abs(inverse_target(target, raw_target, cutoff) - closes))
        )
        zero_move = (closes != cutoff).astype(np.float64)

        for fold in context.folds:
            fold_id = fold["fold_id"]
            seed = seeds[fold_id - 1]
            train = keys.isin(fold["train_dates"]).to_numpy()
            valid = keys.isin(fold["validation_dates"]).to_numpy()
            train_index = np.flatnonzero(train)
            valid_index = np.flatnonzero(valid)
            dates = frame["trade_date"].to_numpy()

            def emit(model: str, predicted: np.ndarray, positions: np.ndarray) -> None:
                for offset, index in enumerate(positions):
                    rows.append({
                        "track": track_of.get(model, "REFERENCE"),
                        "symbol": symbol,
                        "model": model,
                        "fold_id": fold_id,
                        "trade_date": dates[index],
                        "actual_close": float(closes[index]),
                        "cutoff_price": float(cutoff[index]),
                        "predicted_close": float(predicted[offset]),
                    })

            for model in REFERENCE_MODELS:
                emit(model, _reference_predictions(
                    model, x, x_f0, train, valid, closes, cutoff, target, seed), valid_index)

            for name in track_a:
                begin = clock.perf_counter()
                try:
                    log_return, cell = fit_predict_track_a(
                        name,
                        x_train=x[train], x_valid=x[valid],
                        y_train=raw_target[train], z_train=zero_move[train],
                        seed=seed, settings=settings,
                    )
                except SupportFailure as failure:
                    support_failures[f"{symbol}/{name}/fold{fold_id}"] = failure.evidence
                    continue
                emit(name, inverse_target(target, log_return, cutoff[valid]), valid_index)
                cell["fit_seconds"] = round(clock.perf_counter() - begin, 4)
                evidence[f"{symbol}/{name}/fold{fold_id}"] = cell

            if not track_b:
                continue
            scaler = Scaler(x[train])          # distinct training context rows, used once
            scaled = scaler.apply(x)
            windows = _windows(scaled, context_sessions)
            endpoint_index = np.arange(context_sessions - 1, len(x))
            position_of = {index: offset for offset, index in enumerate(endpoint_index)}
            train_endpoints = [i for i in train_index if i in position_of]
            valid_endpoints = [i for i in valid_index if i in position_of]
            window_checks[f"{symbol}/fold{fold_id}"] = {
                "training_endpoints": len(train_endpoints),
                "validation_endpoints": len(valid_endpoints),
                "all_validation_rows_have_full_context": len(valid_endpoints) == len(valid_index),
                "last_window_row_is_endpoint": bool(
                    np.allclose(windows[position_of[valid_endpoints[0]]][-1], scaled[valid_endpoints[0]])
                ),
                "context_never_after_endpoint": bool(min(train_endpoints) >= context_sessions - 1),
                "max_training_context_index": int(max(train_endpoints)),
                "training_rows_available": int(train.sum()),
            }
            poisoned = x.copy()
            poisoned[valid] = poisoned[valid] * 3.0 + 7.0
            scaler_checks[f"{symbol}/fold{fold_id}"] = {
                "train_only_x_scaler": bool(
                    np.allclose(Scaler(poisoned[train]).mean, scaler.mean)
                    and np.allclose(Scaler(poisoned[train]).scale, scaler.scale)
                ),
            }
            train_windows = windows[[position_of[i] for i in train_endpoints]]
            valid_windows = windows[[position_of[i] for i in valid_endpoints]]
            for name in track_b:
                begin = clock.perf_counter()
                log_return, cell = fit_predict_track_b(
                    name,
                    windows_train=train_windows, windows_valid=valid_windows,
                    y_train=raw_target[train_endpoints],
                    seed=seed, settings=settings,
                )
                emit(name, inverse_target(target, log_return, cutoff[valid_endpoints]),
                     np.asarray(valid_endpoints))
                cell["fit_seconds"] = round(clock.perf_counter() - begin, 4)
                cell["training_endpoints"] = len(train_endpoints)
                evidence[f"{symbol}/{name}/fold{fold_id}"] = cell
            print(f"  {symbol} fold {fold_id} done", flush=True)

    predictions = pd.DataFrame(rows).sort_values(
        ["symbol", "model", "fold_id", "trade_date"]
    ).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False),
                   output_dir / "predictions.parquet")
    metrics = score(predictions)
    write_json(output_dir / "metrics.json", metrics)

    # Anchor reproduction against the pinned M3 run.
    reference = config["anchor_reference"]
    m3 = pq.read_table(Path(reference["predictions"])).to_pandas()
    m3 = m3.loc[m3["experiment"] == reference["experiment"]]
    anchor_deltas = {}
    columns = ["symbol", "fold_id", "trade_date", "predicted_close"]
    for model, source in ANCHOR_SOURCE.items():
        left = predictions.loc[predictions.model == model, columns].copy()
        right = m3.loc[m3.model == source, columns].copy()
        for frame in (left, right):  # the two sides cross a parquet round-trip
            frame["trade_date"] = frame["trade_date"].astype(str)
        merged = left.merge(right, on=["symbol", "fold_id", "trade_date"],
                            suffixes=("_m4", "_m3"), validate="one_to_one")
        anchor_deltas[model] = {
            "rows": int(len(merged)),
            "max_absolute_difference": float(
                np.max(np.abs(merged.predicted_close_m4 - merged.predicted_close_m3))
            ),
        }

    comparisons = {
        "comparator": "B0_NO_CHANGE",
        "rules": config["selection"],
        "per_symbol": {
            symbol: select(metrics[symbol], candidates, config) for symbol in context.symbols
        },
        "anchor_reproduction": anchor_deltas,
    }
    write_json(output_dir / "comparisons.json", comparisons)
    write_json(output_dir / "training_evidence.json", evidence)
    write_json(output_dir / "support_failures.json", support_failures)

    coverage = {
        f"{symbol}/{model}": int(len(group))
        for (symbol, model), group in predictions.groupby(["symbol", "model"])
    }
    write_json(output_dir / "coverage.json", coverage)

    hand_rmse = {}
    for symbol in context.symbols:
        group = predictions.loc[(predictions.symbol == symbol) & (predictions.model == "B0_NO_CHANGE")]
        errors = group.predicted_close.to_numpy(float) - group.actual_close.to_numpy(float)
        hand_rmse[symbol] = {
            "hand_computed": float(np.sqrt(np.mean(errors ** 2))),
            "reported": metrics[symbol]["B0_NO_CHANGE"]["aggregate"]["rmse"],
        }

    tcn = settings["candidates"]["B03_TCN"]["parameters"]
    expected_parameters = {
        "A08_ANN1": settings["candidates"]["A08_ANN1"]["expected_parameters"],
        "A09_ANN2": settings["candidates"]["A09_ANN2"]["expected_parameters"],
        "B01_FLAT_MLP": settings["candidates"]["B01_FLAT_MLP"]["expected_parameters"],
    }
    observed_parameters = {
        name: evidence[f"{context.symbols[0]}/{name}/fold1"]["training"]["parameters"]
        for name in expected_parameters
        if f"{context.symbols[0]}/{name}/fold1" in evidence
    }
    hurdle_key = f"{context.symbols[0]}/A10_HURDLE/fold1"

    gates = {
        "FEATURE_REGISTRY_PINNED_AND_ACCEPTED": _registry_gate(config["feature_registry"]),
        "ACCEPTED_INFORMATION_SET_PINNED": _registry_gate(config["accepted_information_set"]),
        "TARGET_DECLARED_AND_FROZEN": target == context.config["targets"]["reference"],
        "POPULATION_INVARIANT": context.digest == json.loads(
            Path(config["feature_registry"]["path"]).read_text(encoding="utf-8")
        )["eligible_dates_sha256"],
        "FEATURE_COLUMNS_EXACT": all(
            check["columns"] == feature_names for check in matrix_checks.values()
        ),
        "FEATURE_ROWS_1119_FINITE": all(
            check["rows"] == len(context.dates) == 1119 and check["finite"]
            for check in matrix_checks.values()
        ),
        "FULL_EQUALS_TRUNCATED": all(c["full_equals_truncated"] for c in pit_checks.values()),
        "FUTURE_BAR_PERTURBATION_INVARIANT": all(
            c["future_bar_perturbation_invariant"] for c in pit_checks.values()
        ),
        "SAME_DAY_LABEL_PERTURBATION_INVARIANT": all(
            not c["same_day_label_perturbation_violations"] for c in label_checks.values()
        ),
        "TARGET_ROUNDTRIP_EXACT": all(value < 1e-10 for value in roundtrip_checks.values()),
        "POOLED_RMSE_MATCHES_HAND_COMPUTATION": all(
            abs(entry["hand_computed"] - entry["reported"]) < 1e-12 for entry in hand_rmse.values()
        ),
        "TRAIN_ONLY_SCALER": all(check["train_only_x_scaler"] for check in scaler_checks.values()) if scaler_checks else True,
        "SEQUENCE_ENDPOINT_CHRONOLOGY": all(
            check["all_validation_rows_have_full_context"]
            and check["last_window_row_is_endpoint"]
            and check["context_never_after_endpoint"]
            and check["max_training_context_index"] < check["training_rows_available"]
            for check in window_checks.values()
        ) if window_checks else True,
        "TRACK_B_TRAINING_ENDPOINTS_AS_PLANNED": (
            sorted({check["training_endpoints"] for check in window_checks.values()})
            == [359, 545, 730, 915]
        ) if window_checks else True,
        "TCN_RECEPTIVE_FIELD_COVERS_WINDOW": receptive_field(
            tuple(tcn["dilations"]), tcn["kernel_size"], tcn["convolutions_per_block"]
        ) >= context_sessions,
        "NN_PARAMETER_COUNTS_AS_PLANNED": observed_parameters == expected_parameters,
        "HURDLE_SUPPORT_AND_SEMANTICS": (
            not support_failures
            and hurdle_key in evidence
            and evidence[hurdle_key]["distinct_classes"] == 2
            and evidence[hurdle_key]["moving_training_rows"] >= settings["hurdle"]["minimum_moving_training_rows"]
            and evidence[hurdle_key]["classifier"]["parameters"]
            == settings["candidates"]["A10_HURDLE"]["expected_parameters_each"]
        ),
        "ANCHORS_REPRODUCE_M3": all(
            entry["max_absolute_difference"] <= reference["tolerance"] and entry["rows"] == 1482
            for entry in anchor_deltas.values()
        ),
        "ANCHOR_ARTIFACT_PINNED": sha256(Path(reference["predictions"])) == reference["predictions_sha256"],
        "SCORING_ROWS_741": all(value == 741 for value in coverage.values()),
        "COVERAGE_COMPLETE": len(coverage) == len(context.symbols) * (len(candidates) + len(REFERENCE_MODELS)),
        "PREDICTIONS_FINITE": bool(np.isfinite(predictions["predicted_close"]).all()),
        "NO_ROUNDING_OR_CLIPPING": config["rounding"] == "none" and config["clipping"] == "none",
        "OPTIONAL_SWITCHES_OFF_BEFORE_RESULTS": not any(config["optional"].values()),
        "FIT_BUDGET_AS_REGISTERED": (
            sum(cell.get("fits", 1) for cell in evidence.values())
            + len(context.symbols) * len(context.folds) * len(ANCHOR_SOURCE)
            + len(context.symbols) * len(context.folds) * 2  # B1_TRAIN_MEAN and B2_OLS_F0
            == config["budget"]["fits_per_pass"]
        ),
        "SEALED_ISOLATION": not any("sealed" in Path(path).parts for path in loaded_paths),
        "FINAL_TEST_LOCKED_NOT_READ": config["final_test"] == "LOCKED_NOT_READ",
    }
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {
        "status": "PASS" if not failed else "FAIL",
        "gates": gates,
        "failed": failed,
        "pit_checks": pit_checks,
        "same_day_label_checks": label_checks,
        "matrix_checks": matrix_checks,
        "scaler_checks": scaler_checks,
        "window_checks": window_checks,
        "target_roundtrip_max_error": roundtrip_checks,
        "hand_computed_rmse": hand_rmse,
        "anchor_reproduction": anchor_deltas,
        "observed_nn_parameters": observed_parameters,
        "loaded_paths": loaded_paths,
    }
    write_json(output_dir / "verification.json", verification)

    timing = {
        "wall_seconds": round(clock.perf_counter() - started, 2),
        "fit_seconds_by_candidate": {
            name: round(sum(
                cell["fit_seconds"] for key, cell in evidence.items() if f"/{name}/" in key
            ), 3)
            for name in candidates
        },
    }
    candidate_registry = {
        "status": "AWAITING_OWNER_ACCEPTANCE" if not failed else "FAIL",
        "milestone": "M4",
        "revision": config["revision"],
        "target": target,
        "feature_pool": ["F0_V52_SCALE_FREE", "F1_MOMENTUM_REVERSAL"],
        "candidates": candidates,
        "per_symbol_finalists": {
            symbol: comparisons["per_symbol"][symbol]["finalists"] for symbol in context.symbols
        },
        "eligible_dates_sha256": context.digest,
        "final_test_status": "LOCKED_NOT_READ",
    }
    write_json(output_dir / "candidate_model_registry.json", candidate_registry)

    artifact_names = (
        "predictions.parquet", "metrics.json", "comparisons.json", "training_evidence.json",
        "support_failures.json", "coverage.json", "verification.json", "candidate_model_registry.json",
    )
    manifest = {
        "status": "PASS" if not failed else "FAIL",
        "acceptance_status": "AWAITING_OWNER_ACCEPTANCE" if not failed else "BLOCKED_BY_FAILURE",
        "run_id": output_dir.name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "revision": config["revision"],
        "config": str(config_path),
        "config_sha256": sha256(config_path),
        "spec_sha256": sha256(Path(config["spec"])),
        "base_config_sha256": sha256(Path(config["base_config"])),
        "code_digests": code_digests(),
        "environment": _environment(),
        "target": target,
        "candidates": candidates,
        "reference_models": list(REFERENCE_MODELS),
        "eligible_dates_sha256": context.digest,
        "rows_per_cell": 741,
        "timing": timing,
        "artifact_sha256": {name: sha256(output_dir / name) for name in artifact_names},
        "final_test_status": "LOCKED_NOT_READ",
        "loaded_paths": loaded_paths,
        "failed_gates": failed,
        "finalists": candidate_registry["per_symbol_finalists"],
    }
    write_json(output_dir / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M4 v5.2 verification failed: {failed}")
    return manifest


def _registry_gate(pinned: dict) -> bool:
    path = Path(pinned["path"])
    if sha256(path) != pinned["sha256"]:
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["status"] != pinned["required_status"]:
        return False
    if "required_id" in pinned:
        return payload["accepted_information_set"] == pinned["required_id"]
    return all(
        list(pool) == list(pinned["required_pool"])
        for pool in payload["accepted_feature_pool"].values()
    )


def _environment() -> dict[str, str]:
    import platform

    import catboost
    import lightgbm
    import sklearn
    import xgboost

    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
        "torch": torch.__version__,
        "xgboost": xgboost.__version__,
        "lightgbm": lightgbm.__version__,
        "catboost": catboost.__version__,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    result = run(arguments.config, arguments.output_dir)
    print(json.dumps({"status": result["status"], "finalists": result["finalists"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
