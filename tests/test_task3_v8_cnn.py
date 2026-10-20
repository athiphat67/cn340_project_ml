"""Task 3 v8.2a stage-1 CNN tests: inputs of day t use days <= t only, a walk-forward fit ignores every row after its
purge cut (T1/T4 on small data, L03/L05/L06), and g starts at exactly zero (log-HAR)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import torch

from src.task3.versions8.pipeline import cnn


def test_stacked_days_and_spectrogram_of_row_i_ignore_later_rows():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(12, 54)) * 1e-3
    y = x.copy()
    y[7:] = rng.normal(size=(5, 54))
    a, b = cnn.stack_days(x, 5), cnn.stack_days(y, 5)
    assert np.isnan(a[:4]).all() and np.array_equal(a[4:7], b[4:7])
    sa, sb = cnn.spectrogram(a[4:7], 8), cnn.spectrogram(b[4:7], 8)
    assert sa.shape == (3, 5, (270 - 8) // 2 + 1) and np.array_equal(sa, sb)


def test_untrained_head_is_zero_so_the_model_starts_at_log_har():
    for cfg in (cnn.Config(), cnn.Config(kind="raw", depth=3, width=32), cnn.Config(depth=3, pool=2)):
        net = cnn.Net(3 if cfg.kind == "raw" else 5, cfg)
        assert torch.all(net(torch.randn(4, 3 if cfg.kind == "raw" else 5, 24)) == 0)


def synthetic(n_days: int = 420, seed: int = 0):
    rng = np.random.default_rng(seed)
    cal = pd.bdate_range("2018-01-01", periods=n_days + 1)
    rows, inputs = [], {}
    for s in ("KBANK", "ADVANC"):
        for i, d in enumerate(cal[:-1]):
            x = rng.normal(size=(5, 12)).astype(np.float32)
            h = -9 + 0.3 * rng.normal()
            rows.append({"stock": s, "date": d, "label_date": cal[i + 1], "h_har": h, "v": float(np.exp(h + 0.5 * x[0].mean() + 0.3 * rng.normal()))})
            inputs[(s, d)] = x
    return pd.DataFrame(rows), cal.to_numpy(dtype="datetime64[ns]"), inputs


def test_walk_forward_fit_ignores_rows_after_the_purge_cut(monkeypatch):
    monkeypatch.setattr(cnn, "MAX_EPOCHS", 8)
    cnn.torch_single_thread()
    rows, cal, inputs = synthetic()
    start = pd.Timestamp(cal[300])
    end = pd.Timestamp(cal[319])
    base, _ = cnn.walk_forward(rows, cal, inputs, cnn.Config(), [start], end, [0, 1])
    # change every label and every input whose label day is after the cut, except the scored rows' own inputs
    cut = pd.Timestamp(cnn.linear.cut_date(cal, start))
    rng = np.random.default_rng(9)
    late = rows["label_date"] > cut
    rows2 = rows.copy()
    rows2.loc[late, "v"] = rows2.loc[late, "v"] * np.exp(rng.normal(size=late.sum()))
    inputs2 = dict(inputs)
    for s, d in zip(rows.loc[late, "stock"], rows.loc[late, "date"]):
        if d < start:
            inputs2[(s, d)] = rng.normal(size=(5, 12)).astype(np.float32) * 5
    again, _ = cnn.walk_forward(rows2, cal, inputs2, cnn.Config(), [start], end, [0, 1])
    assert len(base) == 2 * 2 * 20 and np.array_equal(base["g"].to_numpy(), again["g"].to_numpy())
    assert base["g"].abs().max() > 0                     # it did learn something, so the equality is not trivial


def test_validation_block_is_the_last_fifth_after_a_five_session_gap():
    rows, cal, _ = synthetic()
    train = rows[rows["date"] < pd.Timestamp(cal[300])]
    fit, val = cnn.split_fit_val(train, cal)
    v0 = val["date"].min()
    assert val["date"].nunique() == pytest.approx(0.2 * train["date"].nunique(), abs=1)
    assert fit["label_date"].max() <= pd.Timestamp(cnn.linear.cut_date(cal, v0, 5))
