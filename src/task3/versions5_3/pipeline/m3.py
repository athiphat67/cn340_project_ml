"""Screen the frozen v5.3 M3 feature families on next-session labels."""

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

from src.task3.versions5.pipeline.features_m3 import (
    ALL_M3_FEATURES,
    FAMILY_FEATURES,
    build_m3_feature_families,
)
from src.task3.versions5.pipeline.features_v52 import FEATURE_NAMES_V52
from src.task3.versions5.pipeline.models import (
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    transform_target,
)
from src.task3.versions5.pipeline.phase2 import compare
from src.task3.versions5.pipeline.phase2_v52 import _supporting
from src.task3.versions5.pipeline.phase3_v52 import zero_move_diagnostics
from src.task3.versions5.pipeline.snapshot import load_development_table
from src.task3.versions5_3.pipeline.m0 import _json_dump, _method_digests, _publish_json, _sha256
from src.task3.versions5_3.pipeline.m1 import _load_context, _load_pinned
from src.task3.versions5_3.pipeline.m2 import ANCHORS, _score


CONFIRMATORY = (
    "EXP_M3_F1_MOMENTUM_REVERSAL",
    "EXP_M3_F2_VOLATILITY_STRUCTURE",
    "EXP_M3_F3_ACTIVITY_MICROSTRUCTURE",
)
REPORT_ONLY = "EXP_M3_FX_ALL"


def _same_features(left: dict[str, pd.DataFrame], right: dict[str, pd.DataFrame]) -> bool:
    return all(
        list(left[name].columns) == list(right[name].columns)
        and np.array_equal(left[name].to_numpy(float), right[name].to_numpy(float), equal_nan=True)
        for name in FAMILY_FEATURES
    )


def _selected_family(
    outcomes: dict[str, dict[str, Any]], counts: dict[str, int], tolerance: float
) -> dict[str, Any]:
    promoted = []
    for experiment, outcome in outcomes.items():
        if outcome["decision"] != "PROMOTE":
            continue
        gains = [
            outcome["gate_a_incremental"]["per_anchor"][anchor]["rmse_improvement"]
            for anchor in ANCHORS
        ]
        promoted.append({
            "experiment": experiment,
            "geometric_mean_rmse_improvement": float(np.sqrt(np.prod(gains))),
            "feature_count": counts[experiment],
        })
    if not promoted:
        return {"experiment": "F0_V52_SCALE_FREE", "reason": "no family achieved PROMOTE"}
    best = max(row["geometric_mean_rmse_improvement"] for row in promoted)
    tied = [row for row in promoted
            if best - row["geometric_mean_rmse_improvement"] <= tolerance]
    return min(tied, key=lambda row: (row["feature_count"], row["experiment"])) | {
        "reason": "predeclared multiple-PROMOTE ranking rule"
    }


def _feature_checks(
    intraday: pd.DataFrame, daily: pd.DataFrame, symbol: str, cutoff: time,
    dates: list[date], full: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    ends = pd.to_datetime(intraday["bar_end"])
    seconds = ends.dt.hour * 3600 + ends.dt.minute * 60 + ends.dt.second
    limit = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    truncated = build_m3_feature_families(
        intraday.loc[seconds <= limit], daily, symbol=symbol, cutoff=cutoff, dates=dates
    )
    poisoned = intraday.copy()
    future = seconds > limit
    for column in ("open", "high", "low", "close", "tick_volume", "volume"):
        poisoned.loc[future, column] = poisoned.loc[future, column].astype(float) * 1000.0
    future_probe = build_m3_feature_families(
        poisoned, daily, symbol=symbol, cutoff=cutoff, dates=dates
    )
    probes = [dates[index] for index in np.linspace(0, len(dates) - 1, 5, dtype=int)]
    label_violations = []
    for probe in probes:
        changed = daily.copy()
        mask = (changed["symbol"] == symbol) & (changed["trade_date"] == probe)
        changed.loc[mask, "close"] = changed.loc[mask, "close"].astype(float) * 1.5
        candidate = build_m3_feature_families(
            intraday, changed, symbol=symbol, cutoff=cutoff, dates=dates
        )
        index = dates.index(probe)
        if any(not np.array_equal(
            full[family].iloc[index].to_numpy(float),
            candidate[family].iloc[index].to_numpy(float), equal_nan=True,
        ) for family in FAMILY_FEATURES):
            label_violations.append(probe.isoformat())
    official_dates = daily.loc[daily["symbol"] == symbol, "trade_date"].sort_values().tolist()
    first_position = official_dates.index(dates[0])
    return {
        "full_equals_truncated": _same_features(full, truncated),
        "future_bar_perturbation_invariant": _same_features(full, future_probe),
        "same_day_label_probes": [day.isoformat() for day in probes],
        "same_day_label_violations": label_violations,
        "prior_official_closes_before_first_scoring_origin": first_position,
        "warmup_20_prior_closes_available": first_position >= 20,
    }


def _rules(protocol: dict[str, Any]) -> dict[str, float | int]:
    selection = protocol["selection"]
    return {
        "minimum_rmse_improvement": selection["minimum_rmse_improvement_each_anchor"],
        "minimum_fold_wins": selection["minimum_fold_wins_each_anchor"],
        "maximum_single_fold_degradation": selection["maximum_single_fold_degradation"],
        "maximum_mae_degradation": selection["maximum_mae_degradation_each_anchor"],
    }


def run(config_path: Path, *, run_id: str, publish_registry: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    protocol_path = Path(config["protocol_config"]["path"])
    if _sha256(protocol_path) != config["protocol_config"]["sha256"]:
        raise ValueError("frozen protocol config digest changed")
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if protocol["protocol_revision"] != config["protocol_revision"]:
        raise ValueError("M3 protocol revision differs")
    if _sha256(Path(config["feature_builder"]["path"])) != config["feature_builder"]["sha256"]:
        raise ValueError("M3 feature formulas changed after spec freeze")
    if not Path(config["spec"]).is_file():
        raise FileNotFoundError(config["spec"])
    inputs = {name: _load_pinned(spec) for name, spec in config["inputs"].items()}
    accepted = inputs["accepted_information_set"]
    if accepted["status"] != "FROZEN" or accepted["milestone"] != "M2":
        raise ValueError("M3 requires a frozen M2 information set")
    predictions_path = Path(config["parent"]["predictions"]["path"])
    metrics_path = Path(config["parent"]["metrics"]["path"])
    if (_sha256(predictions_path) != config["parent"]["predictions"]["sha256"]
            or _sha256(metrics_path) != config["parent"]["metrics"]["sha256"]):
        raise ValueError("frozen M2 parent artifact changed")
    parent_all = pq.read_table(predictions_path).to_pandas()
    parent = parent_all.loc[parent_all["experiment"] == config["parent"]["experiment"]].copy()
    parent_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))[
        config["parent"]["experiment"]
    ]
    datasets, dates, _, loaded, scoring, folds, targets = _load_context(config, protocol)
    symbols = list(protocol["data"]["symbols"])
    if (set(accepted["accepted_information_set"]) != set(symbols)
            or any(value != "D0_TARGET_STOCK_ONLY"
                   for value in accepted["accepted_information_set"].values())
            or config["parent"]["experiment"] != "D0_PARENT"):
        raise ValueError("frozen M2 information set is not represented by this parent")
    if accepted["origin_target_pair_sha256"] != scoring["origin_target_pair_sha256"]:
        raise ValueError("M2 and M3 origin/target pairs differ")
    if set(targets["frozen_targets"]) != set(symbols):
        raise ValueError("frozen targets do not cover configured symbols")
    if _score(parent)[config["parent"]["experiment"]] != parent_metrics:
        raise ValueError("pinned parent predictions do not reproduce parent metrics")

    experiment_features = {
        experiment: tuple(config["experiments"][experiment]["features"])
        for experiment in CONFIRMATORY
    }
    configured_families = {
        config["experiments"][experiment]["family"]: features
        for experiment, features in experiment_features.items()
    }
    if (configured_families != FAMILY_FEATURES
            or config["experiments"][REPORT_ONLY]["role"] != "REPORT_ONLY"
            or tuple(config["experiments"][REPORT_ONLY]["families"]) != tuple(FAMILY_FEATURES)):
        raise ValueError("M3 experiment names or feature order differ from frozen method")

    output_dir = Path(config["artifacts_root"]) / run_id / "m3_feature_screen"
    if output_dir.exists():
        raise FileExistsError(f"run output already exists: {output_dir}")
    output_dir.mkdir(parents=True)
    root = Path(protocol["data"]["snapshot_root"]) / "development"
    daily_path = root / "official_daily.parquet"
    daily = load_development_table(daily_path).to_pandas()
    loaded.append(str(daily_path))
    cutoff = time.fromisoformat(protocol["prediction"]["information_cutoff"])
    families: dict[str, dict[str, pd.DataFrame]] = {}
    pit_checks = {}
    for symbol in symbols:
        intraday_path = root / f"intraday_{symbol}.parquet"
        intraday = load_development_table(intraday_path).to_pandas()
        loaded.append(str(intraday_path))
        families[symbol] = build_m3_feature_families(
            intraday, daily, symbol=symbol, cutoff=cutoff, dates=dates
        )
        pit_checks[symbol] = _feature_checks(
            intraday, daily, symbol, cutoff, dates, families[symbol]
        )
    blocks = {
        experiment: {symbol: families[symbol][config["experiments"][experiment]["family"]]
                     for symbol in symbols}
        for experiment in CONFIRMATORY
    }
    blocks[REPORT_ONLY] = {
        symbol: pd.concat([families[symbol][family] for family in FAMILY_FEATURES], axis=1)
        for symbol in symbols
    }

    rows = []
    timings = []
    matrices = {}
    training_timing_ok = True
    scaler_train_only = True
    for experiment, by_symbol in blocks.items():
        for symbol in symbols:
            own = datasets[symbol]
            matrix = pd.concat([
                own[FEATURE_NAMES_V52].reset_index(drop=True),
                by_symbol[symbol].reset_index(drop=True),
            ], axis=1)
            x = matrix.to_numpy(dtype=np.float64)
            matrices[f"{experiment}/{symbol}"] = {
                "rows": len(matrix), "columns": list(matrix.columns),
                "finite": bool(np.isfinite(x).all()),
                "unique_columns": matrix.columns.is_unique,
            }
            if not np.isfinite(x).all() or not matrix.columns.is_unique:
                raise ValueError(f"invalid M3 matrix: {experiment}/{symbol}")
            target = targets["frozen_targets"][symbol]
            for fold in folds["folds"]:
                train = own["origin_trade_date"].astype(str).isin(fold["train_dates"]).to_numpy()
                valid = own["origin_trade_date"].astype(str).isin(fold["validation_dates"]).to_numpy()
                boundary = date.fromisoformat(fold["validation_boundary"][0])
                training_timing_ok &= bool(
                    train.sum() == fold["train_sessions"]
                    and valid.sum() == fold["validation_sessions"]
                    and (own.loc[train, "target_trade_date"] < boundary).all()
                )
                y_train = transform_target(
                    target, own.loc[train, "target_close"].to_numpy(float),
                    own.loc[train, "cutoff_price"].to_numpy(float),
                )
                cutoff_valid = own.loc[valid, "cutoff_price"].to_numpy(float)
                actual_valid = own.loc[valid, "target_close"].to_numpy(float)
                for model_name in ("B0_NO_CHANGE", *ANCHORS):
                    start = clock.perf_counter()
                    if model_name == "B0_NO_CHANGE":
                        predicted = no_change_prediction(cutoff_valid)
                        fit_seconds = 0.0
                    else:
                        seed = protocol["anchor_models"]["A1_EXTRATREES"]["fold_seeds"][fold["fold_id"] - 1]
                        model = (make_ridge_anchor() if model_name == "A0_RIDGE"
                                 else make_extratrees_anchor(seed=seed))
                        model.fit(x[train], y_train)
                        fitted = clock.perf_counter()
                        fit_seconds = fitted - start
                        predicted = inverse_target(target, model.predict(x[valid]), cutoff_valid)
                        if model_name == "A0_RIDGE":
                            scaler_train_only &= bool(
                                model.named_steps["scale"].n_samples_seen_ == train.sum()
                            )
                    timings.append({
                        "experiment": experiment, "symbol": symbol,
                        "fold_id": fold["fold_id"], "model": model_name,
                        "train_rows": int(train.sum()), "validation_rows": int(valid.sum()),
                        "fit_seconds": fit_seconds,
                        "total_seconds": clock.perf_counter() - start,
                    })
                    for position, (_, item) in enumerate(own.loc[valid].iterrows()):
                        rows.append({
                            "experiment": experiment, "symbol": symbol,
                            "model": model_name, "fold_id": fold["fold_id"],
                            "origin_trade_date": item["origin_trade_date"],
                            "target_trade_date": item["target_trade_date"],
                            "actual_close": float(actual_valid[position]),
                            "cutoff_price": float(cutoff_valid[position]),
                            "predicted_close": float(predicted[position]),
                        })
        print(f"Finished {experiment}", flush=True)

    predictions = pd.DataFrame(rows).sort_values([
        "experiment", "symbol", "model", "fold_id", "origin_trade_date"
    ]).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False),
                   output_dir / "predictions.parquet")
    metrics = _score(predictions)
    rules = _rules(protocol)
    comparisons: dict[str, Any] = {
        "rules": rules, "parent": config["parent"]["experiment"], "per_symbol": {}
    }
    supporting = {}
    for symbol in symbols:
        outcomes = {}
        supporting[symbol] = {}
        for experiment in CONFIRMATORY:
            outcomes[experiment] = compare(
                metrics[experiment][symbol], parent_metrics[symbol],
                metrics[experiment][symbol]["B0_NO_CHANGE"], rules,
            )
            for model_name in ANCHORS:
                child = predictions.loc[
                    (predictions.experiment == experiment)
                    & (predictions.symbol == symbol)
                    & (predictions.model == model_name)
                ].rename(columns={"origin_trade_date": "trade_date"})
                reference = parent.loc[
                    (parent.symbol == symbol) & (parent.model == model_name)
                ].rename(columns={"origin_trade_date": "trade_date"})
                supporting[symbol][f"{experiment}/{model_name}"] = _supporting(
                    child, reference, config
                )
        fx = compare(
            metrics[REPORT_ONLY][symbol], parent_metrics[symbol],
            metrics[REPORT_ONLY][symbol]["B0_NO_CHANGE"], rules,
        )
        comparisons["per_symbol"][symbol] = {
            "confirmatory": outcomes,
            "selected_candidate": _selected_family(
                outcomes, {name: len(features) for name, features in experiment_features.items()},
                config["multiple_promote_rule"]["tie_tolerance"],
            ),
            "FX_ALL": fx | {"decision": "REPORT_ONLY", "gate_result_ignored_for_promotion": True},
        }

    expected = sum(fold["validation_sessions"] for fold in folds["folds"])
    expected_keys = {
        (fold["fold_id"], day) for fold in folds["folds"] for day in fold["validation_dates"]
    }
    coverage = {}
    for (experiment, symbol, model_name), group in predictions.groupby(
        ["experiment", "symbol", "model"], sort=True
    ):
        actual_keys = set(zip(
            group["fold_id"], group["origin_trade_date"].astype(str), strict=True
        ))
        expected_pairs = scoring["origin_target_pair_sha256"]
        coverage[f"{experiment}/{symbol}/{model_name}"] = {
            "expected_rows": expected, "produced_rows": len(group),
            "exact_validation_keys": actual_keys == expected_keys,
            "origin_target_pair_sha256": expected_pairs,
            "non_finite_predictions": int((~np.isfinite(group["predicted_close"].to_numpy(float))).sum()),
            "fallbacks": 0, "deleted_rows": 0,
        }
    parent_keys = ["symbol", "model", "fold_id", "origin_trade_date", "target_trade_date"]
    parent_values = ["actual_close", "cutoff_price"]
    b0 = predictions.loc[predictions.experiment == REPORT_ONLY, parent_keys + parent_values]
    reference = parent[parent_keys + parent_values]
    paired = b0.merge(reference, on=parent_keys, how="outer", validate="one_to_one",
                      suffixes=("_child", "_parent"), indicator=True)
    parent_rows_match = bool(
        len(paired) == len(reference)
        and (paired["_merge"] == "both").all()
        and all(np.allclose(paired[f"{name}_child"], paired[f"{name}_parent"], atol=0, rtol=0)
                for name in parent_values)
    )
    # Every sibling is checked against the same saved parent pair keys, not merely row count.
    pair_keys_match = all(
        group[parent_keys].reset_index(drop=True).equals(
            parent.loc[parent.model == model_name, parent_keys]
            .loc[parent.symbol == symbol].sort_values(["fold_id", "origin_trade_date"])
            .reset_index(drop=True)
        )
        for (_, symbol, model_name), group in predictions.groupby(
            ["experiment", "symbol", "model"], sort=True
        )
    )
    gates = {
        "FROZEN_INPUTS": all(inputs[name]["status"] == status for name, status in (
            ("scoring_manifest", "PASS"), ("fold_manifest", "FROZEN"),
            ("target_manifest", "FROZEN"), ("accepted_information_set", "FROZEN"))),
        "EXACT_PAIR_DIGEST": accepted["origin_target_pair_sha256"] == scoring["origin_target_pair_sha256"],
        "PARENT_ROWS_EXACT": parent_rows_match and pair_keys_match,
        "FEATURE_CONFIG_MATCH": configured_families == FAMILY_FEATURES,
        "MATRIX_ROWS_FINITE": all(v["rows"] == len(dates) == 1118 and v["finite"]
                                  and v["unique_columns"] for v in matrices.values()),
        "MATRIX_COLUMNS_EXACT": all(
            matrices[f"{experiment}/{symbol}"]["columns"]
            == [*FEATURE_NAMES_V52, *list(by_symbol[symbol].columns)]
            for experiment, by_symbol in blocks.items() for symbol in symbols
        ),
        "FULL_EQUALS_TRUNCATED": all(v["full_equals_truncated"] for v in pit_checks.values()),
        "FUTURE_BAR_PERTURBATION": all(v["future_bar_perturbation_invariant"]
                                       for v in pit_checks.values()),
        "SAME_DAY_LABEL_PERTURBATION": all(not v["same_day_label_violations"]
                                           for v in pit_checks.values()),
        "WARMUP_20_PRIOR_CLOSES": all(v["warmup_20_prior_closes_available"]
                                       for v in pit_checks.values()),
        "NO_LABEL_FEATURE": "official_close" not in ALL_M3_FEATURES,
        "TRAIN_LABEL_AVAILABILITY": training_timing_ok,
        "TRAIN_ONLY_SCALING": scaler_train_only,
        "FULL_COVERAGE": all(v["produced_rows"] == expected == 740
                             and v["exact_validation_keys"]
                             and v["non_finite_predictions"] == 0
                             for v in coverage.values()),
        "FITTED_CELL_BUDGET_16": len(blocks) * len(symbols) * len(ANCHORS)
                                 == config["fitted_cells"] == 16,
        "SEALED_ISOLATION": (config["final_test"] == "SEALED_NOT_LOADED"
                             and dates[-1] < date.fromisoformat(protocol["periods"]["final_test_start"])
                             and not any("sealed" in Path(path).parts for path in loaded)),
    }
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {
        "status": "PASS" if not failed else "FAIL", "failed_gates": failed,
        "hard_gates": {name: "PASS" if passed else "FAIL" for name, passed in gates.items()},
        "pit_checks": pit_checks, "matrix_checks": matrices,
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "scored_rows_per_cell": expected, "loaded_paths": loaded,
        "sealed_paths_loaded": [],
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "comparisons.json", comparisons)
    _json_dump(output_dir / "supporting_diagnostics.json", supporting)
    _json_dump(output_dir / "zero_move_diagnostics.json", zero_move_diagnostics(predictions))
    _json_dump(output_dir / "coverage.json", coverage)
    _json_dump(output_dir / "feature_availability.json", pit_checks)
    _json_dump(output_dir / "verification.json", verification)
    _json_dump(output_dir / "timing.json", timings)
    output_names = ("predictions.parquet", "metrics.json", "comparisons.json",
                    "supporting_diagnostics.json", "zero_move_diagnostics.json",
                    "coverage.json", "feature_availability.json", "verification.json", "timing.json")
    manifest = {
        "status": verification["status"], "acceptance_status": "AWAITING_OWNER_ACCEPTANCE"
        if not failed else "BLOCKED_BY_FAILURE",
        "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(),
        "experiment_id": config["experiment_id"], "protocol_revision": config["protocol_revision"],
        "config": str(config_path), "config_sha256": _sha256(config_path),
        "spec": config["spec"], "spec_sha256": _sha256(Path(config["spec"])),
        "input_sha256": {name: item["sha256"] for name, item in config["inputs"].items()},
        "parent_sha256": {name: item["sha256"] for name, item in config["parent"].items()
                          if isinstance(item, dict)},
        "code_digests": _method_digests(protocol) | {
            str(Path(__file__)): _sha256(Path(__file__)),
            config["feature_builder"]["path"]: config["feature_builder"]["sha256"],
        },
        "targets": targets["frozen_targets"], "scoring_sessions": len(dates),
        "scored_rows_per_cell": expected,
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "final_test_status": "SEALED_NOT_LOADED", "test_exposure": scoring["test_exposure"],
        "outputs": {name: _sha256(output_dir / name) for name in output_names},
        "decisions": {symbol: {name: outcome["decision"] for name, outcome in
                                 comparisons["per_symbol"][symbol]["confirmatory"].items()}
                      for symbol in symbols},
        "failed_gates": failed,
    }
    _json_dump(output_dir / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M3 hard gates failed: {failed}")
    if publish_registry:
        ordered = {}
        for symbol in symbols:
            selected = comparisons["per_symbol"][symbol]["selected_candidate"]["experiment"]
            additions = [] if selected == "F0_V52_SCALE_FREE" else list(experiment_features[selected])
            ordered[symbol] = [*FEATURE_NAMES_V52, *additions]
        registry = {
            "manifest_id": "task3-v5.3-m3-feature-set", "status": "AWAITING_OWNER_ACCEPTANCE",
            "milestone": "M3", "protocol_revision": config["protocol_revision"], "run_id": run_id,
            "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
            "accepted_information_set": accepted["accepted_information_set"],
            "park_ledger_from_m2": accepted["park_ledger"],
            "parent_feature_set": protocol["features"]["registry_id"],
            "registered_families": {name: list(features) for name, features in FAMILY_FEATURES.items()},
            "per_symbol_candidate": {
                symbol: comparisons["per_symbol"][symbol]["selected_candidate"]
                for symbol in symbols
            },
            "ordered_features_by_symbol": ordered,
            "decisions": comparisons["per_symbol"],
            "artifacts": {name: {"path": str(output_dir / name),
                                 "sha256": _sha256(output_dir / name)} for name in output_names},
            "owner_acceptance": None, "final_test_status": "SEALED_NOT_LOADED",
        }
        _publish_json(Path(config["feature_registry"]), registry)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--publish-registry", action="store_true")
    args = parser.parse_args()
    result = run(args.config, run_id=args.run_id, publish_registry=args.publish_registry)
    print(json.dumps({"status": result["status"], "decisions": result["decisions"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
