"""Final-test protocol helpers remain deterministic and validation-led."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from v3_arch import final_test
from v3_arch.final_test import baseline_predictions, choose_development_winners, monthly_metrics


def test_development_winner_ignores_test_scores():
    records = [
        {"symbol": "KBANK", "model": "logreg", "folds": [{"balanced_accuracy": 0.7}]},
        {"symbol": "KBANK", "model": "mlp", "folds": [{"balanced_accuracy": 0.6}]},
    ]
    assert choose_development_winners(records) == {"KBANK": "logreg"}


def test_baselines_use_development_class_and_previous_known_direction():
    majority, previous = baseline_predictions(
        np.array([1, 1, 0]), np.array([0, 1, 0, 1])
    )
    assert majority.tolist() == [1, 1, 1, 1]
    assert previous.tolist() == [0, 0, 1, 0]


def test_monthly_metrics_preserve_chronological_months():
    dates = pd.to_datetime(["2025-03-26", "2025-03-27", "2025-04-01", "2025-04-02"])
    rows = monthly_metrics(dates, np.array([0, 1, 0, 1]), np.array([0.1, 0.9, 0.9, 0.1]), 0.5)
    assert [row["month"] for row in rows] == ["2025-03", "2025-04"]
    assert rows[0]["balanced_accuracy"] == 1.0
    assert rows[1]["balanced_accuracy"] == 0.0


def test_verify_existing_checks_test_and_frozen_input_hashes(tmp_path, monkeypatch):
    report = tmp_path / "report.md"
    predictions = tmp_path / "predictions.csv"
    test_file = tmp_path / "test.parquet"
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    record = reports_dir / "comparison_KBANK_mlp.json"
    bundle = tmp_path / "bundle.joblib"
    for path, content in (
        (report, "report"),
        (predictions, "predictions"),
        (record, json.dumps({"bundle_path": str(bundle)})),
        (bundle, "bundle"),
    ):
        path.write_text(content, encoding="utf-8")
    pd.DataFrame({"value": [1]}).to_parquet(test_file, index=False)

    cfg = {
        "final_test": {"receipt_path": str(tmp_path / "receipt.json")},
        "data": {},
    }
    source = tmp_path / "source.parquet"
    pd.DataFrame({"value": [2]}).to_parquet(source, index=False)
    manifest = {
        "combined": {"test": {"sha256": "semantic-test-hash"}},
        "source": {"KBANK": str(source)},
        "source_sha256": {"KBANK": final_test.file_signature(source)},
    }
    receipt = {
        "config_hash": "config-hash",
        "test_split_sha256": "semantic-test-hash",
        "test_file_sha256": final_test.file_signature(test_file),
        "report_path": str(report),
        "report_sha256": final_test.file_signature(report),
        "predictions_path": str(predictions),
        "predictions_sha256": final_test.file_signature(predictions),
        "frozen_input_hashes": {
            "record:KBANK:mlp": final_test.file_signature(record),
            "bundle:KBANK:mlp": final_test.file_signature(bundle),
        },
    }
    (tmp_path / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    final_test._consumed_marker_path(tmp_path / "receipt.json").write_text(
        json.dumps(
            {
                "status": "claimed",
                "receipt_path": str(tmp_path / "receipt.json"),
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(final_test, "load_config", lambda _: cfg)
    monkeypatch.setattr(final_test, "config_hash", lambda _: "config-hash")
    monkeypatch.setattr(final_test, "_load_manifest", lambda _: (manifest, test_file))
    monkeypatch.setattr(final_test, "_output_root", lambda _cfg, _model: tmp_path)

    checks = final_test.verify_existing("unused.yaml")
    assert checks["pass"] is True
    assert checks["consumed_marker"] is True
    assert checks["test_split_hash"] is True
    assert checks["test_file_hash"] is True
    assert checks["source_data_KBANK"] is True
    assert checks["frozen_record_KBANK_mlp"] is True
    assert checks["frozen_bundle_KBANK_mlp"] is True


def test_claim_final_test_is_exclusive_and_fail_closed(tmp_path):
    receipt = tmp_path / "receipt.json"
    marker = final_test._claim_final_test(receipt)
    assert marker.exists()
    with np.testing.assert_raises_regex(RuntimeError, "already claimed"):
        final_test._claim_final_test(receipt)


def test_claim_final_test_refuses_existing_receipt(tmp_path):
    receipt = tmp_path / "receipt.json"
    receipt.write_text("{}", encoding="utf-8")
    with np.testing.assert_raises_regex(RuntimeError, "already consumed"):
        final_test._claim_final_test(receipt)
    assert not final_test._consumed_marker_path(receipt).exists()


def test_evaluate_once_failure_leaves_claim_and_blocks_retry(tmp_path, monkeypatch):
    receipt = tmp_path / "receipt.json"
    cfg = {"final_test": {"receipt_path": str(receipt)}}
    monkeypatch.setattr(final_test, "load_config", lambda _: cfg)
    monkeypatch.setattr(
        final_test,
        "_load_manifest",
        lambda _: (_ for _ in ()).throw(ValueError("pre-receipt failure")),
    )

    with np.testing.assert_raises_regex(ValueError, "pre-receipt failure"):
        final_test.evaluate_once("unused.yaml")
    assert final_test._consumed_marker_path(receipt).exists()
    with np.testing.assert_raises_regex(RuntimeError, "already claimed"):
        final_test.evaluate_once("unused.yaml")


@pytest.mark.parametrize(
    ("protocol", "message"),
    [
        ({}, "no historical test boundaries"),
        (
            {
                "historical_test_boundaries": {
                    "KBANK": {"start": "2025-03-27", "end": "2026-08-28"}
                }
            },
            "KBANK test boundary mismatch",
        ),
    ],
)
def test_manifest_requires_configured_frozen_boundaries(
    tmp_path, monkeypatch, protocol, message
):
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "combined": {"test": {"sha256": "test-hash"}},
                "per_symbol": [
                    {
                        "symbol": "KBANK",
                        "split": "test",
                        "boundary_start": "2025-03-26",
                        "boundary_end": "2026-08-28",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(final_test, "PROTOCOL_PATH", protocol_path)
    monkeypatch.setattr(final_test.pd, "read_parquet", lambda _: pd.DataFrame())
    monkeypatch.setattr(final_test, "row_signature", lambda _: "test-hash")
    cfg = {
        "data": {
            "manifest_path": str(manifest_path),
            "split_dir": str(tmp_path),
            "reserved_test_file": "test.parquet",
        }
    }
    with pytest.raises(ValueError, match=message):
        final_test._load_manifest(cfg)
