"""D8-D9 for Task 3 V2: family screen, pre-registered diagnostics, bounded tuning, primary freeze.

The search space is written to disk before the first family is scored, so the configurations
that tuning is allowed to try cannot be invented after the screen result is known. D9 then
freezes exactly one primary per symbol and hashes it, and nothing here reads validation or test.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import _anchored_folds, _dataset_checksums, _prepare_run
from .v2_05_features import (
    BUNDLES,
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
    feature_registry,
    load_inputs,
)
from .v2_06_preprocess import (
    TARGET,
    FitScopeJournal,
    as_model_matrix,
    build_pipeline,
    fold_windows,
    roundtrip_max_delta,
    scope_violations,
)
from .v2_07_train import (
    SCREEN_CONFIGS,
    TRIAL_BUDGET,
    TRIAL_CAP,
    TrainingError,
    _bundle_hypotheses,
    _latest_artifact,
    _number,
    _read_latest,
    build_estimator,
    experiment_record,
    log_context,
    run_trial,
    trial_summary,
    write_experiments,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


MAX_TUNED_FAMILIES = 2
MAX_CONFIGS_PER_FAMILY = 3
MAX_TUNING_TRIALS = 6
PRIMARY_TIE_MARGIN = 0.002          # section 16.4
SEEDS_STOCHASTIC = (42, 43, 44)
SEEDS_DETERMINISTIC = (42,)
BOOTSTRAP = {"method": "circular moving-block", "n_resamples": 2000, "block_length": 5,
             "seed": 42, "ci": "percentile 95%"}
ACCEPTANCE = {"gate1": "bootstrap CI lower bound of mean(|e_B1| - |e_model|) > 0",
              "gate2": "validation skill_vs_b1 >= 0.02",
              "gate3": "median (fold x seed) skill >= 0.02 AND fold-level median skill positive "
                       "in >= 3 of 4 folds AND std of per-seed median-fold skill <= 0.02",
              "gate4": "every hard check in section 17 PASS; checks 20, 21 and 23 are diagnostic",
              "fallback": "if no candidate clears every gate the reported result is B1"}

# Simplicity order for the section 16.4 tie-break, by the number of fitted parameters a family
# carries on 58-140 rows: a linear model, then boosted stumps, then a forest, then a net.
FAMILY_COMPLEXITY = {"ridge": 0, "gradient_boosting": 1, "random_forest": 2, "mlp": 3}

MLP_FIXED = {"activation": "relu", "solver": "adam", "learning_rate_init": 0.001,
             "max_iter": 2000, "early_stopping": False}

# Section 14.3: four families, one default configuration each, on the bundle D6 chose.
# Ridge and GradientBoosting reuse their D5 configurations exactly so the family screen
# reproduces the bundle screen and any drift shows up as a mismatch rather than a surprise.
FAMILY_SCREEN_CONFIGS: dict[str, dict[str, Any]] = {
    "ridge": {**SCREEN_CONFIGS["ridge"], "config_id": "family-ridge-a1"},
    "gradient_boosting": {**SCREEN_CONFIGS["gradient_boosting"], "config_id": "family-gb-d2-lr005"},
    "random_forest": {
        "config_id": "family-rf-leaf5-n300",
        "params": {"n_estimators": 300, "min_samples_leaf": 5, "max_features": 1.0},
        "seeds": SEEDS_STOCHASTIC,
        "deterministic": False,
        "rationale": "leaf floor of 5 on a 58-140 row fold-train; unrestricted leaves would "
                     "memorize single days",
    },
    "mlp": {
        "config_id": "family-mlp-64x32-a1",
        "params": {"hidden_layer_sizes": (64, 32), "alpha": 1.0, **MLP_FIXED},
        "seeds": SEEDS_STOCHASTIC,
        "deterministic": False,
        "rationale": "the largest architecture section 14.2 allows, with early_stopping=False "
                     "because a random holdout is not a chronological validation",
    },
}

# Frozen before any tuning result exists (section 14.3). Order is the order tuning consumes.
SEARCH_SPACE: dict[str, list[dict[str, Any]]] = {
    "ridge": [
        {"config_id": "tune-ridge-a10", "params": {"alpha": 10.0, "fit_intercept": False}},
        {"config_id": "tune-ridge-a100", "params": {"alpha": 100.0, "fit_intercept": False}},
        {"config_id": "tune-ridge-a0p1", "params": {"alpha": 0.1, "fit_intercept": False}},
    ],
    "gradient_boosting": [
        {"config_id": "tune-gb-lr002-n400-d2",
         "params": {"n_estimators": 400, "learning_rate": 0.02, "max_depth": 2, "subsample": 0.8}},
        {"config_id": "tune-gb-lr005-n200-d1",
         "params": {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 1, "subsample": 0.8}},
        {"config_id": "tune-gb-lr01-n100-d2",
         "params": {"n_estimators": 100, "learning_rate": 0.1, "max_depth": 2, "subsample": 0.8}},
    ],
    "random_forest": [
        {"config_id": "tune-rf-leaf10-n300",
         "params": {"n_estimators": 300, "min_samples_leaf": 10, "max_features": 1.0}},
        {"config_id": "tune-rf-leaf2-n300",
         "params": {"n_estimators": 300, "min_samples_leaf": 2, "max_features": 1.0}},
        {"config_id": "tune-rf-leaf5-sqrt",
         "params": {"n_estimators": 300, "min_samples_leaf": 5, "max_features": "sqrt"}},
    ],
    "mlp": [
        {"config_id": "tune-mlp-64x32-a10",
         "params": {"hidden_layer_sizes": (64, 32), "alpha": 10.0, **MLP_FIXED}},
        {"config_id": "tune-mlp-32-a1",
         "params": {"hidden_layer_sizes": (32,), "alpha": 1.0, **MLP_FIXED}},
        {"config_id": "tune-mlp-64x32-a100",
         "params": {"hidden_layer_sizes": (64, 32), "alpha": 100.0, **MLP_FIXED}},
    ],
}
SEARCH_SPACE_RATIONALE = (
    "alpha and leaf-size ladders move first toward more regularization, because a target with "
    "a third of its mass at exactly zero rewards shrinking toward B1; the low-regularization "
    "entry in each family is kept so the direction is tested rather than assumed"
)

POOLED_CONFIG = {
    "config_id": "pooled-ridge-a1",
    "params": {"alpha": 1.0, "fit_intercept": False},
    "seeds": SEEDS_DETERMINISTIC,
    "deterministic": True,
    "rationale": "section 8.3 pre-registered trial: the same Ridge with symbol as a one-hot "
                 "feature, fitted across both symbols and still scored one symbol at a time",
}
LEVEL_CONFIG = {
    "config_id": "level-ridge-a1",
    "params": {"alpha": 1.0, "fit_intercept": True},
    "seeds": SEEDS_DETERMINISTIC,
    "deterministic": True,
    "rationale": "section 6.5 diagnostic: Ridge on BUNDLE_F0 predicting official_close directly, "
                 "to show the extrapolation cost of a level parameterization. An intercept is "
                 "allowed here precisely because there is no baseline-centered target to shrink to",
}
# Section 6.5: the level model is a diagnostic and can never be promoted, whatever it scores.
INELIGIBLE_STAGES = ("price_level_diagnostic",)


def _serialisable(value: Any) -> Any:
    return list(value) if isinstance(value, tuple) else value


def _params_json(params: dict[str, Any]) -> dict[str, Any]:
    return {key: _serialisable(value) for key, value in params.items()}


# --------------------------------------------------------------------------------- D8


def run_d8(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Family screen, the two pre-registered diagnostics, and bounded tuning on the D6 bundle."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d8_candidates")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    decision = _read_latest(repo_root, "d6_bundle_decision", "bundle_decision.json")
    screen = _read_latest(repo_root, "d5_bundle_screen", "screen_metrics.json")
    selected: dict[str, str] = decision["selected_bundle"]
    demoted = _latest_demotions(repo_root)
    effective = effective_bundles(demoted)
    registry = feature_registry(repo_root)
    metric_freeze = _read_latest(repo_root, "f8_baselines", "metric_freeze.json")
    if metric_freeze["status"] != "FROZEN":
        raise TrainingError("F8 metrics are not frozen; selection has no fixed yardstick")
    mase_scale = metric_freeze["mase_scale"]

    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    windows = fold_windows(_anchored_folds(sorted(frame["trade_date"].unique())))
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "d8_candidates",
                     created_at_utc(), _dataset_checksums(checksums))

    # Written first, on purpose: after this point the tuning grid is a fact on disk.
    search_space_path = run_dir / "search_space.json"
    atomic_write_json(search_space_path, {
        **header,
        "status": "FROZEN",
        "frozen_at": created_at_utc(),
        "frozen_before_any_family_was_scored": True,
        "rationale": SEARCH_SPACE_RATIONALE,
        "max_tuned_families": MAX_TUNED_FAMILIES,
        "max_configs_per_family": MAX_CONFIGS_PER_FAMILY,
        "max_tuning_trials": MAX_TUNING_TRIALS,
        "ordered_space": {
            family: [{"config_id": item["config_id"], "params": _params_json(item["params"])}
                     for item in configs]
            for family, configs in SEARCH_SPACE.items()
        },
        "family_screen_configs": {
            family: {"config_id": config["config_id"], "params": _params_json(config["params"]),
                     "seeds": list(config["seeds"]), "rationale": config["rationale"]}
            for family, config in FAMILY_SCREEN_CONFIGS.items()
        },
        "validation_values_accessed": False,
        "test_values_accessed": False,
    })

    runs: list[dict[str, Any]] = []
    trials: list[dict[str, Any]] = []

    def trial(stage: str, symbol: str, family: str, bundle: str, config: dict[str, Any],
              **kwargs: Any) -> dict[str, Any]:
        columns = effective[bundle]
        seed_runs = [
            run_trial(frame, windows, symbol=symbol, family=family, bundle=bundle,
                      columns=columns, config=config, seed=seed,
                      mase_scale=float(mase_scale[symbol]), **kwargs)
            for seed in config["seeds"]
        ]
        runs.extend(seed_runs)
        entry = {
            "stage": stage,
            "symbol": symbol,
            "family": family,
            "feature_bundle": bundle,
            "config_id": config["config_id"],
            "params": _params_json(config["params"]),
            "n_features": len(columns),
            "seeds": list(config["seeds"]),
            "eligible_as_primary": stage not in INELIGIBLE_STAGES,
            "research_hypothesis_ids": _bundle_hypotheses(registry, columns),
            "convergence_warnings": sum(
                1 for run in seed_runs for item in run["warnings"] if "Convergence" in item
            ),
            **trial_summary(seed_runs),
        }
        trials.append(entry)
        return entry

    symbols = sorted(selected)
    for symbol in symbols:
        bundle = selected[symbol]
        for family, config in FAMILY_SCREEN_CONFIGS.items():
            trial("family_screen", symbol, family, bundle, config)
        trial("pooled_vs_separate", symbol, "ridge", bundle, POOLED_CONFIG,
              categorical=("symbol",), pooled=True)
        trial("price_level_diagnostic", symbol, "ridge", "BUNDLE_F0", LEVEL_CONFIG,
              target="official_close")

    # Tuning families come from the screen; the configurations came from disk before it ran.
    tuning_plan: dict[str, list[str]] = {}
    for symbol in symbols:
        ranked = sorted(
            (item for item in trials
             if item["symbol"] == symbol and item["stage"] == "family_screen"
             and item["status"] == "ok"),
            key=lambda item: (-item["median_skill_vs_b1"], FAMILY_COMPLEXITY[item["family"]]),
        )
        chosen = [item["family"] for item in ranked[:MAX_TUNED_FAMILIES]]
        tuning_plan[symbol] = chosen
        spent = 0
        for family in chosen:
            for config in SEARCH_SPACE[family][:MAX_CONFIGS_PER_FAMILY]:
                if spent >= MAX_TUNING_TRIALS:
                    break
                trial("tuning", symbol, family, selected[symbol],
                      {**config, "seeds": SEEDS_DETERMINISTIC if family == "ridge"
                       else SEEDS_STOCHASTIC})
                spent += 1

    oof = pd.concat([run.pop("oof") for run in runs if run["oof"] is not None], ignore_index=True)
    oof = oof.sort_values(["config_id", "family", "seed", "symbol", "trade_date"],
                          kind="mergesort").reset_index(drop=True)
    oof_path = run_dir / "oof_predictions.parquet"
    oof.to_parquet(oof_path, index=False)
    oof_sha256 = sha256_file(oof_path)

    context = log_context(
        repo_root, header, run_dir.name, effective, registry,
        _read_latest(repo_root, "d1_registry", "registry_validation.json")["registry_sha256"],
        sha256_file(_latest_artifact(repo_root, "f5_split_seal", "fold_definitions.json")),
    )
    records = [experiment_record(run, context, oof_sha256) for run in runs]
    experiments_path = write_experiments(run_dir, records)

    # The family screen re-runs the two D5 families on the chosen bundle; they must land on the
    # same number, which is a determinism check that costs nothing.
    reproduced = []
    for symbol in symbols:
        for family in ("ridge", "gradient_boosting"):
            before = next(
                item["median_skill_vs_b1"] for item in screen["trials"]
                if item["symbol"] == symbol and item["family"] == family
                and item["feature_bundle"] == selected[symbol]
            )
            after = next(
                item["median_skill_vs_b1"] for item in trials
                if item["symbol"] == symbol and item["family"] == family
                and item["stage"] == "family_screen"
            )
            reproduced.append({"symbol": symbol, "family": family, "d5": before, "d8": after,
                               "identical": before == after})

    per_symbol = {symbol: sum(1 for item in trials if item["symbol"] == symbol)
                  for symbol in symbols}
    expected = (TRIAL_BUDGET["family_screen"] + TRIAL_BUDGET["pooled_vs_separate"]
                + TRIAL_BUDGET["price_level_diagnostic"] + MAX_TUNING_TRIALS)
    budget_ok = all(count <= expected for count in per_symbol.values())
    cap_ok = all(screen["trials_per_symbol"][symbol] + count <= TRIAL_CAP
                 for symbol, count in per_symbol.items())
    parity_ok = all(item["equal"] for run in runs for item in run["sample_key_parity"])
    scope_ok = not any(run["fit_scope_violations"] for run in runs)
    failed = [run for run in runs if run["status"] == "failed"]
    alarms = [item for item in trials if item.get("leakage_alarm_s10")]
    status = "PASS" if (budget_ok and cap_ok and parity_ok and scope_ok and not alarms
                        and all(item["identical"] for item in reproduced)) else "FAIL"

    metrics_path = run_dir / "selection_metrics.json"
    atomic_write_json(metrics_path, {
        **header,
        "status": status,
        "selected_bundle": selected,
        "bundle_decision_run_id": decision["run_id"],
        "tuning_families": tuning_plan,
        "tuning_selection_rule": f"the best {MAX_TUNED_FAMILIES} families by family-screen median "
                                 "skill; ties break toward the simpler family",
        "trials": trials,
        "trials_this_phase_per_symbol": per_symbol,
        "trials_previous_phase_per_symbol": screen["trials_per_symbol"],
        "trial_cap_per_symbol": TRIAL_CAP,
        "budget_within_phase_allowance": budget_ok,
        "budget_within_cap": cap_ok,
        "runs_logged": len(runs),
        "runs_failed": len(failed),
        "convergence_warnings_total": sum(item["convergence_warnings"] for item in trials),
        "d5_reproduction": reproduced,
        "sample_key_parity_all_equal": parity_ok,
        "fit_scope_clean": scope_ok,
        "leakage_alarms_s10": [
            {"symbol": item["symbol"], "family": item["family"], "stage": item["stage"],
             "median_skill_vs_b1": item["median_skill_vs_b1"]} for item in alarms
        ],
        "search_space_path": str(search_space_path),
        "search_space_sha256": sha256_file(search_space_path),
        "experiments_path": str(experiments_path),
        "experiments_sha256": sha256_file(experiments_path),
        "oof_predictions_path": str(oof_path),
        "oof_predictions_sha256": oof_sha256,
        "oof_rows": int(len(oof)),
        "validation_values_accessed": False,
        "test_values_accessed": False,
    })
    return {"overall_status": status, "run_dir": str(run_dir),
            "artifacts": [str(search_space_path), str(metrics_path), str(experiments_path),
                          str(oof_path)]}


# --------------------------------------------------------------------------------- D9


def choose_primary(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Section 16.4: best train-CV skill, and within 0.002 of it the simpler model wins."""
    best = max(candidates, key=lambda item: item["median_skill_vs_b1"])
    near = [item for item in candidates
            if item["median_skill_vs_b1"] >= best["median_skill_vs_b1"] - PRIMARY_TIE_MARGIN]
    return min(near, key=lambda item: (FAMILY_COMPLEXITY[item["family"]], item["n_features"],
                                       item["config_id"]))


def _slice_thresholds(frame: pd.DataFrame) -> dict[str, Any]:
    """Section 18.2 item 10: slice thresholds, computed from train and from nothing else."""
    out: dict[str, Any] = {}
    for symbol, group in frame.groupby("symbol"):
        out[str(symbol)] = {
            "by_volatility_terciles_pre_cutoff_realized_vol": [
                float(np.percentile(group["pre_cutoff_realized_vol"], 100 / 3)),
                float(np.percentile(group["pre_cutoff_realized_vol"], 200 / 3)),
            ],
            "by_large_gap_p90_abs_target_gap": float(np.percentile(group["target_gap"].abs(), 90)),
            "by_quiet_day_median_n_flat_bars": float(group["n_flat_bars_pre_cutoff"].median()),
            "n_train_rows": int(len(group)),
        }
    return out


def run_d9(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Freeze one primary per symbol, serialize it, and write the manifest before valid is opened."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d9_primary_freeze")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    selection = _read_latest(repo_root, "d8_candidates", "selection_metrics.json")
    screen = _read_latest(repo_root, "d5_bundle_screen", "screen_metrics.json")
    decision = _read_latest(repo_root, "d6_bundle_decision", "bundle_decision.json")
    baselines = _read_latest(repo_root, "f8_baselines", "baseline_metrics.json")
    metric_freeze = _read_latest(repo_root, "f8_baselines", "metric_freeze.json")
    preprocess_spec_path = _latest_artifact(repo_root, "d_preprocess", "preprocessing_spec.json")
    demoted = _latest_demotions(repo_root)
    effective = effective_bundles(demoted)

    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    symbols = sorted(selection["selected_bundle"])

    frozen: dict[str, Any] = {}
    model_checksums: dict[str, Any] = {}
    scopes: list[dict[str, Any]] = []
    for symbol in symbols:
        candidates = [item for item in selection["trials"]
                      if item["symbol"] == symbol and item["eligible_as_primary"]
                      and item["status"] == "ok"]
        if not candidates:
            raise TrainingError(f"no eligible primary candidate for {symbol}")
        primary = choose_primary(candidates)
        others = [item for item in candidates if item is not primary]
        challenger = max(others, key=lambda item: item["median_skill_vs_b1"]) if others else None

        columns = effective[primary["feature_bundle"]]
        leftover = sorted(set(columns) & set(demoted))
        if leftover:
            raise TrainingError(
                f"{symbol}: the primary bundle still carries features that failed their nulls: {leftover}"
            )

        pooled = primary["stage"] == "pooled_vs_separate"
        categorical = ("symbol",) if pooled else ()
        fit_rows = frame if pooled else frame[frame["symbol"] == symbol]
        params = {key: tuple(value) if key == "hidden_layer_sizes" else value
                  for key, value in primary["params"].items()}
        journal = FitScopeJournal()
        pipeline = build_pipeline(primary["family"], columns,
                                  build_estimator(primary["family"], params, 42), journal,
                                  categorical)
        matrix = as_model_matrix(fit_rows, columns, categorical)
        with journal.staged("fit"):
            pipeline.fit(matrix, fit_rows[TARGET].to_numpy(dtype=float))
        sample_dates = set(frame["trade_date"])
        violations = scope_violations(journal, sample_dates, set())
        scopes.append({"symbol": symbol, "rows": int(len(fit_rows)),
                       "min_trade_date": min(fit_rows["trade_date"]).isoformat(),
                       "max_trade_date": max(fit_rows["trade_date"]).isoformat(),
                       "violations": violations})
        if violations:
            raise TrainingError(f"{symbol}: the frozen primary was fitted outside the train sample")

        model_path = run_dir / f"primary_{symbol}.joblib"
        joblib.dump(pipeline, model_path)
        delta = roundtrip_max_delta(pipeline, matrix)
        if delta >= 1e-12:
            raise TrainingError(f"{symbol}: the serialized primary does not reproduce its predictions")
        model_checksums[symbol] = {
            "path": str(model_path), "sha256": sha256_file(model_path),
            "roundtrip_max_abs_delta": delta, "fit_rows": int(len(fit_rows)),
            "fit_scope": "train sample window only; validation and test are untouched",
        }
        frozen[symbol] = {
            "feature_bundle": primary["feature_bundle"],
            "n_features": primary["n_features"],
            "features": columns,
            "family": primary["family"],
            "config_id": primary["config_id"],
            "params": primary["params"],
            "stage": primary["stage"],
            "pooled": pooled,
            "seeds": primary["seeds"],
            "train_cv_median_skill_vs_b1": primary["median_skill_vs_b1"],
            "train_cv_gate3": primary["gate3"],
            "selection_rule": f"best train-CV median skill; within {PRIMARY_TIE_MARGIN} the "
                              "simpler family wins",
            "challenger": None if challenger is None else {
                "family": challenger["family"], "config_id": challenger["config_id"],
                "median_skill_vs_b1": challenger["median_skill_vs_b1"],
                "role": "diagnostic only; it cannot be used to choose or defend the validation result",
            },
        }

    gate3_passing = [item for item in selection["trials"] + screen["trials"]
                     if item["status"] == "ok" and item["gate3"]["status"] == "PASS"]
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "d9_primary_freeze",
                     created_at_utc(), _dataset_checksums(checksums))
    manifest_path = run_dir / "freeze_manifest.json"
    atomic_write_json(manifest_path, {
        **header,
        "status": "FROZEN",
        "frozen_at": created_at_utc(),
        "frozen_before_validation_access": True,
        "items": {
            "1_feature_bundle": {symbol: item["feature_bundle"] for symbol, item in frozen.items()},
            "2_primary_family": {symbol: item["family"] for symbol, item in frozen.items()},
            "3_primary_hyperparameters": {symbol: item["params"] for symbol, item in frozen.items()},
            "4_seeds": {"stochastic": list(SEEDS_STOCHASTIC),
                        "deterministic": list(SEEDS_DETERMINISTIC)},
            "5_preprocessing_specification": {
                "path": str(preprocess_spec_path), "sha256": sha256_file(preprocess_spec_path)},
            "6_baselines": {
                "definitions": baselines["baseline_definitions"],
                "frozen_train_cv_metrics": {
                    name: {symbol: value["median_fold_skill_vs_b1"]
                           for symbol, value in item.items()}
                    for name, item in baselines["baselines"].items()},
                "mase_scale": metric_freeze["mase_scale"]},
            "7_metric_implementation": {
                "frozen_at_f8": {"file": metric_freeze["implementation_file"],
                                 "sha256": metric_freeze["implementation_sha256"]},
                "screen_and_selection": {
                    "file": str(Path(__file__).with_name("v2_07_train.py")),
                    "sha256": sha256_file(Path(__file__).with_name("v2_07_train.py"))}},
            "8_bootstrap": BOOTSTRAP,
            "9_acceptance_thresholds": ACCEPTANCE,
            "10_slice_definitions": {
                "source": "section 20.1",
                "thresholds_from_train_only": _slice_thresholds(frame),
                "note": "by_last_bar_move needs no estimate because its boundaries are tick "
                        "counts; by_quiet_day reads n_flat_bars_pre_cutoff, which D3 demoted to "
                        "diagnostic and which therefore slices results without entering any model",
                "not_registered": ["by_zero_gap -- the train-CV split between target_gap == 0 and "
                                   "!= 0 is exploratory and is deliberately not frozen here"]},
        },
        "primary": frozen,
        "model_checksums": model_checksums,
        "fit_scope": scopes,
        "demoted_features_absent_from_primary": True,
        "no_trial_passes_gate3_on_train": not gate3_passing,
        "expected_outcome_note": "no candidate cleared Gate 3 on train folds; section 16.4 makes "
                                 "B1 the reported result unless validation says otherwise, and "
                                 "section 18.4 fixes decision V-A in that case",
        "bundle_decision_run_id": decision["run_id"],
        "selection_run_id": selection["run_id"],
        "validation_values_accessed": False,
        "test_values_accessed": False,
    })
    checksums_path = run_dir / "model_checksums.json"
    atomic_write_json(checksums_path, {**header, "status": "PASS", "models": model_checksums,
                                       "validation_values_accessed": False,
                                       "test_values_accessed": False})
    return {"overall_status": "FROZEN", "run_dir": str(run_dir),
            "artifacts": [str(manifest_path), str(checksums_path),
                          *[item["path"] for item in model_checksums.values()]]}


PHASES: dict[str, Callable[..., dict[str, Any]]] = {"d8": run_d8, "d9": run_d9}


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
        if result["overall_status"] not in {"PASS", "FROZEN"}:
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
