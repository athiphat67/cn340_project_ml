"""Verify the frozen 12:59 predeadline package, both stocks and both rounds."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd
import pytest
import torch

from src.task2.session_cnn.afternoon_predeadline import (
    PACKAGE, decision_times, load_checkpoint, load_manifest, predict,
)


DEVICE = torch.device("cpu")
DATE = "2025-06-30"
TOLERANCE = 1e-06


def load_goldens() -> dict:
    return json.loads((PACKAGE.parent / "predeadline_golden_cases.json").read_text(encoding="utf-8"))


def build_fixture(golden: dict, case: dict) -> tuple[pd.DataFrame, pd.Series]:
    spec = golden["fixtures"][case["fixture"]]
    clock = pd.DatetimeIndex([
        stamp
        for block in spec["blocks"]
        for stamp in pd.date_range(block["start"], periods=block["minutes"], freq="min")
    ])
    price = spec["base_open"] + np.arange(len(clock), dtype=np.float64) * spec["open_step"]
    end = clock + pd.Timedelta(minutes=1)
    bars = pd.DataFrame({
        "symbol": case["symbol"], "timestamp": clock.map(lambda value: value.isoformat()),
        "bar_end": end.map(lambda value: value.isoformat()), "available_at": end.map(lambda value: value.isoformat()),
        "open": price, "high": price + spec["high_offset"], "low": price + spec["low_offset"],
        "close": price + spec["close_offset"], "is_complete": True, "is_imputed": False,
    })
    return bars, pd.Series(golden["calendar"], name="trade_date")


def packaged(symbol: str) -> dict:
    manifest = load_manifest(symbol)
    return {**manifest, "model": manifest["models"][symbol]}


@pytest.mark.parametrize("index", range(6))
def test_predeadline_golden_rounds(index):
    golden = load_goldens()
    case = golden["cases"][index]
    bars, calendar = build_fixture(golden, case)
    result = predict(bars, calendar, packaged(case["symbol"]), date=case["date"], as_of=case["as_of"], device=DEVICE)
    expected = case["expected"]
    assert result.keys() == expected.keys()
    for field, value in expected.items():
        if field == "score_up":
            assert result[field] == pytest.approx(value, abs=golden["score_absolute_tolerance"], rel=0)
        else:
            assert result[field] == value


def test_package_manifest_hashes_and_candidate_contracts():
    package = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert package["package_id"] == "task2-afternoon-1259-shadow-v1"
    assert package["deployment_status"] == "shadow"
    assert tuple(package["sessions"]["afternoon"]) == ("entry", "exit", "cutoff")
    assert package["sessions"]["afternoon"]["cutoff"] == "12:59"
    assert tuple(package["input"]["bars_columns"]) == (
        "symbol", "timestamp", "bar_end", "available_at", "open", "high", "low", "close", "is_complete", "is_imputed",
    )
    assert len(load_goldens()["cases"]) == 6
    for filename, digest in package["file_sha256"].items():
        content = (PACKAGE / filename).read_bytes()
        if filename.endswith(".json"):
            content = content.replace(b"\r\n", b"\n")
        assert hashlib.sha256(content).hexdigest() == digest
    for symbol, row in package["models"].items():
        assert row["symbol"] == symbol
        assert row["threshold"] == 0.5
        assert row["checkpoint_files"] == list(row["checkpoint_sha256"])
        assert set(row["checkpoint_files"]) <= set(package["file_sha256"])


@pytest.mark.parametrize("symbol", ["ADVANC", "KBANK"])
def test_packaged_checkpoints_load_with_manifest_hashes(symbol):
    model = packaged(symbol)["model"]
    for name, digest in model["checkpoint_sha256"].items():
        _, state = load_checkpoint(PACKAGE / name, digest, DEVICE)
        assert state["mean"].shape[1] == len(model["channels"])
        assert state["threshold"] == model["threshold"]
        with pytest.raises(ValueError, match="hash mismatch"):
            load_checkpoint(PACKAGE / name, "0" * 64, DEVICE)


def test_decision_window_rejects_unsafe_requests():
    manifest = load_manifest("ADVANC")
    with pytest.raises(ValueError, match="between"):
        decision_times(manifest, DATE, f"{DATE}T14:30:00+07:00")
    with pytest.raises(ValueError, match="timezone-aware"):
        decision_times(manifest, DATE, f"{DATE}T12:59:00")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        decision_times(manifest, "2025-6-30", f"{DATE}T12:59:00+07:00")


def test_late_availability_is_excluded_and_uses_prior_completed_bars():
    golden = load_goldens()
    case = next(item for item in golden["cases"] if item["id"] == "advanc_round_one")
    bars, calendar = build_fixture(golden, case)
    baseline = predict(bars, calendar, packaged("ADVANC"), date=case["date"], as_of=case["as_of"], device=DEVICE)
    assert baseline["status"] == "forecast"
    bars.loc[len(bars) - 1, "available_at"] = f"{case['date']}T13:00:00+07:00"
    late = predict(bars, calendar, packaged("ADVANC"), date=case["date"], as_of=case["as_of"], device=DEVICE)
    assert late["status"] == "no_signal" and late["reason"] == "insufficient_history"
