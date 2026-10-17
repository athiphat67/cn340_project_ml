from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd
import pytest

from src.task3.versions6.pipeline.m1 import (
    build_labels,
    evaluate_gates,
    inner_split,
    last_close_at_cutoff,
    score,
)

GATES = {"min_fold_wins": 3, "max_fold_regression": 0.05, "max_mae_regression": 0.01}


def test_inner_split_takes_last_fifth_and_drops_gap_session() -> None:
    dates = [f"d{i:03d}" for i in range(377)]
    parts = inner_split(dates, 0.20, 1)
    assert len(parts["inner_val"]) == 75 and len(parts["gap"]) == 1
    assert parts["inner_val"] == dates[-75:]
    assert parts["gap"] == [dates[-76]] and parts["inner_train"][-1] == dates[-77]
    assert len(parts["inner_train"]) + 1 + 75 == 377


def _bars() -> pd.DataFrame:
    start = pd.to_datetime(["2024-03-01 15:57", "2024-03-01 15:58", "2024-03-01 15:59"]).tz_localize("Asia/Bangkok")
    return pd.DataFrame({"trade_date": pd.Timestamp("2024-03-01").date(), "timestamp": start,
                         "bar_end": start + pd.Timedelta(minutes=1), "close": [100.0, 101.0, 999.0],
                         "is_complete": True, "is_set_trading_window": True})


def test_last_close_stops_at_the_1559_cutoff() -> None:
    day = pd.Timestamp("2024-03-01").date()
    assert last_close_at_cutoff(_bars(), [day], time(15, 59))[day] == 101.0  # the 15:59 bar ends 16:00


def test_label_is_log_ratio_of_next_close_to_cutoff_price() -> None:
    day, nxt = pd.Timestamp("2024-03-01").date(), pd.Timestamp("2024-03-04").date()
    population = pd.DataFrame({"origin": [day], "target": [nxt], "validation_fold": [2], "fold1_train": [False]})
    daily = pd.DataFrame({"symbol": ["KBANK"], "trade_date": [nxt], "close": [103.0]})
    row = build_labels(_bars(), daily, population, "KBANK", time(15, 59)).iloc[0]
    assert row["y"] == pytest.approx(np.log(103.0 / 101.0)) and row["fold"] == 2
    assert 101.0 * np.exp(row["y"]) == pytest.approx(103.0)  # y_hat = 0 is B0 exactly


def _frame(pred: np.ndarray, truth: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({"fold": np.repeat([1, 2, 3, 4], len(truth) // 4), "predicted": pred, "target_close": truth})


def test_score_is_pooled_not_a_mean_of_fold_rmses() -> None:
    truth = np.zeros(8)
    result = score(_frame(np.array([1, 1, 1, 1, 3, 3, 3, 3.0]), truth))
    assert result["pooled"]["rmse"] == pytest.approx(np.sqrt(5.0))
    assert result["folds"][1]["rmse"] == 1.0 and result["folds"][3]["rmse"] == 3.0


def test_non_finite_prediction_is_a_failure() -> None:
    with pytest.raises(ValueError):
        score(_frame(np.array([np.nan] + [0.0] * 7), np.zeros(8)))


def _truth() -> np.ndarray:
    return np.zeros(80)


def test_gates_pass_only_when_all_five_hold() -> None:
    ref = score(_frame(np.full(80, 2.0), _truth()))
    good = score(_frame(np.full(80, 1.0), _truth()))
    assert evaluate_gates([good, good, good], ref, GATES)["pass"]
    worse = score(_frame(np.full(80, 3.0), _truth()))
    assert not evaluate_gates([good, good, worse], ref, GATES)["gates"]["5_every_seed_below"]
    assert not evaluate_gates([worse], ref, GATES)["gates"]["1_pooled_rmse_below"]


def test_gate_4_blocks_a_lower_rmse_with_a_worse_mae() -> None:
    truth = np.zeros(80)
    ref = score(_frame(np.where(np.arange(80) % 10 == 0, 6.0, 0.0), truth))  # RMSE 1.90, MAE 0.60
    cand = score(_frame(np.full(80, 1.5), truth))                              # RMSE 1.50, MAE 1.50
    gates = evaluate_gates([cand], ref, GATES)["gates"]
    assert gates["1_pooled_rmse_below"] and not gates["4_mae_within_limit"]
