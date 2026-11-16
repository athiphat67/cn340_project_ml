from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
import pytest

from src.task3.versions6.pipeline.m5 import block_ids, corrupt_after, read_sealed


def test_blocks_are_four_consecutive_near_equal_parts() -> None:
    blocks = block_ids(249, 4)
    assert [int((blocks == b).sum()) for b in (1, 2, 3, 4)] == [63, 62, 62, 62]
    assert (np.diff(blocks) >= 0).all()


def test_sealed_reader_needs_permission_then_the_recorded_hash(tmp_path) -> None:
    path = tmp_path / "sealed" / "x.parquet"
    path.parent.mkdir()
    pd.DataFrame({"a": [1]}).to_parquet(path)
    good = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(PermissionError):
        read_sealed(path, good, allowed=False)
    with pytest.raises(ValueError):
        read_sealed(path, "0" * 64, allowed=True)
    assert read_sealed(path, good, allowed=True)["a"].tolist() == [1]


def test_corrupt_after_hides_only_what_is_unknown_at_the_cutoff() -> None:
    from datetime import date, time

    start = pd.to_datetime(["2024-03-01 15:57", "2024-03-01 15:59", "2024-03-04 10:00"]).tz_localize("Asia/Bangkok")
    bars = pd.DataFrame({"trade_date": [date(2024, 3, 1), date(2024, 3, 1), date(2024, 3, 4)], "timestamp": start,
                         "bar_end": start + pd.Timedelta(minutes=1), "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0})
    daily = pd.DataFrame({"trade_date": [date(2024, 2, 29), date(2024, 3, 1)], "close": [5.0, 6.0]})
    b, d = corrupt_after(bars, daily, date(2024, 3, 1), time(15, 59))
    assert b["close"].tolist() == [1.0, 1e6, 1e6]      # the 15:59 bar ends 16:00; the next day is future
    assert d["close"].tolist() == [5.0, 1e6]          # day t's own official close is future at 15:59


def test_saved_state_predicts_like_the_fitted_network() -> None:
    from src.task3.versions6.pipeline.m2 import fit_predict, predict_from_state

    rng = np.random.default_rng(0)
    n = 300
    data = {"image": rng.normal(size=(n, 17, 27)).astype(np.float32), "numbers": rng.normal(size=(n, 8)),
            "frame": pd.DataFrame({"y": 0.01 * rng.normal(size=n)})}
    cfg = {"lr": 0.001, "weight_decay": 0.0001, "batch_size": 64, "max_epochs": 30, "patience": 5}
    train, val, test = np.arange(200), np.arange(200, 250), np.arange(250, 300)
    result = fit_predict(data, train, val, test, "hybrid", 340, cfg)
    again = predict_from_state(result["state"], data["image"][test], data["numbers"][test])
    assert np.allclose(again, result["y_hat"], atol=1e-7)
