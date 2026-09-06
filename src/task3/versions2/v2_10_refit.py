"""C5 for Task 3 V2: the final artifact that the sealed test will be scored against.

Section 18.5 allows exactly one refit, on train plus validation, with every element of the
configuration unchanged. It also settles the other branch: when validation sends a symbol to
the B1 fallback there is no ML refit for that symbol, and saying so explicitly is part of the
artifact rather than an omission from it. Both branches are written here, and which one runs
is read out of ``selected_model.json`` -- never decided in this module.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import _dataset_checksums, _prepare_run
from .v2_05_features import (
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
)
from .v2_06_preprocess import (
    TARGET,
    FitScopeJournal,
    as_model_matrix,
    build_pipeline,
    roundtrip_max_delta,
    scope_violations,
)
from .v2_07_train import _latest_artifact, _number, _read_latest, build_estimator
from .v2_09_validate import (
    VALID_END_EXCLUSIVE,
    VALID_START,
    ValidationError,
    _frozen_primary,
    _test_artifacts,
    previous_close_map,
    read_bars,
    read_labels,
    runtime_environment,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


ROUNDTRIP_TOLERANCE = 1e-12
FROZEN_KEYS = ("feature_bundle", "family", "config_id", "params", "seeds", "pooled")


class RefitError(RuntimeError):
    """Raised when the refit would change something the freeze fixed."""


def fit_scope_frame(repo_root: Path) -> pd.DataFrame:
    """Train plus validation, with targets, which is the scope section 18.5 permits.

    ``drop_incomplete=True`` is correct here and wrong in C2: the refit is a supervised fit,
    so a row without a target is not a training row. C2 had to avoid the same call because
    letting the target decide the row set would have leaked it into the feature artifact.
    """
    bars = read_bars(repo_root, VALID_END_EXCLUSIVE)
    labels = read_labels(repo_root, VALID_END_EXCLUSIVE)
    prev_close = previous_close_map(repo_root, VALID_END_EXCLUSIVE)
    return build_feature_frame(bars, prev_close, labels)


def _configuration(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item[key] for key in FROZEN_KEYS}


def refit_primary(
    frame: pd.DataFrame, symbol: str, item: dict[str, Any], columns: list[str]
) -> tuple[Any, dict[str, Any]]:
    """Refit one frozen configuration on the widened window and record its scope."""
    fit_rows = frame if item["pooled"] else frame[frame["symbol"] == symbol]
    params = {key: tuple(value) if key == "hidden_layer_sizes" else value
              for key, value in item["params"].items()}
    categorical = ("symbol",) if item["pooled"] else ()
    journal = FitScopeJournal()
    pipeline = build_pipeline(item["family"], columns,
                             build_estimator(item["family"], params, 42), journal, categorical)
    matrix = as_model_matrix(fit_rows, columns, categorical)
    with journal.staged("fit"):
        pipeline.fit(matrix, fit_rows[TARGET].to_numpy(dtype=float))
    violations = scope_violations(journal, set(frame["trade_date"]), set())
    scope = {
        "rows": int(len(fit_rows)),
        "min_trade_date": min(fit_rows["trade_date"]).isoformat(),
        "max_trade_date": max(fit_rows["trade_date"]).isoformat(),
        "train_rows": int((fit_rows["trade_date"] < VALID_START).sum()),
        "validation_rows": int((fit_rows["trade_date"] >= VALID_START).sum()),
        "violations": violations,
    }
    return pipeline, (scope, matrix)


def run_c5(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Freeze the artifact the test will score: a refit primary, a B1 fallback, or both."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "c5_final_refit")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    if _test_artifacts(repo_root):
        raise RefitError("check 27: a test artifact exists; the refit will not run")
    frozen = _frozen_primary(repo_root)
    manifest = frozen["manifest"]
    selection_path = _latest_artifact(repo_root, "c4_acceptance", "selected_model.json")
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    ledger = _read_latest(repo_root, "c3_validation_batch", "validation_access_ledger.json")
    if ledger["batch"] != 1 or ledger["reads_of_validation_targets"] != 1:
        raise RefitError("the validation ledger does not show exactly one batch")

    demoted = _latest_demotions(repo_root)
    bundles = effective_bundles(demoted)
    needs_ml = any(item["selected"] == "ML" for item in selection["decisions"].values())
    frame = fit_scope_frame(repo_root) if needs_ml else None

    outcomes: dict[str, Any] = {}
    drift: list[dict[str, Any]] = []
    for symbol, decision in sorted(selection["decisions"].items()):
        item = manifest["primary"][symbol]
        configuration = _configuration(item)
        if decision["selected"] != "ML":
            outcomes[symbol] = {
                "selected": "B1",
                "ml_final_refit_performed": False,
                "reason": "section 18.5 -- the fallback is the frozen baseline policy, and a "
                          "refit of a model that did not clear acceptance would be a model "
                          "the protocol never selected",
                "baseline": manifest["items"]["6_baselines"]["definitions"]["B1"],
                "prediction_rule": "predicted_close_t = last_eligible_close_t; predicted_gap "
                                   "is exactly zero and no parameter is fitted",
                "fit_scope": "none -- B1 reads no training data",
                "first_failing_gate": decision["first_failing_gate"],
                "validation_skill_vs_b1": decision["validation"]["skill_vs_b1"],
                "frozen_configuration_not_used": configuration,
            }
            continue

        columns = bundles[item["feature_bundle"]]
        if decision["selected_detail"]["config_id"] != item["config_id"]:
            drift.append({"symbol": symbol, "field": "config_id",
                          "frozen": item["config_id"],
                          "selected": decision["selected_detail"]["config_id"]})
        pipeline, (scope, matrix) = refit_primary(frame, symbol, item, columns)
        if scope["violations"]:
            raise RefitError(f"{symbol}: the refit touched dates outside train+validation")
        model_path = run_dir / f"final_refit_{symbol}.joblib"
        joblib.dump(pipeline, model_path)
        delta = roundtrip_max_delta(pipeline, matrix)
        if delta >= ROUNDTRIP_TOLERANCE:
            raise RefitError(f"{symbol}: the refit artifact does not reload to itself")
        outcomes[symbol] = {
            "selected": "ML",
            "ml_final_refit_performed": True,
            "configuration": configuration,
            "features": columns,
            "model_path": str(model_path),
            "model_sha256": sha256_file(model_path),
            "roundtrip_max_abs_delta": delta,
            "fit_scope": scope,
            "frozen_model_sha256_before_refit": manifest["model_checksums"][symbol]["sha256"],
        }

    checks = {
        "decision_read_not_made_here": True,
        "no_configuration_drift": not drift,
        "every_symbol_decided": set(outcomes) == set(manifest["primary"]),
        "no_test_artifact_exists": not _test_artifacts(repo_root),
        "validation_batch_count_is_one": ledger["batch"] == 1,
        "refit_scope_within_train_plus_validation": all(
            not item.get("fit_scope", {}).get("violations")
            for item in outcomes.values() if item["ml_final_refit_performed"]),
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "c5_final_refit",
                     created_at_utc(), _dataset_checksums(checksums))
    header["runtime_environment"] = runtime_environment()
    artifact_path = run_dir / "final_refit_artifact.json"
    atomic_write_json(artifact_path, {
        **header,
        "status": status,
        "frozen_at": created_at_utc(),
        "window": {
            "train": {"start": "2025-06-05", "end_exclusive": VALID_START.isoformat()},
            "validation": {"start": VALID_START.isoformat(),
                           "end_exclusive": VALID_END_EXCLUSIVE.isoformat()},
        },
        "rows_available_for_refit": None if frame is None else {
            symbol: {"total": int(len(group)),
                     "train": int((group["trade_date"] < VALID_START).sum()),
                     "validation": int((group["trade_date"] >= VALID_START).sum())}
            for symbol, group in frame.groupby("symbol")},
        "outcomes": outcomes,
        "any_ml_final_refit": needs_ml,
        "configuration_drift": drift,
        "checks": checks,
        "input_checksums": {
            "freeze_manifest": sha256_file(frozen["path"]),
            "selected_model": sha256_file(selection_path),
            "features_valid": sha256_file(_latest_artifact(
                repo_root, "c2_validation_features", "features_valid.parquet")),
            "validation_predictions": sha256_file(_latest_artifact(
                repo_root, "c3_validation_batch", "validation_predictions.parquet")),
            **_dataset_checksums(checksums),
        },
        "unchanged_by_this_phase": [
            "feature bundle", "architecture", "hyperparameters", "thresholds",
            "preprocessing", "seed policy",
        ],
        "validation_values_accessed": True,
        "test_values_accessed": False,
    })
    artifacts = [str(artifact_path)] + [
        item["model_path"] for item in outcomes.values() if item["ml_final_refit_performed"]]
    return {"overall_status": status, "run_dir": str(run_dir), "artifacts": artifacts}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id")
    args = parser.parse_args()
    result = run_c5(args.repo_root, run_id=args.run_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
