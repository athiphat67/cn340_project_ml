"""Run the approved Task 3 v5.2 M3 feature-family screen."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dataquality import code_digests
from .features_m3 import ALL_M3_FEATURES, FAMILY_FEATURES, build_m3_feature_families
from .features_v52 import FEATURE_NAMES_V52
from .models import transform_target
from .peer_snapshot import sha256, write_json
from .phase2 import compare
from .phase2_v52 import ANCHORS, _fit, _supporting, score
from .snapshot import load_development_table
from .v52_runner import Context


CONFIRMATORY = (
    "EXP_M3_F1_MOMENTUM_REVERSAL",
    "EXP_M3_F2_VOLATILITY_STRUCTURE",
    "EXP_M3_F3_ACTIVITY_MICROSTRUCTURE",
)
REPORT_ONLY = "EXP_M3_FX_ALL"


def _equal_families(
    left: dict[str, pd.DataFrame], right: dict[str, pd.DataFrame]
) -> bool:
    return all(
        list(left[name].columns) == list(right[name].columns)
        and np.array_equal(
            left[name].to_numpy(dtype=float),
            right[name].to_numpy(dtype=float),
            equal_nan=True,
        )
        for name in FAMILY_FEATURES
    )


def _rules(context: Context) -> dict[str, float | int]:
    selection = context.config["selection"]
    return {
        "minimum_rmse_improvement": selection["minimum_rmse_improvement_each_anchor"],
        "minimum_fold_wins": selection["minimum_fold_wins_each_anchor"],
        "maximum_single_fold_degradation": selection["maximum_single_fold_degradation"],
        "maximum_mae_degradation": selection["maximum_mae_degradation_each_anchor"],
    }


def _loss_slice(frame: pd.DataFrame) -> dict[str, Any]:
    if frame.empty:
        return {"rows": 0}
    actual = frame["actual_close"].to_numpy(float)
    predicted = frame["predicted_close"].to_numpy(float)
    cutoff = frame["cutoff_price"].to_numpy(float)
    model_loss = np.square(predicted - actual)
    b0_loss = np.square(cutoff - actual)
    actual_direction = np.sign(actual - cutoff)
    predicted_direction = np.sign(predicted - cutoff)
    moving = actual_direction != 0
    differential = b0_loss - model_loss
    return {
        "rows": int(len(frame)),
        "model_rmse": float(np.sqrt(model_loss.mean())),
        "b0_rmse": float(np.sqrt(b0_loss.mean())),
        "mean_b0_minus_model_squared_loss": float(differential.mean()),
        "sum_b0_minus_model_squared_loss": float(differential.sum()),
        "directional_accuracy_on_moving_rows": (
            float(np.mean(actual_direction[moving] == predicted_direction[moving]))
            if moving.any()
            else None
        ),
    }


def zero_move_diagnostics(predictions: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for (experiment, symbol, model), group in predictions.groupby(
        ["experiment", "symbol", "model"], sort=False
    ):
        node = output.setdefault(experiment, {}).setdefault(symbol, {})
        zero = group["actual_close"] == group["cutoff_price"]
        node[model] = {
            "pooled": {
                "zero_move": _loss_slice(group.loc[zero]),
                "moving": _loss_slice(group.loc[~zero]),
            },
            "folds": {
                str(fold): {
                    "zero_move": _loss_slice(part.loc[part.actual_close == part.cutoff_price]),
                    "moving": _loss_slice(part.loc[part.actual_close != part.cutoff_price]),
                }
                for fold, part in group.groupby("fold_id", sort=True)
            },
            "role": "REPORT_ONLY_LABEL_DEFINED_SUBGROUP",
        }
    return output


def _selected_champion(
    outcomes: dict[str, dict[str, Any]],
    feature_counts: dict[str, int],
    tie_tolerance: float,
) -> dict[str, Any]:
    promoted = []
    for experiment, outcome in outcomes.items():
        if outcome["decision"] != "PROMOTE":
            continue
        improvements = [
            outcome["gate_a_incremental"]["per_anchor"][anchor]["rmse_improvement"]
            for anchor in ANCHORS
        ]
        promoted.append(
            {
                "experiment": experiment,
                "geometric_mean_rmse_improvement": float(np.sqrt(np.prod(improvements))),
                "feature_count": feature_counts[experiment],
            }
        )
    if not promoted:
        return {"experiment": "F0_V52_SCALE_FREE", "reason": "no family achieved PROMOTE"}
    promoted.sort(
        key=lambda row: (-row["geometric_mean_rmse_improvement"], row["feature_count"], row["experiment"])
    )
    winner = promoted[0]
    if len(promoted) > 1:
        delta = winner["geometric_mean_rmse_improvement"] - promoted[1][
            "geometric_mean_rmse_improvement"
        ]
        if delta <= tie_tolerance:
            winner = sorted(promoted[:2], key=lambda row: (row["feature_count"], row["experiment"]))[0]
    return winner | {"reason": "predeclared multiple-PROMOTE ranking rule"}


def run(config_path: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    context = Context(Path(config["base_config"]))
    output_dir.mkdir(parents=True)

    accepted_path = Path(config["accepted_information_set"]["path"])
    parent_predictions_path = Path(config["parent"]["predictions"])
    parent_metrics_path = Path(config["parent"]["metrics"])
    accepted = json.loads(accepted_path.read_text(encoding="utf-8"))
    parent_metrics_all = json.loads(parent_metrics_path.read_text(encoding="utf-8"))
    parent_metrics = parent_metrics_all[config["parent"]["experiment"]]
    parent_predictions = pq.read_table(parent_predictions_path).to_pandas()
    parent_predictions = parent_predictions.loc[
        parent_predictions["experiment"] == config["parent"]["experiment"]
    ].copy()

    root = Path(context.config["data"]["snapshot_root"]) / "development"
    daily_path = root / "official_daily.parquet"
    daily = load_development_table(daily_path).to_pandas()
    loaded_paths = [str(daily_path)]
    family_by_symbol: dict[str, dict[str, pd.DataFrame]] = {}
    pit_checks: dict[str, Any] = {}
    label_checks: dict[str, Any] = {}

    cutoff_seconds = context.cutoff.hour * 3600 + context.cutoff.minute * 60 + context.cutoff.second
    for symbol in context.symbols:
        intraday_path = root / f"intraday_{symbol}.parquet"
        intraday = load_development_table(intraday_path).to_pandas()
        loaded_paths.append(str(intraday_path))
        full = build_m3_feature_families(
            intraday, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )

        ends = pd.to_datetime(intraday["bar_end"])
        seconds = ends.dt.hour * 3600 + ends.dt.minute * 60 + ends.dt.second
        truncated_source = intraday.loc[seconds <= cutoff_seconds].copy()
        truncated = build_m3_feature_families(
            truncated_source, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )
        poisoned_source = intraday.copy()
        future = seconds > cutoff_seconds
        for column in ("open", "high", "low", "close", "tick_volume", "volume"):
            poisoned_source.loc[future, column] = poisoned_source.loc[future, column].astype(float) * 1000.0
        poisoned = build_m3_feature_families(
            poisoned_source, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )
        pit_checks[symbol] = {
            "full_equals_truncated": _equal_families(full, truncated),
            "future_bar_perturbation_invariant": _equal_families(full, poisoned),
        }

        probes = [context.dates[index] for index in np.linspace(0, len(context.dates) - 1, 5, dtype=int)]
        violations = []
        for probe in probes:
            poisoned_daily = daily.copy()
            mask = (poisoned_daily["symbol"] == symbol) & (poisoned_daily["trade_date"] == probe)
            poisoned_daily.loc[mask, "close"] = poisoned_daily.loc[mask, "close"].astype(float) * 1.5
            candidate = build_m3_feature_families(
                intraday, poisoned_daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
            )
            position = context.dates.index(probe)
            if any(
                not np.array_equal(
                    full[family].iloc[position].to_numpy(float),
                    candidate[family].iloc[position].to_numpy(float),
                    equal_nan=True,
                )
                for family in FAMILY_FEATURES
            ):
                violations.append(probe.isoformat())
        label_checks[symbol] = {
            "probed_dates": [probe.isoformat() for probe in probes],
            "same_day_label_perturbation_violations": violations,
        }
        family_by_symbol[symbol] = full

    experiment_blocks: dict[str, dict[str, pd.DataFrame]] = {}
    for experiment in CONFIRMATORY:
        family = config["experiments"][experiment]["family"]
        experiment_blocks[experiment] = {
            symbol: family_by_symbol[symbol][family] for symbol in context.symbols
        }
    experiment_blocks[REPORT_ONLY] = {
        symbol: pd.concat(
            [family_by_symbol[symbol][family] for family in FAMILY_FEATURES], axis=1
        )
        for symbol in context.symbols
    }

    configured_features = {
        config["experiments"][experiment]["family"]: tuple(
            config["experiments"][experiment]["features"]
        )
        for experiment in CONFIRMATORY
    }
    matrix_checks: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    target = config["target"]
    seeds = context.config["anchor_models"]["A1_EXTRATREES"]["fold_seeds"]

    for experiment, blocks in experiment_blocks.items():
        for symbol in context.symbols:
            own = context.datasets[symbol].reset_index(drop=True)
            block = blocks[symbol].reset_index(drop=True)
            matrix = pd.concat([own[FEATURE_NAMES_V52], block], axis=1)
            matrix_checks[f"{experiment}/{symbol}"] = {
                "rows": int(len(matrix)),
                "columns": list(matrix.columns),
                "finite": bool(np.isfinite(matrix.to_numpy(float)).all()),
            }
            x = matrix.to_numpy(float)
            closes = own["official_close"].to_numpy(float)
            cutoff = own["cutoff_price"].to_numpy(float)
            keys = own["trade_date"].astype(str)
            for fold in context.folds:
                train = keys.isin(fold["train_dates"]).to_numpy()
                valid = keys.isin(fold["validation_dates"]).to_numpy()
                y_train = transform_target(target, closes[train], cutoff[train])
                for model in ("B0_NO_CHANGE", *ANCHORS):
                    predicted = _fit(
                        model,
                        x[train],
                        y_train,
                        x[valid],
                        cutoff[valid],
                        target,
                        seeds[fold["fold_id"] - 1],
                    )
                    for position, index in enumerate(np.flatnonzero(valid)):
                        rows.append(
                            {
                                "experiment": experiment,
                                "symbol": symbol,
                                "model": model,
                                "fold_id": fold["fold_id"],
                                "trade_date": own["trade_date"].iloc[index],
                                "feature_count": int(matrix.shape[1]),
                                "actual_close": float(closes[index]),
                                "cutoff_price": float(cutoff[index]),
                                "predicted_close": float(predicted[position]),
                            }
                        )
        print(f"Finished {experiment}", flush=True)

    predictions = pd.DataFrame(rows).sort_values(
        ["experiment", "symbol", "model", "fold_id", "trade_date"]
    ).reset_index(drop=True)
    pq.write_table(
        pa.Table.from_pandas(predictions, preserve_index=False), output_dir / "predictions.parquet"
    )
    metrics = score(predictions)
    write_json(output_dir / "metrics.json", metrics)

    rules = _rules(context)
    comparisons: dict[str, Any] = {"rules": rules, "parent": "frozen E01_D0/F0", "per_symbol": {}}
    supporting: dict[str, Any] = {}
    feature_counts = {
        experiment: len(config["experiments"][experiment]["features"])
        for experiment in CONFIRMATORY
    }
    for symbol in context.symbols:
        outcomes: dict[str, dict[str, Any]] = {}
        supporting[symbol] = {}
        for experiment in CONFIRMATORY:
            outcome = compare(
                metrics[experiment][symbol],
                parent_metrics[symbol],
                metrics[experiment][symbol]["B0_NO_CHANGE"],
                rules,
            )
            outcomes[experiment] = outcome
            for model in ANCHORS:
                child = predictions.loc[
                    (predictions.experiment == experiment)
                    & (predictions.symbol == symbol)
                    & (predictions.model == model)
                ]
                parent = parent_predictions.loc[
                    (parent_predictions.symbol == symbol) & (parent_predictions.model == model)
                ]
                supporting[symbol][f"{experiment}/{model}"] = _supporting(child, parent, config)
        fx_comparison = compare(
            metrics[REPORT_ONLY][symbol],
            parent_metrics[symbol],
            metrics[REPORT_ONLY][symbol]["B0_NO_CHANGE"],
            rules,
        )
        comparisons["per_symbol"][symbol] = {
            "confirmatory": outcomes,
            "selected_candidate": _selected_champion(
                outcomes,
                feature_counts,
                config["multiple_promote_rule"]["tie_tolerance"],
            ),
            "FX_ALL": fx_comparison
            | {"decision": "REPORT_ONLY", "gate_result_ignored_for_promotion": True},
        }
    write_json(output_dir / "comparisons.json", comparisons)
    write_json(output_dir / "supporting_diagnostics.json", supporting)
    write_json(output_dir / "zero_move_diagnostics.json", zero_move_diagnostics(predictions))

    coverage = {
        f"{experiment}/{symbol}/{model}": int(len(group))
        for (experiment, symbol, model), group in predictions.groupby(
            ["experiment", "symbol", "model"]
        )
    }
    write_json(output_dir / "coverage.json", coverage)

    expected_columns = {
        f"{experiment}/{symbol}": [*FEATURE_NAMES_V52, *list(blocks[symbol].columns)]
        for experiment, blocks in experiment_blocks.items()
        for symbol in context.symbols
    }
    gates = {
        "CONFIG_FEATURES_MATCH_CODE": configured_features == FAMILY_FEATURES,
        "ACCEPTED_INFORMATION_SET_PINNED": (
            sha256(accepted_path) == config["accepted_information_set"]["sha256"]
            and accepted["status"] == config["accepted_information_set"]["required_status"]
            and accepted["accepted_information_set"]
            == config["accepted_information_set"]["required_id"]
        ),
        "TARGET_DECLARED_AND_FROZEN": (
            target == context.config["targets"]["reference"] == accepted["target"]
        ),
        "PARENT_ARTIFACTS_PINNED": (
            sha256(parent_predictions_path) == config["parent"]["predictions_sha256"]
            and sha256(parent_metrics_path) == config["parent"]["metrics_sha256"]
        ),
        "POPULATION_INVARIANT": context.digest == accepted["eligible_dates_sha256"],
        "FEATURE_ROWS_1119_FINITE": all(
            entry["rows"] == len(context.dates) == 1119 and entry["finite"]
            for entry in matrix_checks.values()
        ),
        "MATRIX_COLUMNS_EXACT": all(
            matrix_checks[key]["columns"] == columns for key, columns in expected_columns.items()
        ),
        "FULL_EQUALS_TRUNCATED": all(
            result["full_equals_truncated"] for result in pit_checks.values()
        ),
        "FUTURE_BAR_PERTURBATION_INVARIANT": all(
            result["future_bar_perturbation_invariant"] for result in pit_checks.values()
        ),
        "SAME_DAY_LABEL_PERTURBATION_INVARIANT": all(
            not result["same_day_label_perturbation_violations"]
            for result in label_checks.values()
        ),
        "NO_LABEL_FEATURE": "official_close" not in ALL_M3_FEATURES,
        "SEALED_ISOLATION": not any("sealed" in Path(path).parts for path in loaded_paths),
        "SCORING_ROWS_741": all(value == 741 for value in coverage.values()),
        "PREDICTIONS_FINITE": bool(np.isfinite(predictions["predicted_close"]).all()),
        "FITTED_CELL_BUDGET_16": (
            len(CONFIRMATORY + (REPORT_ONLY,)) * len(context.symbols) * len(ANCHORS)
            == config["fitted_cells"]
            == 16
        ),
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
        "loaded_paths": loaded_paths,
    }
    write_json(output_dir / "verification.json", verification)

    candidate_registry = {
        "status": "AWAITING_OWNER_ACCEPTANCE" if not failed else "FAIL",
        "milestone": "M3",
        "revision": config["revision"],
        "target": target,
        "parent_feature_set": context.config["features"]["registry_id"],
        "registered_families": {key: list(value) for key, value in FAMILY_FEATURES.items()},
        "per_symbol_candidate": {
            symbol: comparisons["per_symbol"][symbol]["selected_candidate"]
            for symbol in context.symbols
        },
        "eligible_dates_sha256": context.digest,
        "final_test_status": "LOCKED_NOT_READ",
    }
    write_json(output_dir / "candidate_feature_registry.json", candidate_registry)

    artifact_names = (
        "predictions.parquet",
        "metrics.json",
        "comparisons.json",
        "supporting_diagnostics.json",
        "zero_move_diagnostics.json",
        "coverage.json",
        "verification.json",
        "candidate_feature_registry.json",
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
        "target": target,
        "experiments": list(experiment_blocks),
        "fitted_cells": config["fitted_cells"],
        "eligible_dates_sha256": context.digest,
        "rows_per_cell": 741,
        "artifact_sha256": {
            name: sha256(output_dir / name) for name in artifact_names
        },
        "final_test_status": "LOCKED_NOT_READ",
        "loaded_paths": loaded_paths,
        "failed_gates": failed,
        "decisions": {
            symbol: {
                experiment: outcome["decision"]
                for experiment, outcome in comparisons["per_symbol"][symbol]["confirmatory"].items()
            }
            for symbol in context.symbols
        },
    }
    write_json(output_dir / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"M3 v5.2 verification failed: {failed}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    result = run(arguments.config, arguments.output_dir)
    print(json.dumps({"status": result["status"], "decisions": result["decisions"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
