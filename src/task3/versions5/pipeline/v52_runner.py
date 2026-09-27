"""Revision 5.2: re-run M0, M1 and M2 on scale-free features and re-decide the target.

Revision 5.1 fixed `T1_GAP` on a pre-registered tie-break, not on merit: no challenger
cleared the 2% gate and T1, T2 and T3 sat inside the 0.1 point tie band, so the rule
took the simplest inverse. That screen ran on a feature set containing two raw price
levels, and a level is not comparable across a walk-forward split, so the screen itself
was run on contaminated inputs. This module re-runs it on `F0_V52_SCALE_FREE` with the
same frozen selection rule, then re-runs the baseline and the data ladder.

Nothing here edits a revision 5.1 module. `code_digests()` records one digest per file,
so every 5.1 run keeps its provenance as long as its own modules do not move.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dataquality import code_digests, eligible_dates_digest
from .evaluation import regression_metrics
from .features_v52 import FEATURE_NAMES_V52, FEATURE_REVISION_NOTES, derive_population_v52
from .folds import generate_expanding_folds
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
from .phase0 import _select_targets
from .phase2 import LADDER_ORDER, SECTOR_MEMBERS, compare, daily_composite_block, liquidity_block
from .snapshot import load_development_table

ANCHORS = ("A0_RIDGE", "A1_EXTRATREES")
BASELINES = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0")
SCREEN_MODELS = (*BASELINES, *ANCHORS)
DAILY_PANEL = Path("data/final_data/task3-v5-daily-snapshot/development/peer_daily.parquet")
ARTIFACT_ROOT = Path("artifacts/task3/v5_2")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


class Context:
    """Population, folds and feature frames for revision 5.2, checked on construction."""

    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        self.symbols = list(self.config["data"]["symbols"])
        self.cutoff = time.fromisoformat(self.config["prediction"]["information_cutoff"])
        root = Path(self.config["data"]["snapshot_root"]) / "development"

        self.loaded_paths = []
        intraday = {}
        for symbol in self.symbols:
            path = root / f"intraday_{symbol}.parquet"
            intraday[symbol] = load_development_table(path)
            self.loaded_paths.append(str(path))
        daily_path = root / "official_daily.parquet"
        self.loaded_paths.append(str(daily_path))
        daily = load_development_table(daily_path).to_pandas()

        window = (date.fromisoformat(self.config["periods"]["development_start"]),
                  date.fromisoformat(self.config["periods"]["development_end"]))
        self.facts, self.dates, self.datasets, self.dropped = derive_population_v52(
            self.config, intraday, daily, cutoff=self.cutoff, window=window)
        self.digest = eligible_dates_digest(self.dates)
        self.folds = generate_expanding_folds(
            self.dates,
            initial_train_sessions=self.config["folds"]["initial_train_sessions"],
            fold_count=self.config["folds"]["validation_fold_count"])

        reference = json.loads(
            Path(self.config["data_quality"]["reference_scoring_manifest"]).read_text(
                encoding="utf-8"))
        self.reference_digest = reference["eligible_dates_sha256"]
        self.population_unchanged = self.digest == self.reference_digest

    def matrix(self, symbol: str, block: pd.DataFrame | None = None):
        frame = self.datasets[symbol][FEATURE_NAMES_V52].reset_index(drop=True)
        columns = list(FEATURE_NAMES_V52)
        if block is not None:
            frame = pd.concat([frame, block.reset_index(drop=True)], axis=1)
            columns += list(block.columns)
        return frame.to_numpy(dtype=np.float64), columns


def _fit_all(models, x_train, y_train, x_valid, cutoff_valid, target_name, *, seed):
    predictions = {
        "B0_NO_CHANGE": no_change_prediction(cutoff_valid),
        "B1_TRAIN_MEAN": predict_training_mean(target_name, y_train, cutoff_prices=cutoff_valid),
    }
    estimators = {
        "B2_OLS_F0": OrdinaryLeastSquares,
        "A0_RIDGE": make_ridge_anchor,
        "A1_EXTRATREES": lambda: make_extratrees_anchor(seed=seed),
    }
    for name in models:
        if name in predictions or name not in estimators:
            continue
        estimator = estimators[name]()
        estimator.fit(x_train, y_train)
        predictions[name] = inverse_target(target_name, estimator.predict(x_valid), cutoff_valid)
    return {name: predictions[name] for name in models}


def _score(rows: list[dict], keys: tuple[str, ...]) -> dict:
    frame = pd.DataFrame(rows)
    out: dict = {}
    for values, group in frame.groupby(list(keys), sort=False):
        node = out
        for value in (values if isinstance(values, tuple) else (values,))[:-1]:
            node = node.setdefault(str(value), {})
        node[str((values if isinstance(values, tuple) else (values,))[-1])] = {
            "aggregate": regression_metrics(group["actual_close"], group["predicted_close"],
                                            group["cutoff_price"]),
            "folds": {
                str(fold_id): regression_metrics(part["actual_close"], part["predicted_close"],
                                                 part["cutoff_price"])
                for fold_id, part in group.groupby("fold_id", sort=True)
            },
        }
    return out


def _run_cells(context: Context, targets, models, blocks=None) -> list[dict]:
    seeds = context.config["anchor_models"]["A1_EXTRATREES"]["fold_seeds"]
    rows = []
    for experiment, block_by_symbol in (blocks or {"": {s: None for s in context.symbols}}).items():
        for symbol in context.symbols:
            base = context.datasets[symbol]
            matrix, _ = context.matrix(symbol, block_by_symbol[symbol])
            cutoff_all = base["cutoff_price"].to_numpy(dtype=np.float64)
            close_all = base["official_close"].to_numpy(dtype=np.float64)
            keys = base["trade_date"].astype(str)
            for target_name in targets:
                for fold in context.folds:
                    train = keys.isin(fold["train_dates"]).to_numpy()
                    valid = keys.isin(fold["validation_dates"]).to_numpy()
                    y_train = transform_target(target_name, close_all[train], cutoff_all[train])
                    predictions = _fit_all(models, matrix[train], y_train, matrix[valid],
                                           cutoff_all[valid], target_name,
                                           seed=seeds[fold["fold_id"] - 1])
                    dates = base.loc[valid, "trade_date"].tolist()
                    for model_name, values in predictions.items():
                        for position, trade_date in enumerate(dates):
                            rows.append({
                                "experiment": experiment, "symbol": symbol,
                                "target": target_name, "model": model_name,
                                "fold_id": fold["fold_id"], "trade_date": trade_date,
                                "actual_close": float(close_all[valid][position]),
                                "cutoff_price": float(cutoff_all[valid][position]),
                                "predicted_close": float(values[position]),
                            })
    return rows


def stage_readiness(context: Context, output_dir: Path) -> dict:
    """Does the new feature set change who is scorable? Measured, never assumed."""
    manifest = {
        "status": "PASS",
        "milestone": "MD",
        "protocol_revision": context.config["protocol_revision"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "feature_set": "F0_V52_SCALE_FREE",
        "feature_names": FEATURE_NAMES_V52,
        "feature_revision_notes": FEATURE_REVISION_NOTES,
        "eligible_dates": len(context.dates),
        "eligible_dates_sha256": context.digest,
        "reference_eligible_dates_sha256": context.reference_digest,
        "population_unchanged_from_revision_5_1": context.population_unchanged,
        "dropped_for_incomplete_features": [day.isoformat() for day in context.dropped],
        "scorable_start": context.dates[0].isoformat(),
        "scorable_end": context.dates[-1].isoformat(),
        "interpretation": (
            "an unchanged population means revision 5.1 and 5.2 score the same rows, so "
            "their price RMSE values are directly comparable"
            if context.population_unchanged else
            "the population moved, so no revision 5.1 number may be compared with a 5.2 one"
        ),
    }
    _json_dump(output_dir / "scoring_manifest_v52.json", manifest)
    return manifest


def stage_m0(context: Context, output_dir: Path) -> dict:
    """Re-run the frozen target-selection rule on scale-free features."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = _run_cells(context, TARGETS, SCREEN_MODELS)
    frame = pd.DataFrame(rows)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False),
                   output_dir / "predictions.parquet")
    metrics = _score(rows, ("symbol", "target", "model"))
    decisions = _select_targets(metrics, context.config)
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "target_recommendations.json", decisions)
    return {"metrics": metrics, "decisions": decisions}


def stage_m1(context: Context, output_dir: Path, target_name: str) -> dict:
    """Baselines only, on the declared target. Measures correctness, not accuracy."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = _run_cells(context, (target_name,), BASELINES)
    frame = pd.DataFrame(rows)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False),
                   output_dir / "predictions.parquet")
    metrics = _score(rows, ("symbol", "model"))
    coverage = {
        symbol: {
            model: {
                "expected_rows": sum(len(f["validation_dates"]) for f in context.folds),
                "produced_rows": int(((frame["symbol"] == symbol)
                                      & (frame["model"] == model)).sum()),
                "non_finite_predictions": int((~np.isfinite(frame.loc[
                    (frame["symbol"] == symbol) & (frame["model"] == model),
                    "predicted_close"].to_numpy())).sum()),
            }
            for model in BASELINES
        }
        for symbol in context.symbols
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "coverage.json", coverage)
    return {"metrics": metrics, "coverage": coverage}


def stage_m2(context: Context, output_dir: Path, target_name: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    panel = load_development_table(DAILY_PANEL).to_pandas()
    market_members = tuple(sorted(panel["symbol"].unique()))
    blocks = {
        "EXP_M2_D0_PARENT": {s: None for s in context.symbols},
        "EXP_M2_D1D_MKT_DAILY": {
            s: daily_composite_block(panel, market_members, own=context.datasets[s],
                                     prefix="mktd") for s in context.symbols},
        "EXP_M2_D2D_SECTOR_DAILY": {
            s: daily_composite_block(panel, SECTOR_MEMBERS[s], own=context.datasets[s],
                                     prefix="secd") for s in context.symbols},
        "EXP_M2_D3_LIQ": {
            s: liquidity_block(
                load_development_table(
                    Path(context.config["data"]["snapshot_root"]) / "development"
                    / f"intraday_{s}.parquet").to_pandas(),
                symbol=s, cutoff=context.cutoff, dates=context.dates)
            for s in context.symbols},
    }
    rows = _run_cells(context, (target_name,), ("B0_NO_CHANGE", *ANCHORS), blocks=blocks)
    frame = pd.DataFrame(rows)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False),
                   output_dir / "predictions.parquet")
    metrics = _score(rows, ("experiment", "symbol", "model"))

    rules = {
        "minimum_rmse_improvement": context.config["selection"]["minimum_rmse_improvement_each_anchor"],
        "minimum_fold_wins": context.config["selection"]["minimum_fold_wins_each_anchor"],
        "maximum_single_fold_degradation": context.config["selection"]["maximum_single_fold_degradation"],
        "maximum_mae_degradation": context.config["selection"]["maximum_mae_degradation_each_anchor"],
    }
    comparisons = {"rules": rules, "per_symbol": {}}
    for symbol in context.symbols:
        champion, chain = "EXP_M2_D0_PARENT", []
        for experiment in LADDER_ORDER:
            if experiment not in metrics:
                continue
            outcome = compare(metrics[experiment][symbol], metrics[champion][symbol],
                              metrics[experiment][symbol]["B0_NO_CHANGE"], rules)
            outcome["experiment"], outcome["parent"] = experiment, champion
            chain.append(outcome)
            if outcome["decision"] == "PROMOTE":
                champion = experiment
        comparisons["per_symbol"][symbol] = {"chain": chain, "final_champion": champion}
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "comparisons.json", comparisons)
    return {"metrics": metrics, "comparisons": comparisons}


def run(config_path: Path, *, run_id: str, target_name: str) -> dict:
    context = Context(config_path)
    root = ARTIFACT_ROOT / run_id
    if root.exists():
        raise FileExistsError(f"Run output already exists: {root}")

    readiness = stage_readiness(context, root / "readiness")
    m0 = stage_m0(context, root / "m0_target_screen")
    m1 = stage_m1(context, root / "m1_baseline", target_name)
    m2 = stage_m2(context, root / "m2_data_screen", target_name)

    gates = {
        "POPULATION_UNCHANGED": {
            "passed": context.population_unchanged,
            "eligible_dates_sha256": context.digest,
            "reference": context.reference_digest,
            "why": "if this fails, no revision 5.1 number may be compared with a 5.2 one",
        },
        "NO_LEVEL_FEATURE": {
            "passed": not ({"cutoff_price", "previous_official_close"}
                           & set(FEATURE_NAMES_V52)),
            "feature_names": FEATURE_NAMES_V52,
        },
        "FINAL_TEST_ISOLATION": {
            "passed": context.dates[-1] < date.fromisoformat(
                context.config["periods"]["final_test_start"]),
            "latest_scored_date": context.dates[-1].isoformat(),
            "sealed_paths_loaded": [p for p in context.loaded_paths if "sealed" in Path(p).parts],
        },
        "TARGET_DECLARED_BEFORE_RUN": {
            "passed": target_name == context.config["targets"]["reference"],
            "declared": context.config["targets"]["reference"],
            "used": target_name,
        },
    }
    failed = sorted(name for name, gate in gates.items() if not gate["passed"])
    manifest = {
        "status": "FAIL" if failed else "PASS",
        "failed_gates": failed,
        "revision": "5.2",
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path), "config_sha256": _sha256(config_path),
        "code_digests": code_digests(),
        "development_only": True, "final_test_status": "LOCKED_NOT_READ",
        "feature_set": "F0_V52_SCALE_FREE", "feature_names": FEATURE_NAMES_V52,
        "declared_target": target_name,
        "eligible_dates": len(context.dates),
        "eligible_dates_sha256": context.digest,
        "population_unchanged_from_revision_5_1": context.population_unchanged,
        "scored_rows_per_cell": sum(len(f["validation_dates"]) for f in context.folds),
        "m0_recommendation": {s: p["recommended_target"] for s, p in m0["decisions"].items()},
        "m2_decisions": {
            symbol: {entry["experiment"]: entry["decision"] for entry in payload["chain"]}
            for symbol, payload in m2["comparisons"]["per_symbol"].items()
        },
        "gates": gates,
    }
    _json_dump(root / "run_manifest.json", manifest)
    if failed:
        raise RuntimeError(f"Revision 5.2 gates failed: {failed}")
    return {"manifest": manifest, "readiness": readiness, "m0": m0, "m1": m1, "m2": m2}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path,
                        default=Path("src/task3/versions5/configs/phase0_v52.yaml"))
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("v52-%Y%m%dT%H%M%SZ"))
    parser.add_argument("--target", default=None)
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    result = run(args.config, run_id=args.run_id,
                 target_name=args.target or config["targets"]["reference"])
    manifest = result["manifest"]
    print(json.dumps({
        "status": manifest["status"],
        "population_unchanged": manifest["population_unchanged_from_revision_5_1"],
        "rows_per_cell": manifest["scored_rows_per_cell"],
        "m0_rule_recommends": manifest["m0_recommendation"],
        "declared_target": manifest["declared_target"],
        "m2_decisions": manifest["m2_decisions"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
