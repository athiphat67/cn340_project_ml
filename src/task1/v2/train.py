"""CLI entry point for the sealed-Test-safe Task 1 V2 development run."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
from typing import Sequence

import pandas as pd

from .contracts import load_v2_settings
from .data import load_v2_inputs
from .features import build_v2_features
from .reporting import write_run_artifacts
from .statistics import univariate_feature_diagnostics
from .validation import (
    fit_full_development_champion,
    permutation_importance_for_champions,
    run_nested_validation,
)


RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def run_development(
    *,
    daily_path: Path,
    intraday_path: Path,
    market_context_path: Path,
    experiment_path: Path,
    output_root: Path,
    run_id: str,
) -> Path:
    """Execute V2 through Development OOF evaluation; Test has no code path here."""

    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run_id may contain only letters, digits, dot, underscore and dash")
    settings = load_v2_settings(experiment_path)
    print("[1/6] Loading sources and applying the pre-Test boundary", flush=True)
    inputs = load_v2_inputs(
        daily_path=daily_path,
        intraday_path=intraday_path,
        market_context_path=market_context_path,
        settings=settings,
    )
    print("[2/6] Building cutoff-safe mathematical features", flush=True)
    features = build_v2_features(
        daily=inputs.daily,
        intraday=inputs.intraday,
        market_context=inputs.market_context,
        settings=settings,
    )
    available = set(features.feature_columns)
    for name, columns in settings.feature_profiles.items():
        missing = sorted(set(columns) - available)
        if missing:
            raise ValueError(f"Feature profile {name} is missing columns: {missing}")

    print("[3/6] Running block-permutation univariate diagnostics", flush=True)
    diagnostic_parts: list[pd.DataFrame] = []
    for symbol, group in features.frame.groupby("symbol", sort=True):
        diagnostics = univariate_feature_diagnostics(
            group,
            features.feature_columns,
            permutations=settings.validation.univariate_permutations,
            block_rows=settings.validation.bootstrap_block_rows,
            random_seed=settings.validation.random_seed + len(diagnostic_parts) * 1000,
        )
        diagnostics.insert(0, "symbol", symbol)
        diagnostic_parts.append(diagnostics)
    univariate = pd.concat(diagnostic_parts, ignore_index=True)

    print("[4/6] Running nested expanding walk-forward model selection", flush=True)
    validation = run_nested_validation(features.frame, settings)
    print("[5/6] Computing outer-fold importance and refitting frozen champions", flush=True)
    importance = permutation_importance_for_champions(
        features.frame, validation, settings
    )
    model_bundles: dict[str, tuple[object, dict[str, object]]] = {}
    for symbol, selection in validation.selection.items():
        model_bundles[symbol] = fit_full_development_champion(
            features.frame,
            symbol=symbol,
            settings=settings,
            selection=selection,
        )

    run_directory = output_root.resolve() / run_id
    print(f"[6/6] Writing reproducible artifacts to {run_directory}", flush=True)
    write_run_artifacts(
        run_directory=run_directory,
        run_id=run_id,
        settings=settings,
        inputs=inputs,
        feature_set=features,
        validation=validation,
        univariate=univariate,
        importance=importance,
        model_bundles=model_bundles,
    )
    for symbol, choice in sorted(validation.selection.items()):
        print(
            f"{symbol}: deployment_choice={choice['deployment_choice']}; "
            f"ML_BA={choice['ml_champion_primary_score']:.4f}; "
            f"baseline_BA={choice['baseline_primary_score']:.4f}; "
            f"promoted={choice['promoted_over_baseline']}",
            flush=True,
        )
    print("Sealed Test evaluated: False", flush=True)
    return run_directory


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-data", required=True, type=Path)
    parser.add_argument("--intraday-data", required=True, type=Path)
    parser.add_argument("--market-context-data", required=True, type=Path)
    parser.add_argument(
        "--experiment-config",
        type=Path,
        default=Path("src/task1/v2/experiment.yaml"),
    )
    parser.add_argument(
        "--output-root", type=Path, default=Path("result/task1")
    )
    parser.add_argument("--run-id", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)
    run_development(
        daily_path=arguments.daily_data,
        intraday_path=arguments.intraday_data,
        market_context_path=arguments.market_context_data,
        experiment_path=arguments.experiment_config,
        output_root=arguments.output_root,
        run_id=arguments.run_id,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
