from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src.task3.versions5.pipeline.phase2_v52 import member_features
from src.task3.versions5_3.pipeline.m2 import _daily_pit_probe, _source_contract


def test_daily_peer_close_at_origin_cannot_enter_lagged_features() -> None:
    dates = [date(2026, 1, 1) + timedelta(days=index) for index in range(50)]
    panel = pd.DataFrame({
        "trade_date": dates,
        "symbol": "PEER",
        "close": np.linspace(100.0, 150.0, len(dates)),
    })
    assert _daily_pit_probe(panel, dates[25:], ["PEER"])


def test_intraday_peer_after_cutoff_cannot_enter_features() -> None:
    day = date(2026, 1, 5)
    frame = pd.DataFrame({
        "trade_date": [day] * 4,
        "bar_end": pd.to_datetime([
            "2026-01-05 09:31:00", "2026-01-05 09:32:00",
            "2026-01-05 15:59:00", "2026-01-05 16:00:00",
        ]),
        "open": [100.0, 101.0, 102.0, 10000.0],
        "high": [101.0, 102.0, 103.0, 10000.0],
        "low": [99.0, 100.0, 101.0, 10000.0],
        "close": [100.0, 101.0, 102.0, 10000.0],
        "is_complete": [True] * 4,
        "is_set_trading_window": [True] * 4,
    })
    cutoff = 15 * 3600 + 59 * 60
    actual = member_features(frame, [day], cutoff)
    expected = member_features(frame.iloc[:3], [day], cutoff)
    np.testing.assert_array_equal(actual.iloc[:, 1:].to_numpy(), expected.iloc[:, 1:].to_numpy())


def test_source_contract_rejects_wrong_pair_digest(tmp_path) -> None:
    path = tmp_path / "contracts.json"
    path.write_text(json.dumps({
        "status": "PASS", "origin_target_pair_sha256": "wrong", "scoring_sessions": 1118,
    }), encoding="utf-8")
    try:
        _source_contract({"source_contract_registry": str(path)}, {
            "origin_target_pair_sha256": "expected", "scoring_sessions": 1118,
        })
    except ValueError as error:
        assert "frozen v5.3 population" in str(error)
    else:
        raise AssertionError("stale source contract was accepted")
