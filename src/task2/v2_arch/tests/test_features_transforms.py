"""Tests for v2 feature transforms: Winsorizer, rolling z-score, new features."""

import numpy as np
import pandas as pd
import pytest

from v2_arch.features import (
    GROUP_FEATURES,
    FEAT_EPS,
    Winsorizer,
    build_features,
    complete_cases,
    enabled_features,
    rolling_zscore,
)


class TestGroupFeatures:
    def test_calendar_group_removed(self):
        assert "calendar" not in GROUP_FEATURES

    def test_new_features_present(self):
        names = enabled_features()
        assert "mom_diff_1_5" in names
        assert "gap_rv_ratio" in names

    def test_dropped_features_absent(self):
        names = enabled_features()
        for dropped in ("dist_sma50", "sma_spread_10_30", "rv20", "dow_sin", "dow_cos", "r3", "r10"):
            assert dropped not in names

    def test_feature_count(self):
        assert len(enabled_features()) == 13

    def test_unknown_group_raises(self):
        with pytest.raises(ValueError, match="unknown feature groups"):
            enabled_features(["nonexistent"])


class TestNewFeatures:
    @pytest.fixture()
    def feats(self):
        from conftest import make_daily_fixture
        df = make_daily_fixture("KBANK", "2024-01-01", "2024-06-30", seed=42)
        return build_features(df, None)

    def test_mom_diff_1_5_equals_r1_minus_r5(self, feats):
        expected = feats["r1"] - feats["r5"]
        pd.testing.assert_series_equal(feats["mom_diff_1_5"], expected, check_names=False)

    def test_gap_rv_ratio_formula(self, feats):
        expected = feats["gap"] / (feats["rv5"] + FEAT_EPS)
        mask = feats["gap_rv_ratio"].notna()
        np.testing.assert_allclose(
            feats.loc[mask, "gap_rv_ratio"].to_numpy(),
            expected.loc[mask].to_numpy(),
            rtol=1e-10,
        )

    def test_gap_rv_ratio_nan_when_rv5_nan(self, feats):
        mask_rv5_nan = feats["rv5"].isna()
        assert mask_rv5_nan.any(), "rv5 should have NaN warmup rows"
        assert feats.loc[mask_rv5_nan, "gap_rv_ratio"].isna().all()


class TestWinsorizer:
    def test_fit_uses_quantiles_of_provided_data(self):
        rng = np.random.default_rng(99)
        data = pd.DataFrame({"a": rng.normal(0, 1, 200), "b": rng.uniform(0, 1, 200)})
        train_data = data.iloc[:100]
        w = Winsorizer(lower_q=0.01, upper_q=0.99, columns=["a", "b"]).fit(train_data)
        assert w.lower_[0] < w.upper_[0]
        assert w.columns == ["a", "b"]

    def test_transform_clips_beyond_bounds(self):
        data = pd.DataFrame({"a": [0.0, 0.5, 1.0, 100.0, -100.0]})
        w = Winsorizer(lower_q=0.25, upper_q=0.75, columns=["a"]).fit(data)
        clipped = w.transform(data)
        assert clipped["a"].max() == w.upper_[0]
        assert clipped["a"].min() == w.lower_[0]

    def test_transform_preserves_nans(self):
        data = pd.DataFrame({"a": [0.0, np.nan, 1.0]})
        w = Winsorizer(lower_q=0.01, upper_q=0.99, columns=["a"]).fit(data)
        clipped = w.transform(data)
        assert clipped["a"].isna().sum() == 1

    def test_fit_only_uses_train_subset(self):
        rng = np.random.default_rng(7)
        full = pd.DataFrame({"x": rng.normal(0, 1, 1000)})
        train = full.iloc[:100]
        w = Winsorizer(lower_q=0.01, upper_q=0.99, columns=["x"]).fit(train)
        q01 = float(np.nanquantile(train["x"], 0.01))
        q99 = float(np.nanquantile(train["x"], 0.99))
        assert abs(float(w.lower_[0]) - q01) < 1e-12
        assert abs(float(w.upper_[0]) - q99) < 1e-12

    def test_state_roundtrip(self):
        data = pd.DataFrame({"a": np.arange(100, dtype="float64")})
        w = Winsorizer(lower_q=0.05, upper_q=0.95, columns=["a"]).fit(data)
        w2 = Winsorizer.from_state(w.state())
        assert w2.columns == w.columns
        np.testing.assert_array_equal(w2.lower_, w.lower_)
        np.testing.assert_array_equal(w2.upper_, w.upper_)

    def test_missing_column_skipped(self):
        data = pd.DataFrame({"a": [1.0, 2.0], "b": [3.0, 4.0]})
        w = Winsorizer(lower_q=0.01, upper_q=0.99, columns=["a", "nonexistent"]).fit(data)
        assert w.columns == ["a"]

    def test_no_columns_raises(self):
        with pytest.raises(ValueError, match="no winsorize columns"):
            Winsorizer(columns=["missing"]).fit(pd.DataFrame({"other": [1.0]}))


class TestRollingZscore:
    def test_causality(self):
        vals = np.arange(30, dtype="float64")
        df = pd.DataFrame({"x": vals})
        result = rolling_zscore(df, ["x"], window=5)
        for t in range(4, 30):
            w = vals[t - 4 : t + 1]
            w_std = float(pd.Series(w).std())
            expected = (vals[t] - w.mean()) / w_std if w_std > 0 else np.nan
            if w_std < 1e-15:
                assert pd.isna(result.loc[t, "x"])
            else:
                assert abs(result.loc[t, "x"] - expected) < 1e-10

    def test_warmup_nans(self):
        df = pd.DataFrame({"x": np.arange(20, dtype="float64")})
        result = rolling_zscore(df, ["x"], window=10)
        assert result["x"].iloc[:9].isna().all()
        assert result["x"].iloc[9:].notna().all()

    def test_zero_std_becomes_nan(self):
        df = pd.DataFrame({"x": [1.0] * 15})
        result = rolling_zscore(df, ["x"], window=10)
        assert result["x"].iloc[9:].isna().all()

    def test_missing_column_skipped(self):
        df = pd.DataFrame({"a": [1.0, 2.0]})
        result = rolling_zscore(df, ["nonexistent"], window=5)
        assert "a" in result.columns
