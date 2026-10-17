from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import torch

from src.task3.versions6.pipeline.m2 import fit_predict, mean_score
from src.task3.versions6.pipeline.model import SpectrogramNet

CFG = {"lr": 0.001, "weight_decay": 0.0001, "batch_size": 64, "max_epochs": 120, "patience": 20}


def _data(n: int = 480, target: str = "numbers", seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    image = rng.normal(size=(n, 17, 27)).astype(np.float32)
    numbers = rng.normal(size=(n, 8))
    signal = numbers[:, 0] if target == "numbers" else image[:, 3, :].mean(axis=1) * 5
    y = 0.01 * signal + 0.001 * rng.normal(size=n)
    return {"image": image, "numbers": numbers, "frame": pd.DataFrame({"y": y})}


SPLIT = (np.arange(0, 300), np.arange(300, 380), np.arange(380, 480))


def test_parameter_counts_match_d9() -> None:
    count = lambda mode: sum(p.numel() for p in SpectrogramNet(mode).parameters())
    assert count("hybrid") == 14305  # "~14.3k" in D9
    assert count("image") < count("hybrid") and count("numbers") < 1000


def test_modes_share_the_output_shape() -> None:
    image, numbers = torch.zeros(5, 1, 17, 27), torch.zeros(5, 8)
    for mode in ("hybrid", "image", "numbers"):
        assert SpectrogramNet(mode).eval()(image, numbers).shape == (5,)


@pytest.mark.parametrize("mode,target", [("numbers", "numbers"), ("hybrid", "numbers"), ("image", "image")])
def test_each_branch_can_learn_a_signal_it_can_see(mode: str, target: str) -> None:
    result = fit_predict(_data(target=target), *SPLIT, mode, 340, CFG)
    assert result["inner_val_mse"] < 0.7 * result["inner_val_zero_mse"]  # wiring check, not a quality bar


def test_same_seed_gives_identical_predictions() -> None:
    torch.use_deterministic_algorithms(True)
    a = fit_predict(_data(), *SPLIT, "hybrid", 340, CFG)
    b = fit_predict(_data(), *SPLIT, "hybrid", 340, CFG)
    assert np.array_equal(a["y_hat"], b["y_hat"])


def test_test_rows_cannot_change_scalers_or_other_predictions() -> None:
    base = _data()
    clean = fit_predict(base, *SPLIT, "hybrid", 340, CFG)["y_hat"]
    shocked = _data()
    shocked["image"][SPLIT[2][0]] = 1e6          # one outer-validation image, absurd
    shocked["numbers"][SPLIT[2][0]] = 1e6
    shocked["frame"].loc[SPLIT[2], "y"] = 9.0    # outer-validation labels never reach fitting
    moved = fit_predict(shocked, *SPLIT, "hybrid", 340, CFG)["y_hat"]
    assert np.array_equal(clean[1:], moved[1:])


def test_mean_score_averages_seeds_in_the_gate_layout() -> None:
    one = {"pooled": {"rmse": 1.0, "mae": 0.5}, "folds": {1: {"rmse": 1.0}, 2: {"rmse": 2.0}}}
    two = {"pooled": {"rmse": 3.0, "mae": 1.5}, "folds": {1: {"rmse": 3.0}, 2: {"rmse": 4.0}}}
    avg = mean_score([one, two])
    assert avg["pooled"] == {"rmse": 2.0, "mae": 1.0} and avg["folds"][2]["rmse"] == 3.0
