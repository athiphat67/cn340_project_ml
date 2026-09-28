"""Compare the registered v5.2 model roster on frozen v5.3 next-session inputs."""

from __future__ import annotations

import argparse
import json
import time as clock
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from src.task3.versions5.pipeline.models_m4 import (
    Scaler, SupportFailure, fit_predict_track_a, fit_predict_track_b, receptive_field,
)

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch
import yaml

from src.task3.versions5.pipeline.features_v52 import FEATURE_NAMES_V52
from src.task3.versions5.pipeline.models import (
    OrdinaryLeastSquares, inverse_target, no_change_prediction,
    predict_training_mean, transform_target,
)
from src.task3.versions5.pipeline.phase2_v52 import _fit
from src.task3.versions5.pipeline.phase4_v52 import _windows, score, select
from src.task3.versions5_3.pipeline.m0 import _json_dump, _method_digests, _sha256
from src.task3.versions5_3.pipeline.m1 import _load_context, _load_pinned


REFERENCES = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0",
              "ANCHOR_A0_RIDGE", "ANCHOR_A1_EXTRATREES")
ANCHOR_SOURCE = {"ANCHOR_A0_RIDGE": "A0_RIDGE", "ANCHOR_A1_EXTRATREES": "A1_EXTRATREES"}


def _reference(name: str, x: np.ndarray, train: np.ndarray, valid: np.ndarray,
               y_train: np.ndarray, cutoff: np.ndarray, target: str, seed: int) -> np.ndarray:
    if name == "B0_NO_CHANGE":
        return no_change_prediction(cutoff[valid])
    if name == "B1_TRAIN_MEAN":
        return predict_training_mean(target, y_train, cutoff_prices=cutoff[valid])
    if name == "B2_OLS_F0":
        model = OrdinaryLeastSquares().fit(x[train], y_train)
        return inverse_target(target, model.predict(x[valid]), cutoff[valid])
    return _fit(ANCHOR_SOURCE[name], x[train], y_train, x[valid], cutoff[valid], target, seed)


def _parent_check(predictions: pd.DataFrame, path: Path, experiment: str) -> dict[str, Any]:
    parent = pq.read_table(path).to_pandas()
    parent = parent.loc[parent.experiment == experiment]
    keys = ["symbol", "fold_id", "origin_trade_date", "target_trade_date"]
    result = {}
    for name, source in ANCHOR_SOURCE.items():
        left = predictions.loc[predictions.model == name, keys + ["predicted_close"]]
        right = parent.loc[parent.model == source, keys + ["predicted_close"]]
        paired = left.merge(right, on=keys, how="outer", validate="one_to_one",
                            indicator=True, suffixes=("_m4", "_parent"))
        result[name] = {
            "rows": len(paired),
            "exact_keys": len(paired) == len(left) == len(right)
                          and bool((paired["_merge"] == "both").all()),
            "maximum_price_difference": float(np.max(np.abs(
                paired.predicted_close_m4 - paired.predicted_close_parent
            ))),
        }
    return result


def run(config_path: Path, *, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    protocol_path = Path(config["base_config"])
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if config["target"] != "T1_GAP" or config["revision"] != "m4-model-v53":
        raise ValueError("M4 v5.3 target or revision changed")
    if not Path(config["spec"]).is_file():
        raise FileNotFoundError(config["spec"])
    inputs = {name: _load_pinned(spec) for name, spec in config["inputs"].items()}
    registry = _load_pinned(config["feature_registry"])
    information = _load_pinned(config["accepted_information_set"])
    if (registry["status"] != "FROZEN" or information["status"] != "FROZEN"
            or not registry["owner_acceptance"]):
        raise ValueError("M4 requires owner-accepted M3 and frozen M2")
    symbols = list(protocol["data"]["symbols"])
    features = config["features"]["f0"]
    if (features != FEATURE_NAMES_V52
            or any(registry["ordered_features_by_symbol"][s] != features for s in symbols)
            or any(information["accepted_information_set"][s] != "D0_TARGET_STOCK_ONLY"
                   for s in symbols)
            or any(inputs["target_manifest"]["frozen_targets"][s] != config["target"]
                   for s in symbols)):
        raise ValueError("M4 inputs differ from the frozen F0/D0/T1 decision")
    parent_path = Path(config["anchor_reference"]["predictions"]["path"])
    if _sha256(parent_path) != config["anchor_reference"]["predictions"]["sha256"]:
        raise ValueError("M4 parent predictions changed")

    output = Path(config["artifacts_root"]) / run_id / "m4_model_comparison"
    if output.exists():
        raise FileExistsError(output)
    datasets, dates, _, loaded, scoring, folds, _ = _load_context(config, protocol)
    if (len(dates) != 1118 or scoring["origin_target_pair_sha256"]
            != registry["origin_target_pair_sha256"]
            or scoring["origin_target_pair_sha256"]
            != inputs["baseline_reference"]["configuration"]["origin_target_pair_sha256"]):
        raise ValueError("M4 scoring population changed")
    if any("sealed" in Path(path).parts for path in loaded):
        raise ValueError("sealed input loaded")
    output.mkdir(parents=True)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    settings = config["settings"]
    track_a = list(config["track_a"]["candidates"])
    track_b = list(config["track_b"]["candidates"])
    candidates = track_a + track_b
    context = config["track_b"]["context_sessions"]
    rows: list[dict[str, Any]] = []
    evidence: dict[str, Any] = {}
    failures: dict[str, Any] = {}
    fold_checks = {}
    matrix_checks = {}
    began = clock.perf_counter()

    for symbol in symbols:
        frame = datasets[symbol]
        x = frame[features].to_numpy(float)
        matrix_checks[symbol] = {"rows": len(x), "columns": features,
                                 "finite": bool(np.isfinite(x).all())}
        if not matrix_checks[symbol]["finite"]:
            raise ValueError(f"non-finite M4 feature matrix: {symbol}")
        close = frame["target_close"].to_numpy(float)
        cutoff = frame["cutoff_price"].to_numpy(float)
        target = transform_target(config["target"], close, cutoff)
        origins = frame["origin_trade_date"].astype(str)
        targets = frame["target_trade_date"]

        for fold in folds["folds"]:
            fold_id = fold["fold_id"]
            seed = config["fold_seeds"][fold_id - 1]
            train = origins.isin(fold["train_dates"]).to_numpy()
            valid = origins.isin(fold["validation_dates"]).to_numpy()
            train_i, valid_i = np.flatnonzero(train), np.flatnonzero(valid)
            boundary = date.fromisoformat(fold["validation_boundary"][0])
            key = f"{symbol}/fold{fold_id}"
            fold_checks[key] = {
                "train_rows": int(train.sum()), "valid_rows": int(valid.sum()),
                "training_labels_available": bool((targets[train] < boundary).all()),
                "exact_train_keys": origins[train].tolist() == fold["train_dates"],
                "exact_validation_keys": origins[valid].tolist() == fold["validation_dates"],
                "train_only_scalers": True,
            }
            if not all((fold_checks[key]["training_labels_available"],
                        fold_checks[key]["exact_train_keys"],
                        fold_checks[key]["exact_validation_keys"])):
                raise ValueError(f"invalid purged fold: {key}")

            def emit(name: str, predicted: np.ndarray, positions: np.ndarray) -> None:
                for pos, value in zip(positions, predicted, strict=True):
                    rows.append({"track": "A" if name in track_a else "B" if name in track_b
                                 else "REFERENCE", "symbol": symbol, "model": name,
                                 "fold_id": fold_id, "origin_trade_date": frame.iloc[pos]["origin_trade_date"],
                                 "target_trade_date": frame.iloc[pos]["target_trade_date"],
                                 "actual_close": float(close[pos]), "cutoff_price": float(cutoff[pos]),
                                 "predicted_close": float(value)})

            for name in REFERENCES:
                emit(name, _reference(name, x, train, valid, target[train], cutoff,
                                      config["target"], seed), valid_i)
            z_train = (close[train] != cutoff[train]).astype(float)
            for name in track_a:
                start = clock.perf_counter()
                try:
                    prediction, cell = fit_predict_track_a(
                        name, x_train=x[train], x_valid=x[valid], y_train=target[train],
                        z_train=z_train, seed=seed, settings=settings)
                except SupportFailure as error:
                    failures[f"{key}/{name}"] = error.evidence
                    continue
                cell["fit_seconds"] = clock.perf_counter() - start
                y_stats = Scaler(target[train].reshape(-1, 1)).stats()
                fold_checks[key]["train_only_scalers"] &= cell["y_scaler"] == y_stats
                if cell["x_scaler"] is not None:
                    fold_checks[key]["train_only_scalers"] &= (
                        cell["x_scaler"] == Scaler(x[train]).stats())
                evidence[f"{key}/{name}"] = cell
                emit(name, inverse_target(config["target"], prediction, cutoff[valid]), valid_i)

            scaler = Scaler(x[train])
            windows = _windows(scaler.apply(x), context)
            offset = context - 1
            train_end = train_i[train_i >= offset]
            valid_end = valid_i[valid_i >= offset]
            fold_checks[key]["track_b_train_endpoints"] = len(train_end)
            fold_checks[key]["track_b_full_validation_context"] = len(valid_end) == len(valid_i)
            fold_checks[key]["track_b_endpoint_is_last"] = bool(np.array_equal(
                windows[valid_end[0] - offset][-1], scaler.apply(x[valid_end[0]])))
            train_windows = windows[train_end - offset]
            valid_windows = windows[valid_end - offset]
            for name in track_b:
                start = clock.perf_counter()
                prediction, cell = fit_predict_track_b(
                    name, windows_train=train_windows, windows_valid=valid_windows,
                    y_train=target[train_end], seed=seed, settings=settings)
                cell["fit_seconds"] = clock.perf_counter() - start
                cell["training_endpoints"] = len(train_end)
                cell["x_scaler"] = scaler.stats()
                fold_checks[key]["train_only_scalers"] &= (
                    cell["x_scaler"] == Scaler(x[train]).stats()
                    and cell["y_scaler"] == Scaler(target[train_end].reshape(-1, 1)).stats())
                evidence[f"{key}/{name}"] = cell
                emit(name, inverse_target(config["target"], prediction, cutoff[valid_end]), valid_end)
            print(f"M4 {symbol} fold {fold_id} complete", flush=True)

    predictions = pd.DataFrame(rows).sort_values(
        ["symbol", "model", "fold_id", "origin_trade_date"]).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False),
                   output / "predictions.parquet")
    metrics = score(predictions.rename(columns={"origin_trade_date": "trade_date"}))
    coverage = {f"{symbol}/{name}": len(group) for (symbol, name), group in
                predictions.groupby(["symbol", "model"])}
    parent_check = _parent_check(predictions, parent_path, config["anchor_reference"]["experiment"])
    comparisons = {"per_symbol": {symbol: select(metrics[symbol], candidates, config)
                                  for symbol in symbols}, "parent_reproduction": parent_check}
    expected_parameters = {
        name: settings["candidates"][name]["expected_parameters_each" if name == "A10_HURDLE"
              else "expected_parameters"]
        for name in ("A08_ANN1", "A09_ANN2", "A10_HURDLE", "B01_FLAT_MLP")
    }
    observed_parameters = {
        name: evidence[f"{symbols[0]}/fold1/{name}"]["classifier" if name == "A10_HURDLE"
             else "training"]["parameters"] for name in expected_parameters
    }
    fitted = sum(cell["fits"] for cell in evidence.values()) + 4 * len(folds["folds"]) * len(symbols)
    tcn = settings["candidates"]["B03_TCN"]["parameters"]
    gates = {
        "FROZEN_INPUTS": all(inputs[name]["status"] == state for name, state in
                             (("scoring_manifest", "PASS"), ("fold_manifest", "FROZEN"),
                              ("target_manifest", "FROZEN"), ("baseline_reference", "FROZEN"))),
        "FEATURE_ORDER_AND_FINITE": all(check["rows"] == len(dates) and check["finite"]
                                        and check["columns"] == features
                                        for check in matrix_checks.values()),
        "TRAIN_LABEL_AVAILABILITY_AND_EXACT_KEYS": all(
            check["training_labels_available"] and check["exact_train_keys"]
            and check["exact_validation_keys"] for check in fold_checks.values()),
        "TRAIN_ONLY_SCALERS": all(check["train_only_scalers"] for check in fold_checks.values()),
        "SEQUENCE_CHRONOLOGY": all(check["track_b_full_validation_context"]
                                   and check["track_b_endpoint_is_last"]
                                   for check in fold_checks.values()),
        "SEQUENCE_TRAIN_ENDPOINTS": sorted({check["track_b_train_endpoints"]
                                            for check in fold_checks.values()}) == [358, 544, 729, 914],
        "PARENT_REPRODUCED": all(item["exact_keys"] and item["rows"] == 1480
                                 and item["maximum_price_difference"] <= config["anchor_reference"]["tolerance"]
                                 for item in parent_check.values()),
        "PARAMETER_COUNTS": observed_parameters == expected_parameters,
        "TCN_CONTEXT": receptive_field(tuple(tcn["dilations"]), tcn["kernel_size"],
                                        tcn["convolutions_per_block"]) >= context,
        "FULL_COVERAGE": len(coverage) == len(symbols) * (len(candidates) + len(REFERENCES))
                         and all(count == 740 for count in coverage.values()),
        "FINITE_PREDICTIONS": bool(np.isfinite(predictions.predicted_close).all()),
        "FIT_BUDGET": fitted == config["budget"]["fits_per_pass"],
        "NO_SUPPORT_FAILURES": not failures,
        "OPTIONAL_OFF": not any(config["optional"].values()),
        "SEALED_ISOLATION": config["final_test"] == "SEALED_NOT_LOADED"
                            and dates[-1] < date.fromisoformat(protocol["periods"]["final_test_start"])
                            and not any("sealed" in Path(path).parts for path in loaded),
    }
    failed = [name for name, passed in gates.items() if not passed]
    verification = {"status": "PASS" if not failed else "FAIL", "failed_gates": failed,
                    "hard_gates": gates, "fold_checks": fold_checks,
                    "matrix_checks": matrix_checks, "parent_reproduction": parent_check,
                    "observed_parameters": observed_parameters, "physical_fits": fitted,
                    "loaded_paths": loaded}
    for filename, payload in (("metrics.json", metrics), ("comparisons.json", comparisons),
                              ("training_evidence.json", evidence), ("support_failures.json", failures),
                              ("coverage.json", coverage), ("verification.json", verification)):
        _json_dump(output / filename, payload)
    registry_out = {"status": "AWAITING_OWNER_ACCEPTANCE" if not failed else "FAIL",
                    "milestone": "M4", "revision": config["revision"],
                    "target": config["target"], "ordered_features_by_symbol":
                    registry["ordered_features_by_symbol"],
                    "per_symbol_finalists": {symbol: comparisons["per_symbol"][symbol]["finalists"]
                                             for symbol in symbols},
                    "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
                    "final_test_status": "SEALED_NOT_LOADED"}
    _json_dump(output / "candidate_model_registry.json", registry_out)
    names = ("predictions.parquet", "metrics.json", "comparisons.json", "training_evidence.json",
             "support_failures.json", "coverage.json", "verification.json",
             "candidate_model_registry.json")
    manifest = {"status": verification["status"], "acceptance_status": registry_out["status"],
                "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(),
                "revision": config["revision"], "config": str(config_path),
                "config_sha256": _sha256(config_path), "spec_sha256": _sha256(Path(config["spec"])),
                "protocol_sha256": _sha256(protocol_path),
                "input_sha256": {name: item["sha256"] for name, item in config["inputs"].items()},
                "m3_registry_sha256": config["feature_registry"]["sha256"],
                "code_digests": _method_digests(protocol) | {
                    str(Path(__file__)): _sha256(Path(__file__)),
                    "src/task3/versions5/pipeline/models_m4.py": _sha256(Path(
                        "src/task3/versions5/pipeline/models_m4.py")),
                    "src/task3/versions5/pipeline/phase4_v52.py": _sha256(Path(
                        "src/task3/versions5/pipeline/phase4_v52.py")),
                },
                "target": config["target"], "symbols": symbols,
                "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
                "scoring_sessions": len(dates), "scored_rows_per_cell": 740,
                "physical_fits": fitted, "runtime_seconds": clock.perf_counter() - began,
                "artifact_sha256": {name: _sha256(output / name) for name in names},
                "failed_gates": failed, "finalists": registry_out["per_symbol_finalists"],
                "final_test_status": "SEALED_NOT_LOADED", "test_exposure": scoring["test_exposure"]}
    _json_dump(output / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M4 hard gates failed: {failed}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.config, run_id=args.run_id), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
