"""Fixed trading-time windows and future invariance at daily snapshots."""
import numpy as np

from noon_arch.config import default_config
from noon_arch.data import build_clock, aggregate_clock, prepare_source
from noon_arch.features import build_features, TradingWindows
from noon_arch.tests.test_data import minute_source


def test_window_span_coverage_and_missing_time_are_duration_independent():
    cfg = default_config()
    source = prepare_source(minute_source(18), cfg)
    clock, _ = build_clock(source, cfg)
    for interval in cfg["timeframes"]:
        candles = aggregate_clock(clock, interval)
        windows = TradingWindows(candles, clock, cfg["coverage"])
        assert windows.horizon(20) == 600
        assert windows.horizon(60) == 1800
        assert windows.coverage(600).iloc[-1] == 1
        for horizon in [30, 150, 600, 1800]:
            boundary = int(candles.clock_end.iloc[-1]) - horizon
            actual = windows.lag_close(horizon).iloc[-1]
            expected = clock.close.iloc[boundary - 1]
            assert actual == expected
            assert int(candles.clock_end.iloc[-1]) - int(clock.clock_end.iloc[boundary - 1]) == horizon
    # A missing source minute keeps its clock slot and reduces source coverage.
    damaged = clock.copy()
    damaged.loc[damaged.clock_end.gt(damaged.clock_end.max() - 600), "observed"] = False
    windows = TradingWindows(aggregate_clock(damaged, 1), damaged, cfg["coverage"])
    assert windows.mean(windows.c, 600).isna().iloc[-1]
    # Equality at the configured 80% boundary is accepted; one less minute is not.
    damaged.loc[:, "observed"] = True
    final = int(damaged.clock_end.max())
    damaged.loc[damaged.clock_end.gt(final - 120), "observed"] = False
    windows = TradingWindows(aggregate_clock(damaged, 1), damaged, .8)
    assert windows.coverage(600).iloc[-1] == .8
    assert np.isfinite(windows.mean(windows.c, 600).iloc[-1])
    damaged.loc[damaged.clock_end.eq(final - 120), "observed"] = False
    windows = TradingWindows(aggregate_clock(damaged, 1), damaged, .8)
    assert np.isnan(windows.mean(windows.c, 600).iloc[-1])


def test_future_mutation_invariance_and_all_input_shapes():
    cfg = default_config()
    source = prepare_source(minute_source(22), cfg)
    clock, _ = build_clock(source, cfg)
    candles = aggregate_clock(clock, 30)
    features = build_features(candles, clock, cfg)
    assert features["tabular"].shape == (22, 15)
    assert features["tatane"].shape == (22, 441)
    assert features["proposed"].shape == (22, 1, 8, 6)
    assert np.isfinite(features["tatane"][-1]).sum() >= 225
    boundary = clock.trade_date.unique()[15]
    mutated = source.copy()
    future = mutated.timestamp.dt.tz_localize(None).dt.normalize().gt(boundary)
    mutated.loc[future, ["open", "high", "low", "close"]] *= 2
    changed_clock, _ = build_clock(mutated, cfg)
    changed = build_features(aggregate_clock(changed_clock, 30), changed_clock, cfg)
    for model in ["tabular", "tatane", "proposed"]:
        np.testing.assert_allclose(features[model][:16], changed[model][:16], equal_nan=True)
    assert not np.allclose(features["tabular"][-1], changed["tabular"][-1], equal_nan=True)
    finer = build_features(aggregate_clock(clock, 15), clock, cfg)
    for model in ["tabular", "tatane", "proposed"]:
        assert not np.allclose(features[model][-1], finer[model][-1], equal_nan=True)


def test_sparse_session_vwap_is_missing_and_endpoint_prices_are_not_filled():
    import pandas as pd
    from v3_arch.features import V3_FEATURE_ORDER
    cfg = default_config()
    source = minute_source(18)
    final_date = source.timestamp.dt.normalize().iloc[-1]
    keep = source.timestamp.dt.strftime("%H:%M").isin(["09:55", "12:29", "16:35", "16:37"])
    source = source.loc[source.timestamp.dt.normalize().ne(final_date) | keep]
    clock, _ = build_clock(prepare_source(source, cfg), cfg)
    features = build_features(aggregate_clock(clock, 30), clock, cfg)
    assert np.isnan(features["tabular"][-1, V3_FEATURE_ORDER.index("vwap_drift")])
    assert np.isfinite(features["tabular"][-1, V3_FEATURE_ORDER.index("r_open_to_cutoff")])
    windows = TradingWindows(aggregate_clock(clock, 30), clock, .8)
    assert np.isnan(windows.lag_close(30).iloc[-1])
