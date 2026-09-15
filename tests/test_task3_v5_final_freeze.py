"""MF guards for static inference and the one-time Task 3 v5.2 final test."""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.task3.versions5.pipeline.final_freeze import frozen_paths
from src.task3.versions5.pipeline.peer_snapshot import sha256
from src.task3.versions5.pipeline.phase7_v52 import (
    PROCEDURES,
    authorization_was_used,
    evaluate,
    is_sealed_path,
    load_manifest,
    make_predictions,
    read_partition,
    static_predict,
    validate_authorization,
)

CONFIG_PATH = Path("src/task3/versions5/configs/final_freeze_v52.yaml")
CONFIG = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


class _IdentityScaler:
    def apply(self, values):
        return np.asarray(values, dtype=float)

    def undo(self, values):
        return np.asarray(values, dtype=float)


class _ZeroEstimator:
    def predict(self, values):
        return np.zeros(len(values), dtype=float)


def _model(alpha=10.0, weight=0.1):
    return {
        "procedure": "M5_RIDGE", "setting": {"alpha": alpha}, "lambda": weight,
        "x_scaler": _IdentityScaler(), "y_scaler": _IdentityScaler(),
        "estimator": _ZeroEstimator(),
    }


def test_every_sealed_path_is_detected_without_opening_it(tmp_path):
    path = tmp_path / "sealed" / "never-read.parquet"
    assert is_sealed_path(path)
    with pytest.raises(PermissionError, match="sealed partition is locked"):
        read_partition(path, allow_sealed=False)


def test_final_mode_requires_a_frozen_manifest(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"status": "AWAITING_OWNER_FREEZE",
                                "final_test_status": "LOCKED_NOT_READ"}))
    assert load_manifest(path, mode="development")["status"] == "AWAITING_OWNER_FREEZE"
    with pytest.raises(ValueError, match="not valid for final"):
        load_manifest(path, mode="final")


def test_authorization_must_pin_manifest_and_exact_run_id(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"status":"FROZEN"}\n')
    output = tmp_path / "final-test-approved"
    authorization = tmp_path / "authorization.json"
    record = {
        "status": "AUTHORIZED", "single_use": True, "authorized_by": "big",
        "authorized_at": "2026-09-11T00:00:00Z", "manifest_path": str(manifest),
        "manifest_sha256": sha256(manifest), "run_id": output.name,
        "scope": "ONE_M7_FINAL_TEST_OPENING", "final_test_status": "OPEN_ONCE",
    }
    authorization.write_text(json.dumps(record))
    assert validate_authorization(authorization, manifest, output) == record
    record["run_id"] = "another-run"
    authorization.write_text(json.dumps(record))
    with pytest.raises(PermissionError):
        validate_authorization(authorization, manifest, output)


def test_example_file_can_never_authorize_a_run():
    example = Path("src/task3/versions5/registries/final_test_authorization_v52.json.example")
    with pytest.raises(PermissionError):
        validate_authorization(example, CONFIG_PATH, Path("final-test-no"))


def test_authorization_usage_is_detected_from_prior_final_manifest(tmp_path):
    run = tmp_path / "final-test-used"
    run.mkdir()
    (run / "run_manifest.json").write_text(json.dumps({"authorization_sha256": "abc"}))
    assert authorization_was_used(tmp_path, "abc")
    assert not authorization_was_used(tmp_path, "def")


def test_authorization_is_consumed_when_access_started_before_failure(tmp_path):
    run = tmp_path / "final-test-failed"
    run.mkdir()
    (run / "access_record.json").write_text(
        json.dumps({"authorization_sha256": "attempted"})
    )
    assert authorization_was_used(tmp_path, "attempted")


def test_static_t3_zero_return_and_shrinkage_predict_cutoff():
    x = np.ones((3, 11))
    cutoff = np.array([100.0, 150.0, 200.0])
    assert np.array_equal(static_predict(_model(), x, cutoff, "T3_LOG_RETURN"), cutoff)


def test_prediction_stage_has_no_label_input_and_emits_matched_b0_rows():
    config = copy.deepcopy(CONFIG)
    config["candidate"]["symbols"] = {"KBANK": config["candidate"]["symbols"]["KBANK"]}
    dates = pd.to_datetime(["2025-07-01", "2025-07-02"]).date
    frame = pd.DataFrame({
        "trade_date": dates, "cutoff_price": [100.0, 101.0],
        **{name: [0.0, 0.0] for name in config["candidate"]["features"]},
    })
    predictions = make_predictions({"KBANK": frame}, {"KBANK": _model()}, config)
    assert set(predictions.procedure) == set(PROCEDURES)
    assert predictions.groupby("procedure").size().to_dict() == {
        "B0_NO_CHANGE": 2, "FROZEN_M5_RIDGE": 2,
    }
    b0 = predictions.loc[predictions.procedure == "B0_NO_CHANGE"]
    assert np.array_equal(b0.predicted_close, b0.cutoff_price)
    assert "actual_close" not in predictions


def test_evaluation_joins_labels_after_predictions_and_reports_slices():
    config = copy.deepcopy(CONFIG)
    config["candidate"]["symbols"] = {"KBANK": config["candidate"]["symbols"]["KBANK"]}
    dates = pd.to_datetime(["2025-07-01", "2025-07-02"]).date
    predictions = pd.DataFrame([
        {"symbol": "KBANK", "trade_date": day, "procedure": procedure,
         "cutoff_price": 100.0, "predicted_close": 100.0, "volatility_20d": 0.01}
        for day in dates for procedure in PROCEDURES
    ])
    labels = {"KBANK": pd.DataFrame({
        "trade_date": dates, "actual_close": [Decimal("100.5"), Decimal("99.5")]
    })}
    evaluated, metrics, slices = evaluate(predictions, labels, config)
    assert len(evaluated) == 4
    assert metrics["KBANK"]["FROZEN_M5_RIDGE"]["rmse"] == pytest.approx(0.5)
    assert {row["slice"] for row in slices} == {
        "calendar_year", "cutoff_band", "volatility", "zero_move", "move_direction"
    }
    assert all(row["role"] == "REPORT_ONLY" for row in slices)


def test_config_freezes_static_candidate_and_generator_never_hashes_sealed_paths():
    assert CONFIG["candidate"]["symbols"]["KBANK"]["alpha"] == 10.0
    assert CONFIG["candidate"]["symbols"]["ADVANC"]["alpha"] == 100.0
    assert all(row["lambda"] == 0.1 for row in CONFIG["candidate"]["symbols"].values())
    assert CONFIG["candidate"]["refit_policy"] == "static_full_development_model_no_final_label_updates"
    assert CONFIG["output"]["final_run_id"] == "final-test-v52-untouched"
    assert CONFIG["output"]["final_test_status"] == "LOCKED_NOT_READ"
    assert not any(is_sealed_path(path) for path in frozen_paths(CONFIG_PATH, CONFIG))
