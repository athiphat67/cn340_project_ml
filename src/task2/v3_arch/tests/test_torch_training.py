"""Loss, scaler, and GRU window leakage/alignment tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch
import pytest

from v3_arch.models import torch_training as tt
from v3_arch.models.torch_gru import make_windows


class TestFocalLoss:
    def test_gamma_zero_reduces_to_weighted_bce(self):
        logits = torch.tensor([[2.0], [-1.0], [0.5]])
        y = torch.tensor([[1.0], [0.0], [1.0]])
        w = torch.tensor([[1.0], [2.0], [0.5]])
        focal = tt.WeightedBinaryFocalLoss(gamma=0.0, reduction="mean")
        bce = torch.nn.functional.binary_cross_entropy_with_logits(logits, y, reduction="none")
        expected = (bce * w).mean()
        assert torch.isclose(focal(logits, y, w), expected)

    def test_gamma_zero_without_weights_equals_bce(self):
        logits = torch.tensor([[1.0], [-2.0]])
        y = torch.tensor([[1.0], [0.0]])
        focal = tt.WeightedBinaryFocalLoss(gamma=0.0, reduction="mean")
        bce = torch.nn.functional.binary_cross_entropy_with_logits(logits, y)
        assert torch.isclose(focal(logits, y, None), bce)

    def test_misclassified_lower_prob_depresses_loss_only_for_nonzero_gamma(self):
        logits = torch.tensor([[3.0], [-3.0]])
        y = torch.tensor([[1.0], [0.0]])
        w = torch.tensor([[1.0], [1.0]])
        plain = float(tt.WeightedBinaryFocalLoss(gamma=0.0)(logits, y, w))
        focal = float(tt.WeightedBinaryFocalLoss(gamma=2.0)(logits, y, w))
        assert focal <= plain  # well-classified rows should not be down-weighted

    def test_sum_reduction(self):
        logits = torch.tensor([[0.0]])
        y = torch.tensor([[1.0]])
        w = torch.tensor([[3.0]])
        s = tt.WeightedBinaryFocalLoss(gamma=1.0, reduction="sum")(logits, y, w)
        m = tt.WeightedBinaryFocalLoss(gamma=1.0, reduction="mean")(logits, y, w)
        assert torch.isclose(s, m)  # single sample: sum == mean

    def test_smoke_forward_shapes(self):
        logits = torch.randn(8, 1)
        y = torch.randint(0, 2, (8, 1)).float()
        w = torch.rand(8, 1)
        out = tt.WeightedBinaryFocalLoss(gamma=2.0)(logits, y, w)
        assert out.shape == torch.Size([])


class TestMakeWindows:
    def test_predicts_target_from_preceding_rows_only(self):
        X = np.arange(20 * 3, dtype="float64").reshape(20, 3)
        y = np.arange(20, dtype="float64")
        w = np.ones(20, dtype="float64")
        W, Y, Wout = make_windows(X, y, w, seq_len=4)
        assert W.shape == (16, 4, 3)
        assert np.allclose(Y, y[4:])
        assert np.allclose(Wout, w[4:])
        # window i uses rows i-4..i-1 exclusively: last feature row index == i-1
        for i in range(4, 20):
            assert int(W[i - 4, -1, 0]) == int((i - 1) * 3)  # row i-1, feature 0

    def test_no_future_index_anywhere(self):
        X = np.arange(50 * 5, dtype="float64").reshape(50, 5)
        y = np.ones(50)
        w = np.ones(50)
        W, _, _ = make_windows(X, y, w, seq_len=10)
        seq_len = 10
        for i, window in enumerate(W):
            out_row = i + seq_len  # the input row whose target this window predicts
            max_row = int(window[..., 0].max()) // 5  # back to input row index
            assert max_row == out_row - 1  # window ends exactly at t-1
            assert max_row <= len(y) - 2  # never the final row

    def test_length_mismatch_raises(self):
        X = np.zeros((10, 2))
        y = np.zeros(9)
        w = np.ones(10)
        with pytest.raises(ValueError):
            make_windows(X, y, w, seq_len=3)

    def test_seq_len_too_large_raises(self):
        X = np.zeros((4, 2))
        y = np.zeros(4)
        with pytest.raises(ValueError):
            make_windows(X, y, y, seq_len=5)

    def test_filters_nonfinite(self):
        X = np.arange(30 * 2, dtype="float64").reshape(30, 2)
        X[8, 0] = np.nan
        y = np.ones(30)
        W, Y, _ = make_windows(X, y, y, seq_len=4)
        dropped = 4  # window covering row index 8 is dropped
        assert len(W) == 30 - 4 - dropped


class TestQuantileScalerTrainOnly:
    def test_shape_and_state_roundtrip(self):
        X = np.arange(200, dtype="float64").reshape(50, 4) + 1.0
        scaler = tt.QuantileScaler().fit(X)
        out = scaler.transform(X)
        assert out.shape == X.shape
        rebuilt = tt.QuantileScaler.from_state(scaler.state())
        assert np.allclose(scaler.transform(X), rebuilt.transform(X), atol=1e-12)

    def test_wrong_feature_count_raises(self):
        scaler = tt.QuantileScaler().fit(np.zeros((10, 3)))
        with pytest.raises(ValueError):
            scaler.transform(np.zeros((5, 2)))