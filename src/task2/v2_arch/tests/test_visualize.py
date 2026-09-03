"""P1.5/P2.5 tests: stat primitives, diagnostics panels and leakage gates."""

import numpy as np
import pandas as pd
import pytest

from conftest import rising_closes_frame
from v2_arch.visualize import (
    autocorrelation,
    ks_statistic,
    plot_data_diagnostics,
    plot_feature_report,
    separation_accuracy,
)


class TestKsStatistic:
    def test_identical_samples_zero(self):
        x = np.linspace(0.0, 1.0, 100)
        assert ks_statistic(x, x) == 0.0

    def test_disjoint_samples_one(self):
        a = np.linspace(0.0, 1.0, 50)
        b = np.linspace(5.0, 6.0, 50)
        assert ks_statistic(a, b) == 1.0

    def test_nan_rows_are_dropped(self):
        a = np.array([1.0, np.nan, 3.0])
        assert ks_statistic(a, np.array([1.0, 3.0])) == 0.0


class TestSeparationAccuracy:
    def test_perfectly_separating_feature_scores_one(self):
        y = np.array([0.0, 1.0] * 30)
        assert separation_accuracy(y.copy(), y) > 0.99

    def test_pure_noise_stays_below_gate(self):
        rng = np.random.default_rng(0)
        y = rng.integers(0, 2, size=400).astype(float)
        x = rng.normal(size=400)
        assert separation_accuracy(x, y) < 0.90


class TestAutocorrelation:
    def test_ar1_has_strong_lag1(self):
        rng = np.random.default_rng(3)
        values = [0.0]
        for _ in range(600):
            values.append(0.8 * values[-1] + rng.normal(scale=0.5))
        acf = autocorrelation(values)
        assert len(acf) == 10
        assert acf[1] > 0.5

    def test_constant_series_is_nan(self):
        acf = autocorrelation(np.zeros(50))
        assert all(np.isnan(v) for v in acf.values())


class TestDataDiagnostics:
    def test_panels_and_flags_written(self, daily_fixture_kbank, tmp_path):
        flags = plot_data_diagnostics(daily_fixture_kbank, "KBANK", "1d", tmp_path)
        assert (tmp_path / "diagnostics_KBANK_1d.png").exists()
        md = tmp_path / "flags_KBANK_1d.md"
        assert md.exists() and "daily σ" in md.read_text(encoding="utf-8")
        assert flags["n_rows"] == len(daily_fixture_kbank)
        assert flags["sigma_daily"]["status"] in {"ok", "warn"}
        assert 0.0 <= flags["up_share"]["value"] <= 1.0
        assert flags["zero_volume_days"]["count"] == 0

    def test_rising_closes_trigger_up_share_stop(self, tmp_path):
        df = rising_closes_frame(n=120)
        flags = plot_data_diagnostics(df, "KBANK", "1d", tmp_path)
        assert flags["up_share"]["status"] == "stop"
        assert "STOP" in (tmp_path / "flags_KBANK_1d.md").read_text(encoding="utf-8")

    def test_unknown_symbol_raises(self, daily_fixture_kbank, tmp_path):
        with pytest.raises(ValueError):
            plot_data_diagnostics(daily_fixture_kbank, "NOPE", "1d", tmp_path)


def _report_inputs(seed: int = 0):
    rng = np.random.default_rng(seed)
    n = 120
    labels = pd.Series(["train"] * 80 + ["valid"] * 15 + ["test"] * 25)
    y = pd.Series(rng.integers(0, 2, size=n).astype(float))
    leak = y + rng.normal(0.0, 0.01, size=n)
    noise = rng.normal(size=n)
    return pd.DataFrame({"leak": leak, "noise": noise}), y, labels


class TestFeatureReport:
    def test_leaky_feature_triggers_gate_stop(self, tmp_path):
        X, y, labels = _report_inputs(seed=0)
        report = plot_feature_report(X, y, labels, tmp_path, symbol="T")
        assert report["gate_stop"] is True
        assert report["perfect_separation"], "expected leak feature flagged"
        assert any("|ρ| gate" in reason for reason in report["reasons"])
        for name in ("feature_distributions_T.png", "feature_correlation_T.png", "feature_violins_T.png"):
            assert (tmp_path / name).exists()
        md = (tmp_path / "flags_features_T.md").read_text(encoding="utf-8")
        assert "STOP" in md

    def test_drift_statistic_bounded(self, tmp_path):
        X, y, labels = _report_inputs(seed=1)
        report = plot_feature_report(X, y, labels, tmp_path, symbol="D")
        drift = report["worst_holdout_drift"]
        assert drift["split"] == "test"
        assert drift["feature"] in X.columns
        assert 0.0 <= drift["ks"] <= 1.0

    def test_short_splits_raise(self, tmp_path):
        X = pd.DataFrame({"a": np.arange(20, dtype=float)})
        y = pd.Series([0, 1] * 10, dtype=float)
        labels = pd.Series(["train"] * 19 + ["test"])
        with pytest.raises(ValueError):
            plot_feature_report(X, y, labels, tmp_path, symbol="S")
