"""Phase 6: freeze leakage-safe preprocessing for Task 3 model families.

This phase reads only the passing Phase 5 train/validation artifacts.  It proves
that every learned transformer is fitted on the permitted training partition,
while fold-validation and external validation are transform-only.

Run from the repository root::

    python -m src.task3.versions1.p06_preprocess
"""

from __future__ import annotations

import argparse
import hashlib
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

from .p00_config import (
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
)
from .p05_features import (
    CUTOFF_PROOF_FILENAME,
    FEATURE_BUNDLE_FILENAME,
    FEATURE_PHASE,
    FEATURE_REGISTRY_FILENAME,
    FEATURE_TRAIN_FILENAME,
    FEATURE_VALID_FILENAME,
    TEST_SEAL_FILENAME,
    WARMUP_FILENAME,
)
from .utils import (
    MANIFEST_FILENAME,
    build_run_manifest,
    file_sha256,
    json_bytes,
    load_json,
    write_new,
    write_run_manifest,
)


PREPROCESS_PHASE = "preprocess"
PHASE_SLUG = "phase-6-preprocessing"
PREPROCESSING_SPEC_FILENAME = "preprocessing_spec.json"
FIT_SCOPE_PROOF_FILENAME = "fit_scope_proof.json"
MODEL_FAMILIES = ("ridge", "mlp", "random_forest", "gradient_boosting")
SCALED_FAMILIES = frozenset({"ridge", "mlp"})
TREE_FAMILIES = frozenset({"random_forest", "gradient_boosting"})
FIT_PROOF_STRATEGIES = {
    "ridge_mlp": "ridge",
    "tree": "random_forest",
}
FROZEN_FOLDS = (
    {
        "fold": 1,
        "train_start": date(2016, 8, 25),
        "train_end": date(2017, 10, 18),
        "validation_start": date(2017, 10, 19),
        "validation_end": date(2018, 12, 17),
    },
    {
        "fold": 2,
        "train_start": date(2016, 8, 25),
        "train_end": date(2018, 12, 17),
        "validation_start": date(2018, 12, 18),
        "validation_end": date(2020, 2, 14),
    },
    {
        "fold": 3,
        "train_start": date(2016, 8, 25),
        "train_end": date(2020, 2, 14),
        "validation_start": date(2020, 2, 17),
        "validation_end": date(2021, 4, 21),
    },
    {
        "fold": 4,
        "train_start": date(2016, 8, 25),
        "train_end": date(2021, 4, 21),
        "validation_start": date(2021, 4, 22),
        "validation_end": date(2022, 6, 24),
    },
    {
        "fold": 5,
        "train_start": date(2016, 8, 25),
        "train_end": date(2022, 6, 24),
        "validation_start": date(2022, 6, 27),
        "validation_end": date(2023, 8, 25),
    },
)
REQUIRED_FEATURE_ARTIFACTS = (
    FEATURE_REGISTRY_FILENAME,
    FEATURE_BUNDLE_FILENAME,
    FEATURE_TRAIN_FILENAME,
    FEATURE_VALID_FILENAME,
    CUTOFF_PROOF_FILENAME,
    WARMUP_FILENAME,
    TEST_SEAL_FILENAME,
)


class PreprocessingError(ValueError):
    """Raised when Phase 6 inputs or fit scope violate the frozen protocol."""


def _registry_columns(
    registry: Sequence[Mapping[str, Any]],
) -> tuple[list[str], list[str]]:
    continuous = [
        str(item["name"])
        for item in registry
        if item.get("semantic_type") == "continuous"
    ]
    calendar = [
        str(item["name"])
        for item in registry
        if item.get("feature_class") == "calendar"
        and item.get("semantic_type") == "categorical"
    ]
    registered = {str(item["name"]) for item in registry}
    mapped = set(continuous) | set(calendar)
    if (not continuous and not calendar) or mapped != registered:
        missing = sorted(registered - mapped)
        raise PreprocessingError(
            "Registry semantic types do not map every feature: "
            f"continuous={len(continuous)} calendar={len(calendar)} missing={missing}"
        )
    return continuous, calendar


def build_pipeline(
    model_family: str,
    estimator: Any,
    *,
    registry: Sequence[Mapping[str, Any]] | None = None,
) -> Pipeline:
    """Build one model pipeline with the frozen family-specific transformations."""
    if model_family not in MODEL_FAMILIES:
        raise PreprocessingError(f"Unknown model family: {model_family!r}")
    if registry is None:
        from .p05_features import feature_registry

        resolved_registry = feature_registry()
    else:
        resolved_registry = list(registry)
    continuous, calendar = _registry_columns(resolved_registry)
    continuous_transformer: Any
    if model_family in SCALED_FAMILIES:
        continuous_transformer = RobustScaler()
    elif model_family in TREE_FAMILIES:
        continuous_transformer = "passthrough"
    else:  # Guarded by MODEL_FAMILIES; retained as a defensive exhaustiveness check.
        raise PreprocessingError(f"No preprocessing mapping for: {model_family!r}")
    transformers: list[tuple[str, Any, list[str]]] = []
    if continuous:
        transformers.append(("continuous", continuous_transformer, continuous))
    if calendar:
        transformers.append(
            (
                "calendar",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                calendar,
            )
        )
    preprocessor = ColumnTransformer(
        transformers=transformers,
        remainder="drop",
        verbose_feature_names_out=False,
    )
    return Pipeline(
        steps=[
            ("preprocess", preprocessor),
            ("model", clone(estimator)),
        ]
    )


def assert_no_nan(frame: pd.DataFrame, columns: Sequence[str]) -> None:
    """Reject missing or infinite model inputs; Phase 6 never imputes silently."""
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise PreprocessingError(f"Missing preprocessing columns: {missing}")
    values = frame[list(columns)].to_numpy(dtype="float64")
    invalid_count = int((~np.isfinite(values)).sum())
    if invalid_count:
        raise PreprocessingError(
            f"Preprocessing input contains {invalid_count} non-finite values"
        )


def fit_scope_proof(frame: pd.DataFrame, *, scope: str) -> dict[str, Any]:
    """Describe and hash the exact symbol/date rows used by one fit operation."""
    if frame.empty:
        raise PreprocessingError(f"Fit scope is empty: {scope}")
    if not {"symbol", "trade_date"} <= set(frame.columns):
        raise PreprocessingError("Fit scope proof requires symbol and trade_date")
    ordered = frame[["symbol", "trade_date"]].copy()
    ordered["trade_date"] = pd.to_datetime(ordered["trade_date"]).dt.date
    ordered = ordered.sort_values(["symbol", "trade_date"], kind="stable")
    if ordered.duplicated().any():
        raise PreprocessingError(f"Fit scope contains duplicate keys: {scope}")
    identity = "".join(
        f"{symbol}|{trade_date.isoformat()}\n"
        for symbol, trade_date in ordered.itertuples(index=False, name=None)
    ).encode("utf-8")
    return {
        "scope": scope,
        "row_count": int(len(ordered)),
        "symbols": sorted(str(value) for value in ordered["symbol"].unique()),
        "start_date": ordered["trade_date"].min().isoformat(),
        "end_date": ordered["trade_date"].max().isoformat(),
        "fit_index_sha256": hashlib.sha256(identity).hexdigest(),
    }


def latest_features_dir(output_root: Path) -> Path:
    """Return the newest passing-looking Phase 5 run directory by sortable RUN_ID."""
    candidates = sorted(
        directory
        for directory in (output_root / FEATURE_PHASE).glob("*")
        if (directory / MANIFEST_FILENAME).is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"No Phase 5 feature run found under {output_root}")
    return candidates[-1]


def _load_feature_inputs(
    config: Task3Config,
    features_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]], dict[str, str]]:
    manifest_path = features_dir / MANIFEST_FILENAME
    manifest = load_json(manifest_path)
    if manifest.get("status") != "PASS":
        raise PreprocessingError("Phase 6 requires a passing Phase 5 manifest")
    if (
        manifest.get("test_values_used") is not False
        or manifest.get("test_features_materialized") is not False
    ):
        raise PreprocessingError("Phase 5 manifest does not preserve the test seal")
    inputs: dict[str, str] = {str(manifest_path): file_sha256(manifest_path)}
    declared_outputs = manifest.get("outputs", {})
    for filename in REQUIRED_FEATURE_ARTIFACTS:
        path = features_dir / filename
        actual = file_sha256(path)
        if declared_outputs.get(filename) != actual:
            raise PreprocessingError(f"Phase 5 artifact checksum mismatch: {filename}")
        inputs[str(path)] = actual
    registry_payload = load_json(features_dir / FEATURE_REGISTRY_FILENAME)
    registry = registry_payload.get("features")
    if not isinstance(registry, list):
        raise PreprocessingError("Feature registry artifact has no feature list")
    bundle_spec = load_json(features_dir / FEATURE_BUNDLE_FILENAME)
    if bundle_spec.get("registry_sha256") != inputs[
        str(features_dir / FEATURE_REGISTRY_FILENAME)
    ]:
        raise PreprocessingError("Feature bundle spec is not linked to the registry checksum")
    cutoff_proof = load_json(features_dir / CUTOFF_PROOF_FILENAME)
    cutoff_checks = cutoff_proof.get("checks", {})
    if not cutoff_checks or not all(cutoff_checks.values()):
        raise PreprocessingError("Phase 5 cutoff proof contains a failed check")
    feature_checks = cutoff_proof.get("feature_checks", [])
    if len(feature_checks) != len(registry) or not all(
        item.get("passed") is True for item in feature_checks
    ):
        raise PreprocessingError("Phase 5 per-feature cutoff proof is incomplete or failed")
    test_seal = load_json(features_dir / TEST_SEAL_FILENAME)
    if (
        test_seal.get("test_values_used") is not False
        or test_seal.get("test_features_materialized") is not False
    ):
        raise PreprocessingError("Phase 5 test-seal attestation failed")
    train = pd.read_parquet(features_dir / FEATURE_TRAIN_FILENAME)
    valid = pd.read_parquet(features_dir / FEATURE_VALID_FILENAME)
    for frame in (train, valid):
        frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    feature_columns = [str(item["name"]) for item in registry]
    assert_no_nan(train, feature_columns)
    assert_no_nan(valid, feature_columns)
    test_start = config.evaluation_splits["test"]["start_date"]
    if train["trade_date"].max() >= test_start or valid["trade_date"].max() >= test_start:
        raise PreprocessingError("Phase 6 feature input contains test rows")
    return train, valid, registry, inputs


def _date_window(
    frame: pd.DataFrame,
    *,
    start: date,
    end: date,
) -> pd.DataFrame:
    return frame.loc[
        (frame["trade_date"] >= start) & (frame["trade_date"] <= end)
    ].copy().reset_index(drop=True)


def _fit_and_transform_proof(
    *,
    fit_frame: pd.DataFrame,
    transform_frame: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    model_family: str,
    strategy: str,
    scope: str,
    transform_label: str,
) -> dict[str, Any]:
    feature_columns = [str(item["name"]) for item in registry]
    if transform_frame.empty:
        raise PreprocessingError(f"Transform scope is empty: {transform_label}")
    assert_no_nan(fit_frame, feature_columns)
    assert_no_nan(transform_frame, feature_columns)
    pipeline = build_pipeline(
        model_family,
        DummyRegressor(strategy="mean"),
        registry=registry,
    )
    pipeline.fit(fit_frame[feature_columns], fit_frame["target_delta"])
    transformed = pipeline.named_steps["preprocess"].transform(
        transform_frame[feature_columns]
    )
    if not np.isfinite(np.asarray(transformed, dtype="float64")).all():
        raise PreprocessingError(f"Transform produced non-finite values for {scope}")
    transformed_prediction = pipeline.predict(transform_frame[feature_columns])
    if len(transformed_prediction) != len(transform_frame):
        raise PreprocessingError(f"Transform row count changed for {scope}")
    proof = fit_scope_proof(fit_frame, scope=scope)
    proof.update(
        {
            "strategy": strategy,
            "model_family_probe": model_family,
            "transform_scope": transform_label,
            "transform_row_count": int(len(transform_frame)),
            "transform_start_date": transform_frame["trade_date"].min().isoformat(),
            "transform_end_date": transform_frame["trade_date"].max().isoformat(),
            "transformed_column_count": int(transformed.shape[1]),
        }
    )
    return proof


def _outlier_diagnostic(train: pd.DataFrame) -> dict[str, Any]:
    """Count train-only extreme returns by a descriptive outer-fence rule."""
    by_symbol: dict[str, Any] = {}
    for symbol, frame in train.groupby("symbol", sort=True, observed=True):
        returns = frame["return_1"].astype("float64")
        q1 = float(returns.quantile(0.25))
        q3 = float(returns.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - 3.0 * iqr
        upper = q3 + 3.0 * iqr
        extreme_count = int(((returns < lower) | (returns > upper)).sum())
        by_symbol[str(symbol)] = {
            "train_rows": int(len(frame)),
            "outer_fence_multiplier": 3.0,
            "lower_bound": lower,
            "upper_bound": upper,
            "extreme_return_rows": extreme_count,
            "rows_retained": int(len(frame)),
        }
    return {
        "diagnostic_only": True,
        "definition": "Train-only Tukey outer fence on return_1: Q1-3*IQR to Q3+3*IQR.",
        "action": "retain_all_rows",
        "reason": (
            "Extreme moves may be real market events or unresolved corporate actions; "
            "Phase 6 does not trim, winsorize, or impute them."
        ),
        "by_symbol": by_symbol,
    }


def run_preprocessing(
    config: Task3Config,
    logger: logging.Logger,
    *,
    features_dir: Path | None = None,
) -> int:
    """Run Phase 6 fit-scope probes and write immutable preprocessing evidence."""
    started = datetime.now(UTC)
    source_dir = features_dir or latest_features_dir(config.paths.output_root)
    output_dir = config.output_dir(PREPROCESS_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    train, valid, registry, inputs = _load_feature_inputs(config, source_dir)
    symbols = sorted(str(value) for value in train["symbol"].unique())

    fold_fits: list[dict[str, Any]] = []
    for fold in FROZEN_FOLDS:
        fold_train = _date_window(
            train,
            start=fold["train_start"],
            end=fold["train_end"],
        )
        fold_validation = _date_window(
            train,
            start=fold["validation_start"],
            end=fold["validation_end"],
        )
        for symbol in symbols:
            symbol_train = fold_train.loc[fold_train["symbol"] == symbol].reset_index(drop=True)
            symbol_validation = fold_validation.loc[
                fold_validation["symbol"] == symbol
            ].reset_index(drop=True)
            for strategy, model_family in FIT_PROOF_STRATEGIES.items():
                proof = _fit_and_transform_proof(
                    fit_frame=symbol_train,
                    transform_frame=symbol_validation,
                    registry=registry,
                    model_family=model_family,
                    strategy=strategy,
                    scope=f"fold-{fold['fold']}-{symbol}-train",
                    transform_label=f"fold-{fold['fold']}-{symbol}-validation",
                )
                proof.update(
                    {
                        "fold": fold["fold"],
                        "symbol": symbol,
                        "validation_transform_only": True,
                    }
                )
                fold_fits.append(proof)

    final_train_fits: list[dict[str, Any]] = []
    for symbol in symbols:
        symbol_train = train.loc[train["symbol"] == symbol].reset_index(drop=True)
        symbol_valid = valid.loc[valid["symbol"] == symbol].reset_index(drop=True)
        for strategy, model_family in FIT_PROOF_STRATEGIES.items():
            proof = _fit_and_transform_proof(
                fit_frame=symbol_train,
                transform_frame=symbol_valid,
                registry=registry,
                model_family=model_family,
                strategy=strategy,
                scope=f"final-{symbol}-train",
                transform_label=f"external-{symbol}-valid",
            )
            proof.update(
                {
                    "symbol": symbol,
                    "valid_transform_only": True,
                }
            )
            final_train_fits.append(proof)

    continuous, calendar = _registry_columns(registry)
    preprocessing_spec = {
        "phase": PHASE_SLUG,
        "seed": config.seed,
        "feature_registry_sha256": inputs[
            str(source_dir / FEATURE_REGISTRY_FILENAME)
        ],
        "column_mapping": {
            "continuous": continuous,
            "calendar_categorical": calendar,
        },
        "transformations": {
            "ridge_mlp": "RobustScaler",
            "tree_continuous": "passthrough",
            "calendar": 'OneHotEncoder(handle_unknown="ignore")',
            "remainder": "drop",
        },
        "missing_policy": {
            "action": "fail",
            "imputation": None,
            "reason": "Phase 5 output must already be finite after warm-up.",
        },
        "outlier_policy": _outlier_diagnostic(train),
        "fit_policy": (
            "Fit scaler and encoder on each fold-train only; refit on full train once "
            "before transform-only external validation."
        ),
        "random_state_policy": (
            "Preprocessing is deterministic; every stochastic estimator supplied to "
            "build_pipeline must receive config.seed in Phase 7."
        ),
        "feature_selection": None,
        "test_values_used": False,
    }
    fit_scope = {
        "phase": PHASE_SLUG,
        "fold_protocol": [
            {
                key: value.isoformat() if isinstance(value, date) else value
                for key, value in fold.items()
            }
            for fold in FROZEN_FOLDS
        ],
        "fit_probe_estimator": "DummyRegressor(strategy='mean'); no metrics or selection",
        "fold_fits": fold_fits,
        "final_train_fits": final_train_fits,
        "test_values_used": False,
    }
    spec_path = output_dir / PREPROCESSING_SPEC_FILENAME
    proof_path = output_dir / FIT_SCOPE_PROOF_FILENAME
    write_new(spec_path, json_bytes(preprocessing_spec))
    write_new(proof_path, json_bytes(fit_scope))
    outputs = {
        PREPROCESSING_SPEC_FILENAME: file_sha256(spec_path),
        FIT_SCOPE_PROOF_FILENAME: file_sha256(proof_path),
    }
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            **inputs,
        },
        outputs=outputs,
        seed=config.seed,
        status="PASS",
        extra={
            "symbols": symbols,
            "feature_count": len(registry),
            "fold_fit_count": len(fold_fits),
            "final_train_fit_count": len(final_train_fits),
            "test_values_used": False,
            "test_features_materialized": False,
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=PASS folds=%s final_fits=%s manifest=%s elapsed_seconds=%.3f",
        PREPROCESS_PHASE,
        len(fold_fits),
        len(final_train_fits),
        manifest_path,
        elapsed,
    )
    print(spec_path)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus an optional Phase 5 artifact directory."""
    parser = build_arg_parser(__doc__ or "Task 3 preprocessing")
    parser.add_argument("--features-dir", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 6 preprocessing workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_preprocessing(config, logger, features_dir=args.features_dir)


if __name__ == "__main__":
    raise SystemExit(main())
