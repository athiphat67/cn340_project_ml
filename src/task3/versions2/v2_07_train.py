"""D5-D7 for Task 3 V2: bundle screen on train folds, bundle decision, and the trial log.

The screen asks one question per bundle -- does this feature set beat B1 on the same sample
keys in the same folds -- and asks it through the v2_06 pipeline, so every fit is provably
scoped to its own fold-train window. No validation or test value is read anywhere here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import _anchored_folds, _dataset_checksums, _prepare_run
from .v2_05_features import (
    BUNDLES,
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
    feature_registry,
    hypotheses_path,
    load_hypotheses,
    load_inputs,
)
from .v2_06_preprocess import (
    TARGET,
    FitScopeJournal,
    _public,
    as_model_matrix,
    build_pipeline,
    fold_windows,
    scope_violations,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


ARTIFACT_ROOT = Path("data") / "processed" / "task3_30m"
SCREEN_BUNDLES = ("BUNDLE_F0", "BUNDLE_F1", "BUNDLE_F2", "BUNDLE_F3")
PHENOMENON_BUNDLES = ("BUNDLE_F4", "BUNDLE_FOCUS")

# Section 15.3 / 12.12 thresholds. Frozen here; lowering one after seeing a result is the
# retroactive-threshold move that section 24.3 rule 3 forbids.
KEEP_MARGIN = 0.005
SIMPLICITY_MARGIN = 0.005
GATE3_MEDIAN_SKILL = 0.02
GATE3_MIN_POSITIVE_FOLDS = 3
GATE3_FOLDS = 4
GATE3_MAX_SEED_STD = 0.02
PRACTICAL_THRESHOLD = 0.02          # S4
LEAKAGE_ALARM_SKILL = 0.30          # S10
B1_EQUIVALENCE_TOLERANCE = 1e-6     # check 23
RECONSTRUCTION_TOLERANCE = 1e-9     # check 22

# One frozen configuration per screen family (section 14.3: "1 config x 4 bundles").
SCREEN_CONFIGS: dict[str, dict[str, Any]] = {
    "ridge": {
        "config_id": "ridge-a1",
        "params": {"alpha": 1.0, "fit_intercept": False},
        "seeds": (42,),
        "deterministic": True,
        "rationale": "alpha=1.0 with no intercept, matching the B4 control: on a gap target an "
                     "unpenalized intercept would not shrink toward B1, and B1 is what the "
                     "screen has to beat",
    },
    "gradient_boosting": {
        "config_id": "gb-d2-lr005",
        "params": {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 2, "subsample": 0.8},
        "seeds": (42, 43, 44),
        "deterministic": False,
        "rationale": "depth-2 stumps with shrinkage and subsampling: fold-train is 58-140 rows "
                     "per symbol, where sklearn's depth-3 default overfits before it generalizes",
    },
}

# Section 14.3, per symbol. The phenomenon block is paid for out of tuning, not out of the cap.
TRIAL_BUDGET: dict[str, int] = {
    "bundle_screen": 8,
    "pooled_vs_separate": 1,
    "price_level_diagnostic": 1,
    "phenomenon_block": 4,
    "family_screen": 4,
    "tuning": 6,
}
TRIAL_CAP = 24


class TrainingError(RuntimeError):
    """Raised when the screen cannot run under its own protocol."""


# ------------------------------------------------------------------------- estimators


def build_estimator(family: str, params: dict[str, Any], seed: int):
    """Section 14.1: four families and no others. Ridge is the only deterministic one."""
    if family == "ridge":
        return Ridge(**params)
    if family == "gradient_boosting":
        return GradientBoostingRegressor(**params, random_state=seed)
    if family == "random_forest":
        return RandomForestRegressor(**params, random_state=seed)
    if family == "mlp":
        if params.get("early_stopping", False):
            raise TrainingError(
                "section 14.2 forbids early_stopping in V2: it holds out a random slice, "
                "which is not a chronological validation"
            )
        return MLPRegressor(**params, random_state=seed)
    raise TrainingError(f"family {family!r} is not one of the four families in section 14.1")


# ---------------------------------------------------------------------------- metrics


def _number(value: Any) -> float | None:
    """JSON has no NaN. An undefined metric is reported as null, never as a silent zero."""
    value = float(value)
    return value if np.isfinite(value) else None


def _corr(left: np.ndarray, right: np.ndarray) -> float | None:
    if len(left) < 2 or np.std(left) == 0.0 or np.std(right) == 0.0:
        return None
    return _number(np.corrcoef(left, right)[0, 1])


def fold_metrics(
    actual: np.ndarray,
    predicted_close: np.ndarray,
    anchor: np.ndarray,
    predicted_gap: np.ndarray,
    target_gap: np.ndarray,
    mase_scale: float,
) -> dict[str, Any]:
    """Section 16: MAE on the price level is primary, skill against B1 on the same keys decides."""
    error = predicted_close - actual
    b1_error = anchor - actual
    absolute, b1_absolute = np.abs(error), np.abs(b1_error)
    mae, b1_mae = float(np.mean(absolute)), float(np.mean(b1_absolute))
    nonzero = target_gap != 0.0
    return {
        "n": int(len(actual)),
        "mae_level": _number(mae),
        "mae_b1_level": _number(b1_mae),
        "rmse_level": _number(np.sqrt(np.mean(np.square(error)))),
        "mase": _number(mae / mase_scale),
        "skill_vs_b1": _number(1.0 - mae / b1_mae) if b1_mae else 0.0,
        "median_ae": _number(np.median(absolute)),
        "p90_ae": _number(np.percentile(absolute, 90)),
        "mae_gap": _number(np.mean(np.abs(predicted_gap - target_gap))),
        "gap_bias": _number(np.mean(predicted_gap - target_gap)),
        "win_rate_vs_b1": _number(np.mean(absolute < b1_absolute)),
        "corr_gap": _corr(predicted_gap, target_gap),
        "dir_acc_gap": _number(
            np.mean(np.sign(predicted_gap[nonzero]) == np.sign(target_gap[nonzero]))
        ) if nonzero.any() else None,
        "n_nonzero_gap": int(nonzero.sum()),
        "max_abs_predicted_gap": _number(np.max(np.abs(predicted_gap))),
    }


def behavioral_checks(
    predicted_close: np.ndarray, anchor: np.ndarray, predicted_gap: np.ndarray
) -> dict[str, Any]:
    """Checks 22, 23 and 24, evaluated on every fold rather than once at the end."""
    reconstruction = float(np.max(np.abs(predicted_close - (anchor + predicted_gap))))
    in_band = bool(np.all((predicted_close >= 0.5 * anchor) & (predicted_close <= 2.0 * anchor)))
    return {
        "reconstruction_max_abs": reconstruction,
        "reconstruction_ok": reconstruction < RECONSTRUCTION_TOLERANCE,
        "predictions_finite": bool(np.isfinite(predicted_close).all()),
        "predictions_in_band": in_band,
        "b1_equivalent": bool(np.max(np.abs(predicted_gap)) < B1_EQUIVALENCE_TOLERANCE),
    }


def _key_sha256(keys: set[tuple[str, str]]) -> str:
    canonical = "\n".join(f"{symbol}|{trade_date}" for symbol, trade_date in sorted(keys))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------ trial


def run_trial(
    frame: pd.DataFrame,
    windows: list[dict[str, Any]],
    *,
    symbol: str,
    family: str,
    bundle: str,
    columns: Sequence[str],
    config: dict[str, Any],
    seed: int,
    mase_scale: float,
    target: str = TARGET,
    categorical: Sequence[str] = (),
    pooled: bool = False,
) -> dict[str, Any]:
    """One (symbol, family, bundle, config, seed) run across all four folds.

    A failure is caught and recorded rather than raised: section 14.3 counts failed runs in
    the budget, and a run that vanished cannot be counted.

    ``pooled`` fits on every symbol and still scores one symbol at a time (section 8.3), and
    ``target="official_close"`` is the price-level diagnostic of section 6.5. Both are
    pre-registered trials, not extra ones.
    """
    journal = FitScopeJournal()
    rows = frame[frame["symbol"] == symbol]
    fit_pool = frame if pooled else rows
    folds: list[dict[str, Any]] = []
    parity: list[dict[str, Any]] = []
    oof_parts: list[pd.DataFrame] = []
    caught: list[str] = []
    status, failure = "ok", None
    started = time.perf_counter()
    try:
        for window in windows:
            fit_rows = fit_pool[fit_pool["trade_date"].isin(window["fit"])]
            val_rows = rows[rows["trade_date"].isin(window["validation"])]
            if val_rows.empty:
                raise TrainingError(f"fold {window['fold']} has no {symbol} rows to score")
            pipeline = build_pipeline(
                family, columns, build_estimator(family, config["params"], seed), journal,
                categorical,
            )
            with warnings.catch_warnings(record=True) as recorded:
                warnings.simplefilter("always")
                with journal.staged("fit"):
                    pipeline.fit(
                        as_model_matrix(fit_rows, columns, categorical),
                        fit_rows[target].to_numpy(dtype=float),
                    )
                with journal.staged("predict"):
                    predicted = np.asarray(
                        pipeline.predict(as_model_matrix(val_rows, columns, categorical)),
                        dtype=float,
                    )
            caught.extend(f"{item.category.__name__}: {item.message}" for item in recorded)

            anchor = val_rows["last_eligible_close"].to_numpy(dtype=float)
            actual = val_rows["official_close"].to_numpy(dtype=float)
            target_gap = val_rows[TARGET].to_numpy(dtype=float)
            # A level model predicts the close itself and the gap is derived; a gap model must
            # keep its own output untouched, because subtracting the anchor back out of a
            # reconstructed close is not bit-identical to the value the model produced.
            if target == TARGET:
                predicted_gap = predicted
                predicted_close = anchor + predicted_gap
            else:
                predicted_close = predicted
                predicted_gap = predicted_close - anchor
            metrics = fold_metrics(
                actual, predicted_close, anchor, predicted_gap, target_gap, mase_scale
            )
            checks = behavioral_checks(predicted_close, anchor, predicted_gap)
            if not checks["reconstruction_ok"]:
                raise TrainingError("check 22 failed: predicted_close is not anchor + gap")

            model_keys = {
                (row.symbol, row.trade_date.isoformat())
                for row, ok in zip(
                    val_rows[["symbol", "trade_date"]].itertuples(index=False),
                    np.isfinite(predicted_close),
                    strict=True,
                )
                if ok
            }
            b1_keys = {
                (row.symbol, row.trade_date.isoformat())
                for row in val_rows[["symbol", "trade_date"]].itertuples(index=False)
            }
            parity.append(
                {
                    "fold": window["fold"],
                    "n": len(b1_keys),
                    "model_key_sha256": _key_sha256(model_keys),
                    "b1_key_sha256": _key_sha256(b1_keys),
                    "equal": model_keys == b1_keys,
                }
            )
            folds.append({"fold": window["fold"], **metrics, **checks})
            oof_parts.append(
                pd.DataFrame(
                    {
                        "symbol": val_rows["symbol"].to_numpy(),
                        "trade_date": val_rows["trade_date"].to_numpy(),
                        "fold": window["fold"],
                        "seed": seed,
                        "family": family,
                        "feature_bundle": bundle,
                        "config_id": config["config_id"],
                        "last_eligible_close": anchor,
                        "predicted_gap": predicted_gap,
                        "predicted_close": predicted_close,
                        "target_gap": target_gap,
                        "official_close": actual,
                        "b1_close": anchor,
                        "absolute_error": np.abs(predicted_close - actual),
                        "b1_absolute_error": np.abs(anchor - actual),
                    }
                )
            )
    except Exception as error:  # noqa: BLE001 -- a failed run is data, not a crash
        status, failure = "failed", f"{type(error).__name__}: {error}"

    fit_dates = {item for window in windows for item in window["fit"]}
    predict_dates = {item for window in windows for item in window["validation"]}
    violations = scope_violations(journal, fit_dates, predict_dates) if status == "ok" else []
    skills = [item["skill_vs_b1"] for item in folds if item["skill_vs_b1"] is not None]
    return {
        "symbol": symbol,
        "family": family,
        "feature_bundle": bundle,
        "config_id": config["config_id"],
        "params": dict(config["params"]),
        "seed": seed,
        "status": status,
        "failure": failure,
        "runtime_seconds": round(time.perf_counter() - started, 6),
        "n_features": len(columns),
        "folds": folds,
        "sample_key_parity": parity,
        "fit_scope_violations": violations,
        "warnings": caught,
        "seed_metrics": {
            "mean_fold_mae_level": _number(np.mean([item["mae_level"] for item in folds]))
            if folds else None,
            "median_fold_skill_vs_b1": _number(median(skills)) if skills else None,
            "fold_skills": skills,
        },
        "oof": pd.concat(oof_parts, ignore_index=True) if oof_parts else None,
    }


# -------------------------------------------------------------------------- aggregation


def trial_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Gate 3 of section 16.4, evaluated on the train folds it is defined on."""
    ok = [run for run in runs if run["status"] == "ok"]
    pairs = [
        (run["seed"], fold["fold"], fold["skill_vs_b1"])
        for run in ok
        for fold in run["folds"]
        if fold["skill_vs_b1"] is not None
    ]
    if not pairs:
        return {"status": "failed", "gate3": {"status": "FAIL", "reason": "no completed run"}}
    all_skills = [item[2] for item in pairs]
    fold_ids = sorted({item[1] for item in pairs})
    fold_median = {
        fold: median([item[2] for item in pairs if item[1] == fold]) for fold in fold_ids
    }
    seed_median = {
        seed: median([item[2] for item in pairs if item[0] == seed])
        for seed in sorted({item[0] for item in pairs})
    }
    positive_folds = sum(1 for value in fold_median.values() if value > 0)
    seed_std = float(np.std(list(seed_median.values())))
    median_skill = float(median(all_skills))
    gate3 = {
        "median_skill_fold_x_seed": _number(median_skill),
        "median_skill_passes": median_skill >= GATE3_MEDIAN_SKILL,
        "fold_median_skill": {str(fold): _number(value) for fold, value in fold_median.items()},
        "positive_folds": positive_folds,
        "positive_folds_required": GATE3_MIN_POSITIVE_FOLDS,
        "positive_folds_passes": positive_folds >= GATE3_MIN_POSITIVE_FOLDS,
        "per_seed_median_fold_skill": {str(k): _number(v) for k, v in seed_median.items()},
        "seed_std": _number(seed_std),
        "seed_std_passes": seed_std <= GATE3_MAX_SEED_STD,
    }
    gate3["status"] = "PASS" if (
        gate3["median_skill_passes"] and gate3["positive_folds_passes"] and gate3["seed_std_passes"]
    ) else "FAIL"
    mae = [fold["mae_level"] for run in ok for fold in run["folds"]]
    b1_mae = [fold["mae_b1_level"] for run in ok for fold in run["folds"]]
    return {
        "status": "ok",
        "runs": len(runs),
        "runs_failed": sum(1 for run in runs if run["status"] == "failed"),
        "median_skill_vs_b1": _number(median_skill),
        "mean_fold_mae_level": _number(np.mean(mae)),
        "mean_fold_mae_b1_level": _number(np.mean(b1_mae)),
        "fold_median_skill": {str(fold): _number(value) for fold, value in fold_median.items()},
        "seed_median_skill": {str(k): _number(v) for k, v in seed_median.items()},
        "gate3": gate3,
        "leakage_alarm_s10": median_skill > LEAKAGE_ALARM_SKILL,
        "b1_equivalent_folds": sum(
            1 for run in ok for fold in run["folds"] if fold["b1_equivalent"]
        ),
    }


# ----------------------------------------------------------------- phenomenon conditions


def _latest_artifact(repo_root: Path, phase: str, filename: str) -> Path:
    matches = sorted((Path(repo_root) / ARTIFACT_ROOT / phase).glob(f"*/{filename}"))
    if not matches:
        raise TrainingError(f"missing prerequisite artifact {phase}/{filename}")
    return matches[-1]


def _read_latest(repo_root: Path, phase: str, filename: str) -> dict[str, Any]:
    return json.loads(_latest_artifact(repo_root, phase, filename).read_text(encoding="utf-8"))


def phenomenon_conditions(
    repo_root: Path, screen_trials_per_symbol: dict[str, int], effective: dict[str, list[str]]
) -> dict[str, Any]:
    """The four gates of section 12.7, evaluated before the block runs and never after."""
    hypotheses = {item["hypothesis_id"]: item for item in load_hypotheses(repo_root)}
    registry = {entry["name"]: entry for entry in feature_registry(repo_root)}
    audit = _read_latest(repo_root, "d3_audits", "mechanism_audit.json")
    d1 = _read_latest(repo_root, "d1_registry", "registry_validation.json")
    d2 = _read_latest(repo_root, "d2_features", "feature_build_report.json")

    cards_complete = all(
        hypothesis_id in hypotheses
        and all(
            str(hypotheses[hypothesis_id].get("mechanism", {}).get(field, "")).strip()
            for field in ("agent", "pressure", "persistence", "observable")
        )
        for hypothesis_id in ("H04", "H05")
    )
    block_features = sorted(
        {name for bundle in PHENOMENON_BUNDLES for name in effective[bundle]}
        & {name for name, entry in registry.items() if entry["bundle"] == "F4"}
    )
    verdicts = {
        name: audit["features"].get(name, {}).get("verdict") for name in block_features
    }
    reserved = sum(
        value for key, value in TRIAL_BUDGET.items() if key not in {"bundle_screen", "phenomenon_block"}
    )
    used = max(screen_trials_per_symbol.values()) if screen_trials_per_symbol else 0
    conditions = {
        "1_screen_f0_f3_complete": {
            "required": TRIAL_BUDGET["bundle_screen"],
            "per_symbol": screen_trials_per_symbol,
            "passes": bool(screen_trials_per_symbol)
            and all(count == TRIAL_BUDGET["bundle_screen"] for count in screen_trials_per_symbol.values()),
        },
        "2_mechanism_cards_hashed_before_build": {
            "h04_h05_cards_complete": cards_complete,
            "registry_sha256": d1["registry_sha256"],
            "registry_created_at": d1["created_at"],
            "feature_build_created_at": d2["created_at"],
            "registry_hashed_before_build": d1["created_at"] < d2["created_at"],
            "passes": cards_complete and d1["created_at"] < d2["created_at"],
        },
        "3_budget_remains": {
            "used_by_screen": used,
            "phenomenon_block": TRIAL_BUDGET["phenomenon_block"],
            "reserved_downstream": reserved,
            "cap": TRIAL_CAP,
            "passes": used + TRIAL_BUDGET["phenomenon_block"] + reserved <= TRIAL_CAP,
        },
        "4_null_tests_pass_for_block_features": {
            "features": block_features,
            "verdicts": verdicts,
            "demoted_out_of_bundle": audit["demoted_features"],
            "passes": bool(block_features)
            and all(value == "PREDICTIVE" for value in verdicts.values()),
        },
    }
    return {
        "conditions": conditions,
        "passes": all(item["passes"] for item in conditions.values()),
        "budget_rule": "section 14.3 -- if the block does not run, its four trials are left "
                       "unspent and are never returned to tuning",
    }


# ------------------------------------------------------------------------ experiment log


@dataclass(frozen=True)
class LogContext:
    """The per-run constants that section 14.4 requires on every experiment record."""

    run_id: str
    header: dict[str, Any]
    bundles: dict[str, list[str]]
    registry: list[dict[str, Any]]
    registry_sha256: str
    hypotheses_sha256: str
    fold_definitions_sha256: str


def log_context(
    repo_root: Path,
    header: dict[str, Any],
    run_id: str,
    bundles: dict[str, list[str]],
    registry: list[dict[str, Any]],
    registry_sha256: str,
    fold_definitions_sha256: str,
) -> LogContext:
    return LogContext(
        run_id=run_id,
        header=header,
        bundles=bundles,
        registry=registry,
        registry_sha256=registry_sha256,
        hypotheses_sha256=sha256_file(hypotheses_path(repo_root)),
        fold_definitions_sha256=fold_definitions_sha256,
    )


def experiment_record(run: dict[str, Any], context: LogContext, oof_sha256: str) -> dict[str, Any]:
    """One record per (symbol, family, bundle, config, seed), in the schema of section 14.4."""
    header = context.header
    return {
        "experiment_id": f"task3-30m-v2/{context.run_id}/{run['symbol']}/{run['family']}/"
                         f"{run['config_id']}@{run['feature_bundle']}/{run['seed']}",
        "dataset_version": header["dataset_version"],
        "dataset_sha256": header["dataset_checksums"],
        "label_dataset_sha256": header["dataset_checksums"].get("master_prices_v1_1.parquet"),
        "code_version": header["code_version"],
        "config_sha256": header["config_sha256"],
        "feature_bundle": run["feature_bundle"],
        "feature_registry_sha256": context.registry_sha256,
        "research_hypothesis_ids": _bundle_hypotheses(
            context.registry, context.bundles[run["feature_bundle"]]
        ),
        "research_hypotheses_sha256": context.hypotheses_sha256,
        "fold_definitions_sha256": context.fold_definitions_sha256,
        "folds": [fold["fold"] for fold in run["folds"]],
        "symbol": run["symbol"],
        "family": run["family"],
        "config_id": run["config_id"],
        "seed": run["seed"],
        "params": run["params"],
        "runtime_seconds": run["runtime_seconds"],
        "status": run["status"],
        "failure": run["failure"],
        "metrics": run["seed_metrics"],
        "fold_metrics": run["folds"],
        "sample_key_parity": run["sample_key_parity"],
        "fit_scope_violations": run["fit_scope_violations"],
        "warnings": run["warnings"],
        "artifact_sha256": {"model": None, "oof": oof_sha256},
        "model_persisted": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }


def write_experiments(run_dir: Path, records: list[dict[str, Any]]) -> Path:
    path = run_dir / "experiments.jsonl"
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
    return path


# --------------------------------------------------------------------------------- D5


def _bundle_hypotheses(registry: list[dict[str, Any]], columns: Sequence[str]) -> list[str]:
    lookup = {entry["name"]: entry["hypothesis_ids"] for entry in registry}
    return sorted({item for name in columns for item in lookup.get(name, [])})


def run_d5(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Screen every bundle with Ridge and GradientBoosting on the four anchored train folds."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d5_bundle_screen")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    demoted = _latest_demotions(repo_root)
    effective = effective_bundles(demoted)
    registry = feature_registry(repo_root)
    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    windows = fold_windows(_anchored_folds(sorted(frame["trade_date"].unique())))
    symbols = sorted(frame["symbol"].unique())
    metric_freeze = _read_latest(repo_root, "f8_baselines", "metric_freeze.json")
    if metric_freeze["status"] != "FROZEN":
        raise TrainingError("F8 metrics are not frozen; the screen has no fixed yardstick")
    mase_scale = metric_freeze["mase_scale"]
    fold_definitions_sha256 = sha256_file(
        _latest_artifact(repo_root, "f5_split_seal", "fold_definitions.json")
    )
    registry_sha256 = _read_latest(repo_root, "d1_registry", "registry_validation.json")["registry_sha256"]

    runs: list[dict[str, Any]] = []
    trials: list[dict[str, Any]] = []

    def screen(bundle: str, stage: str) -> None:
        for symbol in symbols:
            for family, config in SCREEN_CONFIGS.items():
                seed_runs = [
                    run_trial(
                        frame, windows, symbol=symbol, family=family, bundle=bundle,
                        columns=effective[bundle], config=config, seed=seed,
                        mase_scale=float(mase_scale[symbol]),
                    )
                    for seed in config["seeds"]
                ]
                runs.extend(seed_runs)
                trials.append(
                    {
                        "stage": stage,
                        "symbol": symbol,
                        "family": family,
                        "feature_bundle": bundle,
                        "config_id": config["config_id"],
                        "n_features": len(effective[bundle]),
                        "seeds": list(config["seeds"]),
                        "research_hypothesis_ids": _bundle_hypotheses(registry, effective[bundle]),
                        **trial_summary(seed_runs),
                    }
                )

    for bundle in SCREEN_BUNDLES:
        screen(bundle, "bundle_screen")

    screened = {
        symbol: sum(1 for trial in trials if trial["symbol"] == symbol) for symbol in symbols
    }
    phenomenon = phenomenon_conditions(repo_root, screened, effective)
    phenomenon["evaluated_at"] = created_at_utc()
    if phenomenon["passes"]:
        for bundle in PHENOMENON_BUNDLES:
            screen(bundle, "phenomenon_block")

    oof = pd.concat([run.pop("oof") for run in runs if run["oof"] is not None], ignore_index=True)
    oof = oof.sort_values(["feature_bundle", "family", "seed", "symbol", "trade_date"],
                          kind="mergesort").reset_index(drop=True)
    oof_path = run_dir / "oof_predictions.parquet"
    oof.to_parquet(oof_path, index=False)
    oof_sha256 = sha256_file(oof_path)

    header = _header(
        repo_root, sha256_file(paths.config_path), run_dir.name, "d5_bundle_screen",
        created_at_utc(), _dataset_checksums(checksums),
    )
    context = log_context(repo_root, header, run_dir.name, effective, registry, registry_sha256,
                          fold_definitions_sha256)
    records = [experiment_record(run, context, oof_sha256) for run in runs]
    experiments_path = write_experiments(run_dir, records)

    parity_ok = all(item["equal"] for run in runs for item in run["sample_key_parity"])
    scope_ok = not any(run["fit_scope_violations"] for run in runs)
    failed = [run for run in runs if run["status"] == "failed"]
    alarms = [trial for trial in trials if trial.get("leakage_alarm_s10")]
    status = "PASS" if parity_ok and scope_ok and not failed and not alarms else "FAIL"
    metrics_path = run_dir / "screen_metrics.json"
    atomic_write_json(
        metrics_path,
        {
            **header,
            "status": status,
            "screen_configs": SCREEN_CONFIGS,
            "bundles_screened": [trial["feature_bundle"] for trial in trials],
            "effective_bundle_sizes": {name: len(cols) for name, cols in effective.items()},
            "pre_registered_bundle_sizes": {name: len(cols) for name, cols in BUNDLES.items()},
            "demoted_features": demoted,
            "mase_scale": mase_scale,
            "mase_scale_source": "frozen at F8; never recomputed here",
            "phenomenon_block": phenomenon,
            "trials": trials,
            "trials_per_symbol": {
                symbol: sum(1 for trial in trials if trial["symbol"] == symbol) for symbol in symbols
            },
            "runs_logged": len(runs),
            "runs_failed": len(failed),
            "sample_key_parity_all_equal": parity_ok,
            "fit_scope_clean": scope_ok,
            "leakage_alarms_s10": [
                {"symbol": item["symbol"], "family": item["family"],
                 "feature_bundle": item["feature_bundle"],
                 "median_skill_vs_b1": item["median_skill_vs_b1"]}
                for item in alarms
            ],
            "experiments_path": str(experiments_path),
            "experiments_sha256": sha256_file(experiments_path),
            "oof_predictions_path": str(oof_path),
            "oof_predictions_sha256": oof_sha256,
            "oof_rows": int(len(oof)),
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    scope_path = run_dir / "fit_scope_proof.json"
    atomic_write_json(
        scope_path,
        {
            **header,
            "status": "PASS" if scope_ok else "FAIL",
            "check": 18,
            "scope": "every fit performed by the bundle screen itself, recorded from inside the "
                     "pipeline; v2_06 proves the same contract on a DummyRegressor head",
            "runs_checked": len(runs),
            "violations": [
                {"experiment_id": record["experiment_id"], "violations": record["fit_scope_violations"]}
                for record in records if record["fit_scope_violations"]
            ],
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    return {
        "overall_status": status,
        "run_dir": str(run_dir),
        "artifacts": [str(metrics_path), str(experiments_path), str(oof_path), str(scope_path)],
    }


# --------------------------------------------------------------------------------- D6


def _skill_table(trials: list[dict[str, Any]], symbol: str) -> dict[str, dict[str, Any]]:
    """Per bundle: the max median skill over the two screen families, and the folds behind it."""
    table: dict[str, dict[str, Any]] = {}
    for trial in trials:
        if trial["symbol"] != symbol or trial["status"] != "ok":
            continue
        bundle = trial["feature_bundle"]
        entry = table.setdefault(bundle, {"by_family": {}, "n_features": trial["n_features"]})
        entry["by_family"][trial["family"]] = {
            "median_skill": trial["median_skill_vs_b1"],
            "fold_median_skill": trial["fold_median_skill"],
            "gate3": trial["gate3"]["status"],
        }
    for entry in table.values():
        best = max(entry["by_family"], key=lambda name: entry["by_family"][name]["median_skill"])
        entry["best_family"] = best
        entry["median_skill"] = entry["by_family"][best]["median_skill"]
        entry["fold_median_skill"] = entry["by_family"][best]["fold_median_skill"]
        entry["gate3"] = entry["by_family"][best]["gate3"]
    return table


def _keep_step(table: dict[str, Any], smaller: str, larger: str) -> dict[str, Any]:
    """Section 15.3: a bigger bundle is kept only on a stable train-CV gain."""
    delta = table[larger]["median_skill"] - table[smaller]["median_skill"]
    folds = sorted(table[smaller]["fold_median_skill"])
    worse = [
        fold for fold in folds
        if table[larger]["fold_median_skill"][fold] < table[smaller]["fold_median_skill"][fold]
    ]
    return {
        "from": smaller,
        "to": larger,
        "delta_median_skill": _number(delta),
        "delta_passes": delta >= KEEP_MARGIN,
        "folds_worse": worse,
        "folds_worse_count": len(worse),
        "folds_worse_passes": len(worse) <= 1,
        "keep": delta >= KEEP_MARGIN and len(worse) <= 1,
    }


def decide_bundle(table: dict[str, dict[str, Any]], nulls_pass: bool) -> dict[str, Any]:
    """Walk the cumulative chain, then apply section 12.12 and the simplicity tie-break."""
    chain = [
        _keep_step(table, smaller, larger)
        for smaller, larger in zip(SCREEN_BUNDLES, SCREEN_BUNDLES[1:], strict=False)
        if smaller in table and larger in table
    ]
    chain_winner = SCREEN_BUNDLES[0]
    for step in chain:
        if not step["keep"]:
            break
        chain_winner = step["to"]

    candidates = [chain_winner]
    f4_step = None
    if "BUNDLE_F4" in table and "BUNDLE_F3" in table:
        f4_step = _keep_step(table, "BUNDLE_F3", "BUNDLE_F4")
        f4_step["null_tests_pass"] = nulls_pass
        f4_step["keep"] = f4_step["keep"] and nulls_pass
        if f4_step["keep"]:
            candidates.append("BUNDLE_F4")
    if "BUNDLE_FOCUS" in table:
        candidates.append("BUNDLE_FOCUS")
    candidates = sorted(set(candidates))

    best = max(candidates, key=lambda name: table[name]["median_skill"])
    within = [
        name for name in candidates
        if table[name]["median_skill"] >= table[best]["median_skill"] - SIMPLICITY_MARGIN
    ]
    selected = min(within, key=lambda name: (table[name]["n_features"], name))
    return {
        "chain": chain,
        "chain_winner": chain_winner,
        "phenomenon_step_f3_to_f4": f4_step,
        "candidates": candidates,
        "best_by_skill": best,
        "within_simplicity_margin": within,
        "selected_bundle": selected,
        "selected_n_features": table[selected]["n_features"],
        "selected_median_skill": table[selected]["median_skill"],
        "selected_gate3": table[selected]["gate3"],
        "reason": f"chain kept {chain_winner}; among {candidates} the best skill is {best} and "
                  f"{selected} sits within {SIMPLICITY_MARGIN} of it with the fewest features",
    }


def run_d6(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Choose one bundle per symbol from performance, fold stability and simplicity."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d6_bundle_decision")
    repo_root = Path(repo_root).resolve()
    screen = _read_latest(repo_root, "d5_bundle_screen", "screen_metrics.json")
    trials = screen["trials"]
    nulls_pass = screen["phenomenon_block"]["conditions"]["4_null_tests_pass_for_block_features"]["passes"]
    symbols = sorted({trial["symbol"] for trial in trials})

    decisions = {}
    for symbol in symbols:
        table = _skill_table(trials, symbol)
        decisions[symbol] = {"skill_table": table, **decide_bundle(table, nulls_pass)}

    any_gate3 = [
        trial for trial in trials if trial["status"] == "ok" and trial["gate3"]["status"] == "PASS"
    ]
    header = _header(
        repo_root, sha256_file(repository_paths(repo_root).config_path), run_dir.name,
        "d6_bundle_decision", created_at_utc(), _dataset_checksums(checksums),
    )
    payload = {
        **header,
        "status": "PASS",
        "decision_rule": {
            "chain": "section 15.3 -- keep the larger cumulative bundle only when median skill "
                     f"rises by >= {KEEP_MARGIN} and no more than one fold gets worse",
            "phenomenon": "section 12.12 -- BUNDLE_F4 additionally requires that every feature "
                          "still in it rejected its mechanical nulls",
            "simplicity": f"section 15.3 -- among candidates within {SIMPLICITY_MARGIN} of the "
                          "best skill, the bundle with the fewest features wins",
            "family_aggregation": "a bundle's skill is the better of the two screen families; the "
                                  "screen asks whether the feature set carries signal at all, and "
                                  "family selection is D8's decision. Per-family numbers are kept "
                                  "in skill_table.by_family so a reader can see whether they agreed.",
            "family_aggregation_is_an_interpretation": True,
        },
        "screen_run_id": screen["run_id"],
        "decisions": decisions,
        "selected_bundle": {symbol: item["selected_bundle"] for symbol, item in decisions.items()},
        "gate3_passing_trials": [
            {"symbol": item["symbol"], "family": item["family"],
             "feature_bundle": item["feature_bundle"],
             "median_skill_vs_b1": item["median_skill_vs_b1"]}
            for item in any_gate3
        ],
        "no_trial_passes_gate3": not any_gate3,
        "b1_fallback_note": "section 16.4 -- if no candidate clears every gate the reported result "
                            "is B1. Gate 3 here is measured on train folds; the acceptance decision "
                            "itself is still taken once, on validation, in C4.",
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    path = run_dir / "bundle_decision.json"
    atomic_write_json(path, payload)
    return {"overall_status": "PASS", "run_dir": str(run_dir), "artifacts": [str(path)]}


# --------------------------------------------------------------------------------- D7


def run_d7(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Audit the trial log: every run recorded, budget respected, stop rules evaluated."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d7_experiment_log")
    repo_root = Path(repo_root).resolve()
    screen = _read_latest(repo_root, "d5_bundle_screen", "screen_metrics.json")
    decision = _read_latest(repo_root, "d6_bundle_decision", "bundle_decision.json")
    experiments_path = _latest_artifact(repo_root, "d5_bundle_screen", "experiments.jsonl")
    records = [
        json.loads(line) for line in experiments_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]

    required_fields = {
        "experiment_id", "dataset_version", "dataset_sha256", "label_dataset_sha256",
        "code_version", "config_sha256", "feature_bundle", "feature_registry_sha256",
        "research_hypothesis_ids", "research_hypotheses_sha256", "fold_definitions_sha256",
        "folds", "seed", "params", "runtime_seconds", "status", "metrics", "artifact_sha256",
        "validation_values_accessed", "test_values_accessed",
    }
    incomplete = [
        record["experiment_id"] for record in records if required_fields - set(record)
    ]
    duplicate_ids = len({record["experiment_id"] for record in records}) != len(records)

    per_symbol = screen["trials_per_symbol"]
    block_ran = screen["phenomenon_block"]["passes"]
    spent = {
        symbol: {
            "bundle_screen": TRIAL_BUDGET["bundle_screen"],
            "phenomenon_block": TRIAL_BUDGET["phenomenon_block"] if block_ran else 0,
            "phenomenon_block_unspent": 0 if block_ran else TRIAL_BUDGET["phenomenon_block"],
            "used_total": count,
        }
        for symbol, count in per_symbol.items()
    }
    remaining = {
        symbol: TRIAL_CAP - item["used_total"] - (0 if block_ran else TRIAL_BUDGET["phenomenon_block"])
        for symbol, item in spent.items()
    }
    expected = TRIAL_BUDGET["bundle_screen"] + (TRIAL_BUDGET["phenomenon_block"] if block_ran else 0)
    budget_ok = all(count == expected for count in per_symbol.values())

    best_skill = max(
        (trial["median_skill_vs_b1"] for trial in screen["trials"] if trial["status"] == "ok"),
        default=None,
    )
    stop_rules = {
        "S1_all_four_pre_registered_bundles_used": all(
            bundle in screen["bundles_screened"] for bundle in SCREEN_BUNDLES
        ),
        "S4_gain_below_practical_threshold": best_skill is not None and best_skill < PRACTICAL_THRESHOLD,
        "S5_trial_cap_reached": all(value <= 0 for value in remaining.values()),
        "S10_skill_above_leakage_alarm": bool(screen["leakage_alarms_s10"]),
    }
    status = "PASS" if not incomplete and not duplicate_ids and budget_ok and not stop_rules[
        "S10_skill_above_leakage_alarm"
    ] else "FAIL"
    header = _header(
        repo_root, sha256_file(repository_paths(repo_root).config_path), run_dir.name,
        "d7_experiment_log", created_at_utc(), _dataset_checksums(checksums),
    )
    ledger_path = run_dir / "trial_budget_ledger.json"
    atomic_write_json(
        ledger_path,
        {
            **header,
            "status": "PASS" if budget_ok else "FAIL",
            "budget": TRIAL_BUDGET,
            "cap_per_symbol": TRIAL_CAP,
            "spent": spent,
            "remaining_per_symbol": remaining,
            "phenomenon_block_ran": block_ran,
            "unspent_block_rule": "section 14.3 -- unspent phenomenon trials are not returned to "
                                  "tuning; they stay unspent",
            "runs_logged": screen["runs_logged"],
            "runs_failed": screen["runs_failed"],
            "runs_counted_note": "the budget counts configurations; seeds 42/43/44 are replicates "
                                 "inside one gradient-boosting trial, and Ridge is deterministic",
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    audit_path = run_dir / "experiment_log_audit.json"
    atomic_write_json(
        audit_path,
        {
            **header,
            "status": status,
            "experiments_path": str(experiments_path),
            "experiments_sha256": sha256_file(experiments_path),
            "records": len(records),
            "records_incomplete": incomplete,
            "duplicate_experiment_ids": duplicate_ids,
            "schema_source": "section 14.4",
            "sample_key_parity_all_equal": screen["sample_key_parity_all_equal"],
            "fit_scope_clean": screen["fit_scope_clean"],
            "selected_bundle": decision["selected_bundle"],
            "no_trial_passes_gate3": decision["no_trial_passes_gate3"],
            "best_median_skill_vs_b1": best_skill,
            "stop_rules": stop_rules,
            "next_allowed_phase": "D8",
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    return {
        "overall_status": status,
        "run_dir": str(run_dir),
        "artifacts": [str(ledger_path), str(audit_path)],
    }


PHASES: dict[str, Callable[..., dict[str, Any]]] = {"d5": run_d5, "d6": run_d6, "d7": run_d7}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--phase", choices=sorted(PHASES) + ["all"], default="all")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    names = sorted(PHASES) if args.phase == "all" else [args.phase]
    results = {}
    for name in names:
        result = PHASES[name](args.repo_root, run_id=args.run_id)
        results[name] = result
        print(f"{name.upper()}: {result['overall_status']}", flush=True)
        if result["overall_status"] != "PASS":
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
