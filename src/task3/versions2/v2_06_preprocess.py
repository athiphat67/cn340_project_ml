"""D preprocessing for Task 3 V2: the fitted pipeline and its fit-scope proof.

Section 13 forbids any transform outside a Pipeline, and check 18 of section 17.1 asks
a question no specification file can answer on its own: which trade dates did each
transformer actually see when it was fitted. The probe in this module answers it from
inside the pipeline, so the artifact is a recording of what happened rather than a
restatement of what was intended.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import _anchored_folds, _dataset_checksums, _prepare_run
from .v2_05_features import (
    BUNDLES,
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
    load_inputs,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


KEY = ["symbol", "trade_date"]
TARGET = "target_gap"
SCALED_FAMILIES = ("ridge", "mlp")
PASSTHROUGH_FAMILIES = ("gradient_boosting", "random_forest")
FAMILIES = SCALED_FAMILIES + PASSTHROUGH_FAMILIES
# One representative per branch of the section 13.1 table; the branch, not the family,
# is what the scope proof is about.
PROOF_FAMILIES = ("ridge", "gradient_boosting")
ROUNDTRIP_TOLERANCE = 1e-12


class NonFiniteFeatureError(RuntimeError):
    """Raised when a matrix reaching a transformer is not finite (section 13.2 rule 4)."""


class PreprocessingError(RuntimeError):
    """Raised when the pipeline contract itself is violated."""


# ------------------------------------------------------------------- fit-scope journal


_JOURNALS: dict[str, "FitScopeJournal"] = {}


class FitScopeJournal:
    """Records the trade dates reaching a pipeline, tagged by the caller's stage.

    The probe holds a token rather than the journal itself: sklearn's ``clone`` deep-copies
    non-estimator parameters, and a deep-copied journal would record into a detached object
    while the caller reads an empty one.
    """

    _counter = 0

    def __init__(self) -> None:
        FitScopeJournal._counter += 1
        self.token = f"fit-scope-{FitScopeJournal._counter:06d}"
        self.stage = "unset"
        self.records: list[dict[str, Any]] = []
        _JOURNALS[self.token] = self

    @contextmanager
    def staged(self, stage: str) -> Iterator["FitScopeJournal"]:
        previous, self.stage = self.stage, stage
        try:
            yield self
        finally:
            self.stage = previous

    def observe(self, step_name: str, call: str, frame: pd.DataFrame) -> None:
        dates = sorted({item for item in frame.index.get_level_values("trade_date")})
        symbols = sorted({item for item in frame.index.get_level_values("symbol")})
        self.records.append(
            {
                "stage": self.stage,
                "step": step_name,
                "call": call,
                "n_rows": int(len(frame)),
                "symbols": symbols,
                "n_trade_dates": len(dates),
                "min_trade_date": dates[0].isoformat() if dates else None,
                "max_trade_date": dates[-1].isoformat() if dates else None,
                "trade_dates": {item.isoformat() for item in dates},
            }
        )


def assert_finite(frame: pd.DataFrame) -> None:
    """Section 13.2 rule 4: a non-finite matrix raises; it is never quietly repaired."""
    numeric = frame.select_dtypes(include="number")
    if numeric.empty:
        return
    values = numeric.to_numpy(dtype=float)
    finite = np.isfinite(values)
    if finite.all():
        return
    offending = [
        column for column, ok in zip(numeric.columns, finite.all(axis=0), strict=True) if not ok
    ]
    raise NonFiniteFeatureError(
        f"non-finite values reached a transformer in columns {offending}; "
        "section 13.2 forbids imputing or zero-filling them"
    )


class FitScopeProbe(BaseEstimator, TransformerMixin):
    """Identity step that records what the transformers behind it are handed.

    Because the pipeline passes this step's output straight to the ColumnTransformer, what
    the probe records is exactly what the ColumnTransformer saw.
    """

    def __init__(self, step_name: str = "columns", journal_token: str | None = None) -> None:
        self.step_name = step_name
        self.journal_token = journal_token

    def fit(self, X: pd.DataFrame, y: Any = None) -> "FitScopeProbe":
        self._observe("fit", X)
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        self._observe("transform", X)
        return X

    def get_feature_names_out(self, input_features: Any = None) -> np.ndarray:
        return np.asarray(input_features, dtype=object)

    def __getstate__(self) -> dict[str, Any]:
        """Drop the journal token before pickling.

        The token names a journal that lives in this process only, so a reloaded pipeline could
        never record into it anyway. Leaving it in would also make the serialized model's
        checksum depend on how many journals the run happened to open, which would break the
        reproducibility contract of section 21.4 for an artifact that has to be hashed.
        """
        return {**super().__getstate__(), "journal_token": None}

    def _observe(self, call: str, X: pd.DataFrame) -> None:
        if not isinstance(X, pd.DataFrame):
            raise PreprocessingError("the fit-scope probe requires a keyed DataFrame")
        assert_finite(X)
        journal = _JOURNALS.get(self.journal_token or "")
        if journal is not None:
            journal.observe(self.step_name, call, X)


# ------------------------------------------------------------------------- pipeline


def as_model_matrix(
    frame: pd.DataFrame, columns: Sequence[str], categorical: Sequence[str] = ()
) -> pd.DataFrame:
    """Feature matrix keyed by ``(symbol, trade_date)`` so scope is carried, not asserted.

    ``categorical`` exists for the pre-registered pooled diagnostic of section 8.3 only; the
    predictive bundles are numeric throughout and pass an empty sequence.
    """
    keyed = frame.set_index(KEY)
    matrix = keyed[list(columns)].astype(float)
    for name in categorical:
        matrix[name] = keyed[name].astype(str) if name in keyed else keyed.index.get_level_values(name)
    if matrix.index.has_duplicates:
        raise PreprocessingError("duplicate (symbol, trade_date) keys in the model matrix")
    return matrix


def column_transformer(
    family: str, columns: Sequence[str], categorical: Sequence[str] = ()
) -> ColumnTransformer:
    """Section 13.1: RobustScaler for the scaled families, passthrough for the trees.

    There is no imputer in either branch. Rows that cannot be computed left the sample key
    set back in section 8.2, so an imputer here would silently readmit them. The categorical
    branch is only ever populated by the pooled diagnostic and carries the
    ``handle_unknown="ignore"`` that section 13.2 rule 5 requires.
    """
    if family in SCALED_FAMILIES:
        blocks = [("cont", RobustScaler(), list(columns))]
    elif family in PASSTHROUGH_FAMILIES:
        blocks = [("cont", "passthrough", list(columns))]
    else:
        raise PreprocessingError(f"unknown model family: {family!r}")
    if categorical:
        blocks.append(
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), list(categorical))
        )
    return ColumnTransformer(blocks)


def build_pipeline(
    family: str,
    columns: Sequence[str],
    estimator: BaseEstimator,
    journal: FitScopeJournal | None = None,
    categorical: Sequence[str] = (),
) -> Pipeline:
    return Pipeline(
        [
            ("scope", FitScopeProbe("columns", journal.token if journal else None)),
            ("columns", column_transformer(family, columns, categorical)),
            ("model", estimator),
        ]
    )


def roundtrip_max_delta(pipeline: Pipeline, matrix: pd.DataFrame) -> float:
    """Section 13.2 rule 6 / check 25: a reloaded pipeline must predict the same values."""
    before = np.asarray(pipeline.predict(matrix), dtype=float)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "pipeline.joblib"
        joblib.dump(pipeline, path)
        after = np.asarray(joblib.load(path).predict(matrix), dtype=float)
    return float(np.max(np.abs(before - after))) if before.size else 0.0


# ---------------------------------------------------------------------- scope proof


def scope_violations(
    journal: FitScopeJournal, fit_dates: set[date], predict_dates: set[date]
) -> list[dict[str, Any]]:
    """Check 18. A fit outside the fold-train window, or any fit at predict time, is a leak."""
    allowed = {
        "fit": {item.isoformat() for item in fit_dates},
        "predict": {item.isoformat() for item in predict_dates},
    }
    violations: list[dict[str, Any]] = []
    for record in journal.records:
        stage = record["stage"]
        if stage not in allowed:
            violations.append({"reason": "unstaged transformer call", "record": _public(record)})
            continue
        outside = sorted(record["trade_dates"] - allowed[stage])
        if outside:
            violations.append(
                {"reason": f"{stage} touched dates outside its window", "dates": outside[:10],
                 "n_outside": len(outside), "record": _public(record)}
            )
        if stage == "predict" and record["call"] == "fit":
            violations.append(
                {"reason": "a transformer was fitted while predicting", "record": _public(record)}
            )
    if not any(item["stage"] == "fit" and item["call"] == "fit" for item in journal.records):
        violations.append({"reason": "no fit was recorded; the scope probe was not live"})
    return violations


def _public(record: dict[str, Any]) -> dict[str, Any]:
    """The date set proves inclusion but does not belong in an artifact this size."""
    return {key: value for key, value in record.items() if key != "trade_dates"}


def fold_windows(folds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "fold": fold["fold"],
            "fit": {date.fromisoformat(item) for item in fold["fit_dates"]},
            "validation": {date.fromisoformat(item) for item in fold["validation_dates"]},
        }
        for fold in folds
    ]


def prove_fold_scope(
    frame: pd.DataFrame,
    columns: Sequence[str],
    family: str,
    symbol: str,
    window: dict[str, Any],
    estimator: BaseEstimator | None = None,
) -> tuple[dict[str, Any], Pipeline, pd.DataFrame]:
    """Fit one pipeline inside one fold and return the recorded scope alongside it."""
    rows = frame[frame["symbol"] == symbol]
    fit_rows = rows[rows["trade_date"].isin(window["fit"])]
    predict_rows = rows[rows["trade_date"].isin(window["validation"])]
    journal = FitScopeJournal()
    pipeline = build_pipeline(
        family, columns, DummyRegressor(strategy="mean") if estimator is None else estimator, journal
    )
    fit_matrix = as_model_matrix(fit_rows, columns)
    predict_matrix = as_model_matrix(predict_rows, columns)
    with journal.staged("fit"):
        pipeline.fit(fit_matrix, fit_rows[TARGET].to_numpy(dtype=float))
    with journal.staged("predict"):
        predicted = pipeline.predict(predict_matrix)
    violations = scope_violations(journal, window["fit"], window["validation"])
    scope = {
        "family": family,
        "symbol": symbol,
        "fold": window["fold"],
        "n_features": len(columns),
        "fit_rows": int(len(fit_rows)),
        "predict_rows": int(len(predict_rows)),
        "predictions": int(np.asarray(predicted).size),
        "transformer_calls": [_public(record) for record in journal.records],
        "violations": violations,
        "status": "PASS" if not violations else "FAIL",
    }
    return scope, pipeline, predict_matrix


def run_preprocess(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Prove the preprocessing contract on every bundle, fold and symbol before D5 uses it.

    The head is a DummyRegressor: this phase is an audit of scope, not a model trial, and it
    must not consume any of the trial budget in section 14.3.
    """
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d_preprocess")
    repo_root = Path(repo_root).resolve()
    demoted = _latest_demotions(repo_root)
    bundles = effective_bundles(demoted)
    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    windows = fold_windows(_anchored_folds(sorted(frame["trade_date"].unique())))

    scopes: list[dict[str, Any]] = []
    roundtrip: dict[str, Any] | None = None
    for bundle, columns in bundles.items():
        for family in PROOF_FAMILIES:
            for window in windows:
                for symbol in sorted(frame["symbol"].unique()):
                    scope, pipeline, matrix = prove_fold_scope(
                        frame, columns, family, symbol, window
                    )
                    scopes.append({"bundle": bundle, **scope})
                    if roundtrip is None and bundle == "BUNDLE_F3" and family == "ridge":
                        delta = roundtrip_max_delta(pipeline, matrix)
                        roundtrip = {
                            "bundle": bundle, "family": family, "symbol": symbol,
                            "fold": window["fold"], "max_abs_delta": delta,
                            "tolerance": ROUNDTRIP_TOLERANCE,
                            "status": "PASS" if delta < ROUNDTRIP_TOLERANCE else "FAIL",
                        }

    failed = [item for item in scopes if item["status"] == "FAIL"]
    status = "PASS" if not failed and roundtrip and roundtrip["status"] == "PASS" else "FAIL"
    header = _header(
        repo_root, sha256_file(repository_paths(repo_root).config_path), run_dir.name,
        "d_preprocess", created_at_utc(), _dataset_checksums(checksums),
    )
    spec_path = run_dir / "preprocessing_spec.json"
    atomic_write_json(
        spec_path,
        {
            **header,
            "status": status,
            "structure": "sklearn Pipeline([scope probe, ColumnTransformer, model]); "
                         "no transform happens outside it",
            "family_mapping": {
                family: {
                    "continuous": "RobustScaler" if family in SCALED_FAMILIES else "passthrough",
                    "categorical": "none in the predictive bundle",
                    "binary": "none in the predictive bundle",
                }
                for family in FAMILIES
            },
            "scaler_choice": "RobustScaler, not StandardScaler: the gap-derived features carry "
                             "outlier days that section 13.3 forbids removing",
            "imputer": None,
            "imputer_rationale": "section 13.2 rule 3 -- rows with an incomplete feature left the "
                                 "sample key set in section 8.2 and are never imputed back in",
            "outlier_policy": "no outlier day is dropped; scaling absorbs the effect and median "
                              "AE / p90 AE report it",
            "finite_precondition": "every matrix is asserted finite before fit and before "
                                   "transform; a violation raises NonFiniteFeatureError",
            "fit_scope_rule": "learned preprocessing is fitted inside fold-train only, refitted "
                              "per fold, and never fitted once and reused (section 13.2 rule 8)",
            "serialization_roundtrip": roundtrip,
            "effective_bundles": {name: len(columns) for name, columns in bundles.items()},
            "pre_registered_bundles": {name: len(columns) for name, columns in BUNDLES.items()},
            "demoted_features": demoted,
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    proof_path = run_dir / "fit_scope_proof.json"
    atomic_write_json(
        proof_path,
        {
            **header,
            "status": status,
            "check": 18,
            "check_statement": "min/max trade_date seen by each transformer lies inside "
                               "fold-train only",
            "method": "recorded from inside the pipeline by an identity probe placed ahead of "
                      "the ColumnTransformer; min/max are reported but the set of dates is what "
                      "is verified, so an interior fold-validation date cannot hide",
            "model_head": "DummyRegressor -- this phase audits scope and consumes no trial budget",
            "scopes_checked": len(scopes),
            "scopes_failed": len(failed),
            "scopes": scopes,
            "violations": [item for scope in failed for item in scope["violations"]],
            "validation_values_accessed": False,
            "test_values_accessed": False,
        },
    )
    return {
        "overall_status": status,
        "run_dir": str(run_dir),
        "artifacts": [str(spec_path), str(proof_path)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id")
    args = parser.parse_args()
    result = run_preprocess(args.repo_root, run_id=args.run_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
