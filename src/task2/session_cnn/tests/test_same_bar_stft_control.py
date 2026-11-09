from copy import deepcopy

import numpy as np
import pandas as pd
import pytest
import torch

from src.task2.session_cnn import run_same_bar_stft_control as runner

from src.task2.build_session_stft import Settings, stft_coefficients
from src.task2.session_cnn.run_same_bar_stft_control import (
    fit_scaler_for_fold, load_config, rolling_plan, trade_metrics,
)
from src.task2.session_cnn.same_bar_stft import cutoff_maps


def bars_at(end, minutes):
    ends = pd.date_range(end=end, periods=minutes, freq="min", tz="Asia/Bangkok")
    return pd.DataFrame({"bar_end": ends, "available_at": ends, "open": 100.0, "close": 100.0})


def test_same_bar_uses_its_own_open_and_close_and_keeps_sign():
    cfg = load_config()
    bars = bars_at("2025-05-15 12:30", 97)
    bars["open"] = 101.0
    mapped = cutoff_maps(bars, "2025-05-15", "2025-05-15", "afternoon", cfg)
    settings = Settings(**cfg["spectrogram"])
    expected = stft_coefficients(np.full(settings.lookback, 100 / 101 - 1), settings)
    np.testing.assert_allclose(mapped["same_bar"][0], expected.real, atol=1e-8)
    np.testing.assert_allclose(mapped["same_bar"][1], expected.imag, atol=1e-8)
    assert np.all(mapped["close_to_close"][:2] == 0)
    assert np.all(mapped["same_bar"][2] == 1)
    assert mapped["same_bar"][0, 0, 0] < 0


def test_morning_uses_previous_session_and_late_bars_are_masked():
    cfg = load_config()
    prior = bars_at("2025-05-14 16:30", 97)
    future = bars_at("2025-05-15 10:30", 12)
    future["close"] = 777
    prior.loc[48, "available_at"] = pd.Timestamp("2025-05-15T09:29:01+07:00")
    mapped = cutoff_maps(pd.concat([prior, future]), "2025-05-15", "2025-05-14", "morning", cfg)
    expected = cutoff_maps(prior, "2025-05-15", "2025-05-14", "morning", cfg)
    np.testing.assert_array_equal(mapped["same_bar"], expected["same_bar"])
    assert np.all(mapped["same_bar"][:2] == 0)
    assert mapped["same_bar"][2].min() < 1
    assert mapped["same_bar"][2].max() == 1


def test_observed_zero_is_not_an_excuse_for_missing_history():
    cfg = load_config()
    bars = bars_at("2025-05-15 12:30", 97)
    same_bar_only = cutoff_maps(bars.iloc[1:], "2025-05-15", "2025-05-15", "afternoon", cfg)
    assert set(same_bar_only) == {"same_bar"}
    bars = bars.drop(index=[50, 51, 52])
    assert cutoff_maps(bars, "2025-05-15", "2025-05-15", "afternoon", cfg) == {}


def test_sliding_folds_equal_length_and_never_enter_final_test():
    dates = np.asarray(pd.bdate_range("2020-01-01", periods=103).strftime("%Y-%m-%d"))
    folds, holdout_start = rolling_plan(dates, load_config())
    assert len(folds) == 3
    assert [len(fold.train_dates) for fold in folds] == [72, 72, 72]
    assert folds[0].train_dates[0] < folds[1].train_dates[0] < folds[2].train_dates[0]
    assert all(fold.train_dates[-1] < fold.validation_dates[0] <= fold.validation_dates[-1] < holdout_start for fold in folds)
    assert list(np.concatenate([f.validation_dates for f in folds])) == list(dates[72:87])
    assert holdout_start == dates[87]


def test_normalizer_uses_only_train_rows_and_keeps_mask_scale():
    x = np.zeros((3, 3, 2, 2), dtype=np.float32)
    x[0, :2], x[1, :2], x[2, :2] = 1, 3, 999
    x[:, 2] = 0.8
    norm = fit_scaler_for_fold(x, np.array([0, 1]), floor=1e-6)
    expected = deepcopy(x)
    expected[:, :2] -= 2
    np.testing.assert_allclose(norm.transform(x), expected)


def test_xirr_uses_shared_boundary_and_missing_fill_does_not_change_position():
    dates = ["2025-06-27", "2025-06-30"]
    prices = pd.DataFrame({"date": np.repeat(dates, 2), "session": ["morning", "afternoon"] * 2,
                           "open": [100, np.nan, 105, 109], "close": [102, 104, 106, 110]})
    signals = pd.DataFrame({"date": dates[:1] * 2, "session": ["morning", "afternoon"], "up": [True, False]})
    metrics = trade_metrics(prices, signals)
    assert metrics["signals"] == 1
    assert metrics["gross_return"] == pytest.approx(0.1)
    assert metrics["gross_xirr"] == pytest.approx(metrics["buy_and_hold_gross_xirr"])

def test_output_failure_does_not_publish_a_partial_run(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ARTIFACTS", tmp_path / "artifacts" / "control")
    monkeypatch.setattr(runner, "REPORTS", tmp_path / "reports" / "control")
    report = {"config": {}, "sources": {}, "input_release": "fixture", "implementation_sha256": {}}
    predictions = [pd.DataFrame({"score_up": [0.4]})]

    def broken_save(*args):
        raise OSError("simulated checkpoint write failure")

    with monkeypatch.context() as patch:
        patch.setattr(runner.torch, "save", broken_save)
        with pytest.raises(OSError, match="simulated"):
            runner.write_run(report, predictions, {"fixture.pt": {}})
    assert not runner.ARTIFACTS.exists()
    assert not runner.REPORTS.exists()
    runner.write_run(report, predictions, {"fixture.pt": {}})
    assert (runner.ARTIFACTS / "manifest.json").is_file()
    assert (runner.REPORTS / "report.json").is_file()

def test_fixed_adaptive_mean_matches_original_pool_and_gradient():
    original = torch.randn(2, 4, 17, 9, generator=torch.Generator().manual_seed(3), requires_grad=True)
    fixed = original.detach().clone().requires_grad_()
    expected = torch.nn.functional.adaptive_avg_pool2d(original, (3, 3))
    actual = runner.FixedAdaptiveMean(17, 9)(fixed)
    torch.testing.assert_close(actual, expected)
    expected.square().sum().backward()
    actual.square().sum().backward()
    torch.testing.assert_close(fixed.grad, original.grad)

def test_fold_checkpoints_contain_plain_calendar_values(monkeypatch):
    dates = np.asarray(["2025-06-25", "2025-06-26", "2025-06-27", "2025-06-30"])
    fold = runner.PredictionFold(dates[:2], dates[2:])
    prices = {session: pd.DataFrame({"open": 100, "close": [99, 101, 99, 101],
                                    "session_return": [-0.01, 0.01, -0.01, 0.01]}, index=dates)
              for session in ("morning", "afternoon")}
    maps = {name: {(date, session): np.zeros((3, 17, 9), dtype=np.float32)
                   for date in dates for session in prices}
            for name in ("close_to_close", "same_bar")}

    def train_fixture(tensors, train_rows, score_rows, labels, config, device):
        return np.full(len(score_rows), 0.5), [{"seed": 42}]

    monkeypatch.setattr(runner, "train_and_score", train_fixture)
    _, _, checkpoints = runner.validate_symbol("ADVANC", prices, maps, [fold], load_config(), torch.device("cpu"))
    assert checkpoints and all(type(day) is str for state in checkpoints.values() for day in state["fit_calendar"])
