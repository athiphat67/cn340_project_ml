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


def _market(days: int = 30) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2024-01-01", periods=days)
    bars = []
    for day in dates:
        start = pd.to_datetime([f"{day.date()} {hm}" for hm in ("10:00", "10:01", "14:00", "15:58", "15:59")])
        close = 100 * np.exp(rng.normal(0, 0.01, len(start)))
        bars.append(pd.DataFrame({
            "trade_date": day.date(), "timestamp": start.tz_localize("Asia/Bangkok"),
            "bar_end": (start + pd.Timedelta(minutes=1)).tz_localize("Asia/Bangkok"),
            "open": close * 0.999, "high": close * 1.002, "low": close * 0.998, "close": close,
            "is_complete": True, "is_set_trading_window": True}))
    daily = pd.DataFrame({"symbol": "KBANK", "trade_date": dates.date,
                          "close": 100 * np.exp(rng.normal(0, 0.01, days))})
    return pd.concat(bars, ignore_index=True), daily


def test_f0_of_day_t_ignores_its_own_official_close_and_everything_later() -> None:
    from datetime import time

    from src.task3.versions6.pipeline.features import build_f0

    bars, daily = _market()
    t = daily["trade_date"].iloc[25]
    base = build_f0(bars, daily, "KBANK", time(15, 59)).loc[t]
    assert base.notna().all()  # 25 prior closes cover volatility_20d
    late = (bars["trade_date"] > t) | ((bars["trade_date"] == t) & (bars["timestamp"].dt.strftime("%H:%M") == "15:59"))
    bars.loc[late, ["open", "high", "low", "close"]] = 1e6   # the 15:59 bar ends at 16:00
    daily.loc[daily["trade_date"] >= t, "close"] = 1e6
    assert build_f0(bars, daily, "KBANK", time(15, 59)).loc[t].equals(base)


def test_mean_score_averages_seeds_in_the_gate_layout() -> None:
    one = {"pooled": {"rmse": 1.0, "mae": 0.5}, "folds": {1: {"rmse": 1.0}, 2: {"rmse": 2.0}}}
    two = {"pooled": {"rmse": 3.0, "mae": 1.5}, "folds": {1: {"rmse": 3.0}, 2: {"rmse": 4.0}}}
    avg = mean_score([one, two])
    assert avg["pooled"] == {"rmse": 2.0, "mae": 1.0} and avg["folds"][2]["rmse"] == 3.0


HL = {"lo": -0.05, "hi": 0.05, "bins": 100, "sigma_ratio": 0.75}


def test_hl_gauss_label_is_a_distribution_centred_on_y_and_edge_bound_beyond_the_range() -> None:
    from src.task3.versions6.pipeline.m2 import hl_gauss_targets

    rows = hl_gauss_targets(np.array([0.0, 0.0123, 0.2, -0.2]), HL)
    assert rows.shape == (4, 100) and np.allclose(rows.sum(axis=1), 1.0)
    centers = np.linspace(-0.05, 0.05, 101)[:-1] + 0.0005
    assert (rows[1] * centers).sum() == pytest.approx(0.0123, abs=2e-4)   # expected value recovers y
    assert rows[2, -3:].sum() > 0.9 and rows[3, :3].sum() > 0.9            # |y| > 5% sits on the edge bins


def test_hl_gauss_head_has_100_outputs_and_predicts_inside_the_range() -> None:
    assert sum(p.numel() for p in SpectrogramNet("hybrid", n_out=100).parameters()) == 14305 + 99 * 33
    cfg = {**CFG, "head": "hlgauss", "hl_gauss": HL}
    data = _data()
    data["frame"]["y"] = np.clip(data["frame"]["y"], -0.04, 0.04)
    result = fit_predict(data, *SPLIT, "numbers", 340, cfg)
    assert np.abs(result["y_hat"]).max() < 0.05 and result["inner_val_mse"] < result["inner_val_zero_mse"]


def _session_bars(day: str = "2024-03-01") -> pd.DataFrame:
    def part(first: str, last: str, session: str, volume: float) -> pd.DataFrame:
        minutes = pd.date_range(f"{day} {first}", f"{day} {last}", freq="1min", tz="Asia/Bangkok")
        return pd.DataFrame({"trade_date": pd.Timestamp(day).date(), "timestamp": minutes,
                             "bar_end": minutes + pd.Timedelta(minutes=1), "close": 100.0 + np.arange(len(minutes)) % 3,
                             "volume": volume, "session": session, "is_complete": True, "is_set_trading_window": True})
    return pd.concat([part("10:00", "12:29", "morning", 1000.0), part("14:00", "15:58", "afternoon", 500.0)],
                     ignore_index=True)


def test_volume_window_is_aligned_with_the_return_window_and_zero_filled() -> None:
    from src.task3.versions6.pipeline.images import ImageSpec, day_window, volume_image, volume_window

    spec = ImageSpec()
    bars = _session_bars()
    bars = bars[bars["timestamp"].dt.strftime("%H:%M") != "10:30"]          # one minute with no bar
    returns, volume = day_window(bars, spec), volume_window(bars, spec)
    assert len(volume) == len(returns.returns) == 240
    assert (volume[returns.n_pad:] == 0).sum() == 1                          # the missing minute has volume 0
    assert volume[-1] == 500.0 and volume_image(volume, spec, 0.18).shape == (17, 27)
    assert np.isfinite(volume_image(np.zeros(240), spec, 0.18)).all()        # an all-zero day does not blow up


def test_prior_day_stack_orders_oldest_first_and_flags_absent_days() -> None:
    from src.task3.versions6.pipeline.images import ImageSpec
    from src.task3.versions6.pipeline.m2 import _prior_day_stack

    spec = ImageSpec()
    calendar = ["2024-03-01", "2024-03-04", "2024-03-05"]
    rng = np.random.default_rng(0)
    bars = pd.concat([_session_bars(d).assign(close=lambda x: 100 + rng.normal(0, 1, len(x)).cumsum())
                      for d in calendar[:2]] + [_session_bars("2024-03-05")], ignore_index=True)
    population = pd.DataFrame({"origin": [pd.Timestamp(d).date() for d in calendar]})
    stack, missing = _prior_day_stack(bars, population, spec, calendar, 3)
    assert stack.shape == (3, 3, 17, 27)
    assert missing.tolist() == [[True, True, False], [True, False, False], [False, False, False]]
    assert np.array_equal(stack[1, 2], stack[2, 1])    # origin 03-04's own image is origin 03-05's t-1
    assert np.array_equal(stack[0, 2], stack[2, 0])    # origin 03-01's own image is origin 03-05's t-2


def test_multi_channel_path_learns_and_ignores_absent_days() -> None:
    rng = np.random.default_rng(0)
    n = 480
    image = rng.normal(size=(n, 2, 17, 27)).astype(np.float32)
    missing = np.zeros((n, 2), dtype=bool)
    missing[:5, 0] = True
    image[:5, 0] = 0.0
    y = 0.01 * image[:, 1, 3, :].mean(axis=1) * 5 + 0.001 * rng.normal(size=n)
    data = {"image": image, "numbers": rng.normal(size=(n, 8)), "frame": pd.DataFrame({"y": y}), "missing": missing}
    result = fit_predict(data, *SPLIT, "image", 340, CFG)
    assert result["inner_val_mse"] < 0.7 * result["inner_val_zero_mse"]
    assert sum(p.numel() for p in SpectrogramNet("hybrid", n_channels=3).parameters()) == 14305 + 2 * 72


def test_extra_rows_get_the_same_scaling_and_network_as_test_rows() -> None:
    data = _data()
    test = SPLIT[2]
    plain = fit_predict(data, *SPLIT, "hybrid", 340, CFG)
    with_extra = fit_predict(data, *SPLIT, "hybrid", 340, CFG, extra=(data["image"][test], data["numbers"][test]))
    assert np.array_equal(plain["y_hat"], with_extra["y_hat"])                 # scoring extra rows changes nothing
    assert np.allclose(with_extra["y_hat_extra"], with_extra["y_hat"], atol=1e-6)  # same rows -> same answer
