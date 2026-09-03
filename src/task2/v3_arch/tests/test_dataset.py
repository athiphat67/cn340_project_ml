"""T02: dataset assembly seam — cutoff daily, VWAP, target, features, weights, splits."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from conftest import make_10m_fixture
from v3_arch import build_splits_30m, dataset as ds_mod, features as feats

DAYS = ["2024-02-26", "2024-02-27", "2024-02-28", "2024-02-29", "2024-03-01"]

ALL_GROUPS = list(feats.GROUP_FEATURES)  # momentum, trend, oscillator, volatility, volume, gap


def _business_days(n: int = 90, start: str = "2023-01-02") -> list[str]:
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


def _combined_fixture(symbol: str = "KBANK", dates: list[str] | None = None, seed: int = 21) -> pd.DataFrame:
    dates = dates or DAYS
    df = make_10m_fixture(symbol, dates=dates, seed=seed)
    out = build_splits_30m.resample_30m(df)
    out["symbol"] = symbol
    split_cut = 0.7
    split_lookup = {
        d: ("train" if i < int(len(dates) * split_cut) else "valid")
        for i, d in enumerate(sorted(out["trade_date"].unique()))
    }
    out["split"] = out["trade_date"].map(split_lookup)
    return out


class TestCutoffDaily:
    def test_one_row_per_day_with_vwap(self):
        combined = _combined_fixture()
        daily = feats.build_cutoff_daily(combined)
        assert daily.groupby(["symbol", "trade_date"]).size().eq(1).all()
        assert "vwap" in daily.columns
        assert not daily["vwap"].isna().any()

    def test_uses_only_cutoff_bars(self):
        # Feature close must be the 15:30 close, not the 16:00 label close.
        combined = _combined_fixture(dates=DAYS[:2])
        daily = feats.build_cutoff_daily(combined)
        label = feats.build_cutoff_label(combined)
        d0 = daily[daily["trade_date"].astype(str) == DAYS[0]].iloc[0]
        lab_close = label[label["trade_date"].astype(str) == DAYS[0]]["label_close"].iloc[0]
        closes_1530 = combined[
            (combined["trade_date"].astype(str) == DAYS[0])
            & (combined["timestamp"].dt.hour == 15)
            & (combined["timestamp"].dt.minute == 30)
        ]["close"].iloc[0]
        assert abs(d0["close"] - closes_1530) < 1e-9
        # label close uses the 16:30 SET close, which differs from the 15:30 bar
        assert not np.isclose(d0["close"], lab_close)

    def test_vwap_between_low_and_high(self):
        combined = _combined_fixture()
        daily = feats.build_cutoff_daily(combined)
        assert (daily["vwap"] >= daily["low"] * 0.999).all()
        assert (daily["vwap"] <= daily["high"] * 1.001).all()


class TestFeatures:
    def test_feature_columns(self):
        daily = feats.build_cutoff_daily(_combined_fixture())
        X = feats.build_features(daily)
        assert list(X.columns) == feats.enabled_features()
        assert len(X.columns) == 15  # 13 grouped v2 + 2 new Zone-B

    def test_new_zone_b_features_present_and_finite_in_sample(self):
        daily = feats.build_cutoff_daily(_combined_fixture())
        X = feats.build_features(daily)
        assert {"r_open_to_cutoff", "vwap_drift"} <= set(X.columns)
        # For a trading day the gap and r_open_to_cutoff are finite once history exists
        tail = X.tail(1).iloc[0]
        assert np.isfinite(tail["r_open_to_cutoff"])
        assert np.isfinite(tail["vwap_drift"])

    def test_no_label_bar_leaks_into_features(self):
        # r1 must use the previous day's cutoff close, never today's label close.
        dates = _business_days(30)
        combined = _combined_fixture(dates=dates)
        daily = feats.build_cutoff_daily(combined)
        X = feats.build_features(daily)
        # r1 = close.shift(1)/close.shift(2)-1, so r1 at position i uses dates i-1 and i-2.
        i = 2
        c_prev1 = daily[daily["trade_date"].astype(str) == dates[i - 1]]["close"].iloc[0]
        c_prev2 = daily[daily["trade_date"].astype(str) == dates[i - 2]]["close"].iloc[0]
        r1 = X.iloc[i]["r1"]
        assert abs(r1 - (c_prev1 / c_prev2 - 1.0)) < 1e-9
        assert X.iloc[1]["r1"] != X.iloc[1]["r1"]  # warmup NaN


class TestTargetAndWeights:
    def test_target_is_same_day_set_close(self):
        combined = _combined_fixture(dates=DAYS[:3])
        daily = feats.build_cutoff_daily(combined)
        label = feats.build_cutoff_label(combined)
        import v3_arch.target as target_mod

        y = target_mod.build_target(daily, label)
        lab0 = label[label["trade_date"].astype(str) == DAYS[0]]["label_close"].iloc[0]
        lab1 = label[label["trade_date"].astype(str) == DAYS[1]]["label_close"].iloc[0]
        # same-day: row d = close(d) > close(d-1); first row has no previous close -> NaN
        assert y.isna().iloc[0]
        assert y.iloc[1] == (1.0 if lab1 > lab0 else 0.0)

    def test_first_row_target_nan(self):
        daily = feats.build_cutoff_daily(_combined_fixture())
        label = feats.build_cutoff_label(_combined_fixture())
        import v3_arch.target as target_mod

        y = target_mod.build_target(daily, label)
        assert y.isna().iloc[0]  # first day has no previous close -> NaN

    def test_sample_weight_is_abs_return_times_decay(self):
        combined = _combined_fixture(dates=DAYS)
        daily = feats.build_cutoff_daily(combined)
        import v3_arch.target as target_mod
        import v3_arch.sample_weight as sw

        label = feats.build_cutoff_label(combined)
        ret = target_mod.daily_set_return(daily, label).fillna(0.0)
        w = sw.sample_weight_from_dates(ret, pd.to_datetime(daily["trade_date"]), lam=0.1)
        assert w.min() >= 0.0
        # weight = |same-day trailing return| * exp(-lam * age_days); decay is non-increasing with age
        dates = pd.to_datetime(daily["trade_date"])
        age = (dates.max() - dates).dt.days.astype("float64")
        import math

        expected = ret.abs() * age.map(lambda a: math.exp(-0.1 * a))
        assert w.sub(expected).abs().max() < 1e-12
        # an older day with the same absolute return must not be weighted more than a newer one
        assert age.iloc[0] > age.iloc[-1]
        assert math.exp(-0.1 * age.iloc[0]) <= math.exp(-0.1 * age.iloc[-1])


class TestAssemblySeam:
    def test_assemble_symbol_dataset(self, tmp_path):
        dates = _business_days(90)
        combined = _combined_fixture(dates=dates)
        # write per-split parquets so the seam can load them
        for name in ("train", "valid"):
            sub = combined[combined["split"] == name]
            sub.drop(columns=["split"]).to_parquet(tmp_path / f"{name}.parquet", index=False)

        dataset = ds_mod.assemble_symbol_dataset(
            combined, "KBANK", tmp_path, {"train": "train.parquet", "valid": "valid.parquet"}, lam=0.05
        )
        assert dataset.symbol == "KBANK"
        assert list(dataset.X.columns) == feats.enabled_features()
        # complete-case rows
        n_train = dataset.splits["train"].size
        n_valid = dataset.splits["valid"].size
        assert n_train > 0
        assert n_valid > 0
        view = dataset.view("train")
        assert len(view["X"]) == n_train
        assert len(view["y"]) == n_train
        assert len(view["weight"]) == n_train
        # splits partition the rows
        assert n_train + n_valid == len(dataset.daily)

    def test_gate_report_shape(self):
        combined = _combined_fixture(dates=_business_days(90))
        dataset = ds_mod.assemble_symbol_dataset(
            combined, "KBANK", ".", {"train": "train.parquet", "valid": "valid.parquet"}, lam=0.05
        )
        report = ds_mod.leakage_gate_report(dataset)
        assert "pass" in report and "up_share" in report
        assert 0.0 <= report["up_share"] <= 1.0


class TestTimeGapLeak:
    def test_no_leak_when_features_use_cutoff_bars_only(self):
        combined = _combined_fixture(dates=_business_days(60))
        daily = feats.build_cutoff_daily(combined)
        rep = ds_mod.verify_no_future_bars(daily, combined)
        assert rep["pass"]
        assert rep["violations"] == []
        assert rep["rows_checked"] == len(daily)

    def test_detects_leak_when_1600_bar_enters_features(self):
        # Build features that wrongly include the 16:00-label-bar volume; the gate
        # must flag it because the feature volume then exceeds the <=15:30 sum.
        combined = _combined_fixture(dates=_business_days(40))
        daily_with_leak = feats.build_cutoff_daily(combined).copy()
        leaker = combined[combined["trade_date"] == combined["trade_date"].max()]
        daily_with_leak.loc[
            daily_with_leak["trade_date"] == leaker["trade_date"].iloc[0], "volume"
        ] = float(leaker["volume"][leaker["bar_time"] == "16:00:00"].sum() + leaker["volume"].sum())
        rep = ds_mod.verify_no_future_bars(daily_with_leak, combined)
        assert not rep["pass"]
        assert any("volume" in v for v in rep["violations"])