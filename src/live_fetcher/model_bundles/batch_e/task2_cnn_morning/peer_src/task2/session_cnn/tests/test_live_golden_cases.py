"""Reproduce the packaged shadow forecasts without any historical market data."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd
import pytest
import torch

from src.task2.session_cnn.predict_live import BAR_COLUMNS, CANDIDATES, load_manifest, predict


def load_goldens() -> dict:
    return json.loads((CANDIDATES / "golden_cases.json").read_text(encoding="utf-8"))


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


@pytest.mark.parametrize("index", range(6))
def test_golden_forecast(index):
    golden = load_goldens()
    case = golden["cases"][index]
    bars, calendar = build_fixture(golden, case)
    result = predict(bars, calendar, load_manifest(case["symbol"]), date=case["date"], session=case["session"],
                     as_of=case["as_of"], device=torch.device("cpu"))
    expected = case["expected"]
    assert result.keys() == expected.keys()
    for field, value in expected.items():
        if field == "score_up":
            assert result[field] == pytest.approx(value, abs=golden["score_absolute_tolerance"], rel=0)
        else:
            assert result[field] == value


def test_package_manifest_matches_candidate_contracts_and_files():
    package = json.loads((CANDIDATES / "manifest.json").read_text(encoding="utf-8"))
    assert package["deployment_status"] == "shadow"
    assert tuple(package["input"]["bars_columns"]) == BAR_COLUMNS
    assert len(load_goldens()["cases"]) == 6
    for filename, digest in package["file_sha256"].items():
        content = (CANDIDATES / filename).read_bytes()
        if filename.endswith((".json", ".txt")):
            content = content.replace(b"\r\n", b"\n")
        assert hashlib.sha256(content).hexdigest() == digest
    for symbol, row in package["models"].items():
        manifest = load_manifest(symbol)
        assert row["candidate_id"] == manifest["identifier"]
        assert row["thresholds"] == manifest["thresholds"]
        assert row["checkpoint_files_by_session"] == manifest["checkpoint_files_by_session"]
        assert package["sessions"] == manifest["label_and_execution_sessions"]
