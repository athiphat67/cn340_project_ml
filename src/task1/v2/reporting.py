"""Reproducible artifacts and concise evidence report for Task 1 V2."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from .contracts import V2Settings
from .data import V2Inputs
from .features import V2FeatureSet
from .validation import NestedValidationResult


def _json_default(value: Any) -> Any:
    if isinstance(value, (np.integer, np.floating)):
        return value.item()
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, default=_json_default) + "\n",
        encoding="utf-8",
    )


def save_model_bundle(
    path: Path,
    *,
    estimator: object,
    contract: dict[str, object],
    selection: dict[str, object],
) -> None:
    joblib.dump(
        {
            "estimator": estimator,
            "contract": contract,
            "selection": selection,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
        },
        path,
    )


def _format_percentage(value: object) -> str:
    return f"{100.0 * float(value):.2f}%"


def development_report(
    *,
    run_id: str,
    settings: V2Settings,
    feature_set: V2FeatureSet,
    validation: NestedValidationResult,
    univariate: pd.DataFrame,
    importance: pd.DataFrame,
) -> str:
    lines = [
        "# Task 1 V2 Development Report",
        "",
        f"Run ID: `{run_id}`  ",
        f"Status: `{settings.status}`  ",
        "Sealed Test evaluated: **No**",
        "",
        "## Protocol",
        "",
        f"- Development: `{settings.development.start_date.date()}` through "
        f"`{(settings.development.end_date_exclusive - pd.Timedelta(days=1)).date()}`.",
        f"- Required target source: `{settings.development.required_target_source}`.",
        f"- Outer validation: {settings.validation.outer_splits} expanding folds, "
        f"{settings.validation.outer_test_rows} rows per fold, "
        f"{settings.validation.gap_rows}-row gap.",
        f"- Inner tuning: {settings.validation.inner_splits} chronological folds.",
        f"- Primary metric: `{settings.validation.selection_metric}`.",
        "- Thresholds are selected from inner OOF predictions only.",
        "- Promotion requires a positive 95% moving-block-bootstrap lower bound, "
        "Holm-adjusted p <= 0.05, and convergence of every observed iterative fold.",
        "",
        "## Development coverage",
        "",
        "| Symbol | Rows | Start | End | Odd rate |",
        "|---|---:|---:|---:|---:|",
    ]
    for symbol, group in feature_set.frame.groupby("symbol", sort=True):
        lines.append(
            f"| {symbol} | {len(group)} | {group['trade_date'].min().date()} | "
            f"{group['trade_date'].max().date()} | {_format_percentage(group['target'].mean())} |"
        )
    lines.extend(
        [
            "",
            "## Honest OOF selection",
            "",
            "| Symbol | Strongest baseline | Baseline BA | ML champion | Selected features | ML weight | ML BA | "
            "Delta (95% CI) | Holm p | Promoted |",
            "|---|---|---:|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for symbol, choice in sorted(validation.selection.items()):
        lines.append(
            f"| {symbol} | {choice['strongest_baseline']} | "
            f"{_format_percentage(choice['baseline_primary_score'])} | "
            f"{choice['ml_champion_profile']} / {choice['ml_champion_model']} | "
            f"{float(choice['ml_champion_selected_feature_count_mean']):.1f} "
            f"[{int(choice['ml_champion_selected_feature_count_min'])}, "
            f"{int(choice['ml_champion_selected_feature_count_max'])}] | "
            f"{float(choice['ml_champion_blend_weight_mean']):.2f} "
            f"[{float(choice['ml_champion_blend_weight_min']):.2f}, "
            f"{float(choice['ml_champion_blend_weight_max']):.2f}] | "
            f"{_format_percentage(choice['ml_champion_primary_score'])} | "
            f"{float(choice['difference_vs_baseline']):+.4f} "
            f"[{float(choice['difference_ci_lower_95']):+.4f}, "
            f"{float(choice['difference_ci_upper_95']):+.4f}] | "
            f"{float(choice['p_value_holm']):.4f} | "
            f"{'Yes' if choice['promoted_over_baseline'] else 'No'} |"
        )
    lines.extend(
        [
            "",
            "A high score alone is not sufficient for promotion. If the confidence "
            "interval includes zero, the baseline remains the deployment choice even "
            "though the best ML candidate is saved for reproducibility.",
            "",
            "## Feature evidence",
            "",
            f"The pipeline constructed {len(feature_set.feature_columns)} features. "
            "Every feature has a formula, rationale, family and availability record in "
            "`feature_catalog.csv`.",
            "Feature selectors are fitted inside each chronological training fold. "
            "Selection frequencies across untouched outer folds are recorded in "
            "`feature_selection_stability.csv`.",
            "",
        ]
    )
    for symbol in sorted(feature_set.frame["symbol"].unique()):
        subset = univariate[univariate["symbol"] == symbol]
        significant = subset[subset["significant_holm_0_05"]]
        lines.append(
            f"- {symbol}: {len(significant)} of {len(subset)} univariate features "
            "pass the block-permutation Holm gate."
        )
    lines.extend(["", "Top outer-fold permutation importance:", ""])
    for symbol in sorted(importance["symbol"].unique()):
        top = importance[importance["symbol"] == symbol].head(8)
        rendered = ", ".join(
            f"`{row.feature}` ({row.importance_mean:+.4f})"
            for row in top.itertuples()
        )
        lines.append(f"- {symbol}: {rendered}")
    lines.extend(
        [
            "",
            "## Interpretation and limitations",
            "",
            "- The official close is determined in an auction after the 15:45 cutoff; "
            f"the available {settings.bar_minutes}-minute OHLCV data contain no auction order book.",
            "- Signed volume is explicitly a candle-direction proxy, not true order-flow imbalance.",
            f"- Direct {settings.bar_minutes}-minute timestamp, completion and volume semantics remain source assumptions, "
            "so results remain `PROVISIONAL_ONLY`.",
            "- The sealed Test window was not labeled, scored, tuned or used for selection by V2.",
            "- Final Test may be run once only after this model/feature contract is frozen and approved.",
            "",
        ]
    )
    return "\n".join(lines)


def write_run_artifacts(
    *,
    run_directory: Path,
    run_id: str,
    settings: V2Settings,
    inputs: V2Inputs,
    feature_set: V2FeatureSet,
    validation: NestedValidationResult,
    univariate: pd.DataFrame,
    importance: pd.DataFrame,
    model_bundles: dict[str, tuple[object, dict[str, object]]],
) -> None:
    run_directory.mkdir(parents=True, exist_ok=False)
    models_directory = run_directory / "models"
    models_directory.mkdir()
    feature_set.catalog.to_csv(run_directory / "feature_catalog.csv", index=False)
    feature_set.cutoff_audit.to_csv(run_directory / "cutoff_audit.csv", index=False)
    validation.predictions.to_csv(run_directory / "oof_predictions.csv", index=False)
    validation.candidate_metrics.to_csv(
        run_directory / "candidate_metrics.csv", index=False
    )
    validation.fold_search.to_csv(run_directory / "fold_search.csv", index=False)
    validation.feature_selection_stability.to_csv(
        run_directory / "feature_selection_stability.csv", index=False
    )
    validation.significance.to_csv(run_directory / "significance.csv", index=False)
    univariate.to_csv(
        run_directory / "univariate_feature_diagnostics.csv", index=False
    )
    importance.to_csv(run_directory / "permutation_importance.csv", index=False)
    write_json(run_directory / "selection.json", validation.selection)

    contracts: dict[str, object] = {}
    for symbol, (estimator, contract) in model_bundles.items():
        save_model_bundle(
            models_directory / f"{symbol.lower()}_ml_champion.joblib",
            estimator=estimator,
            contract=contract,
            selection=validation.selection[symbol],
        )
        contracts[symbol] = contract
    write_json(run_directory / "model_contracts.json", contracts)
    manifest = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": settings.status,
        "task": "Task 1 V2 close-tick parity classification",
        "development": {
            "start_date": settings.development.start_date.date().isoformat(),
            "end_date_exclusive": settings.development.end_date_exclusive.date().isoformat(),
            "required_target_source": settings.development.required_target_source,
            "rows_by_symbol": {
                str(symbol): int(count)
                for symbol, count in feature_set.frame["symbol"].value_counts().sort_index().items()
            },
        },
        "sealed_test": {
            "start_date": settings.development.sealed_test_start.date().isoformat(),
            "end_date_exclusive": settings.development.sealed_test_end_exclusive.date().isoformat(),
            "evaluated": False,
            "used_for_selection": False,
        },
        "inputs": {name: identity.to_dict() for name, identity in inputs.identities.items()},
        "feature_count": len(feature_set.feature_columns),
        "feature_profiles": {
            name: list(columns) for name, columns in settings.feature_profiles.items()
        },
        "feature_selectors": [
            dict(selector) for selector in settings.feature_selectors
        ],
        "models": {
            model.name: [dict(parameters) for parameters in model.parameter_grid]
            for model in settings.models
        },
        "validation": {
            "outer_splits": settings.validation.outer_splits,
            "outer_test_rows": settings.validation.outer_test_rows,
            "inner_splits": settings.validation.inner_splits,
            "gap_rows": settings.validation.gap_rows,
            "selection_metric": settings.validation.selection_metric,
            "bootstrap_repeats": settings.validation.bootstrap_repeats,
            "bootstrap_block_rows": settings.validation.bootstrap_block_rows,
            "blend_weights": list(settings.validation.blend_weights),
            "random_seed": settings.validation.random_seed,
        },
        "selection": validation.selection,
    }
    write_json(run_directory / "run_manifest.json", manifest)
    (run_directory / "DEVELOPMENT_REPORT.md").write_text(
        development_report(
            run_id=run_id,
            settings=settings,
            feature_set=feature_set,
            validation=validation,
            univariate=univariate,
            importance=importance,
        ),
        encoding="utf-8",
    )
