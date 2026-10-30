"""Observable history endpoints, missingness and next-session invariance."""
import numpy as np
import pandas as pd

from noon_arch.data import prepare_source
from noon_arch.tests.test_data import minute_source
from dual_metric_arch.config import default_config
from dual_metric_arch.temporal import build_temporal, SequencePreprocessor


def test_temporal_history_preserves_minutes_and_excludes_outcome_prices():
    cfg = default_config()
    source = prepare_source(minute_source(18), cfg)
    dates = source.trade_date.unique()
    identity = pd.DataFrame({"prediction_date": dates[12:15]})
    later = source.copy()
    later.loc[later.trade_date.gt(identity.prediction_date.iloc[0]), ["open", "high", "low", "close"]] *= 3
    for interval in [30, 15, 10, 5, 1]:
        original, audit = build_temporal(source, identity, cfg, interval)
        changed, _ = build_temporal(later, identity, cfg, interval)
        np.testing.assert_array_equal(original[0], changed[0])
        assert audit["history_minutes"] == 1800
        assert all(b["first_candle_start_clock"] >= b["window_start_clock"] for b in audit["bounds"])
        assert all(b["last_candle_end_clock"] - b["window_start_clock"] == 1800 for b in audit["bounds"])
        assert original.shape[0] == len(identity)
        for bound in audit["bounds"]:
            reconstructed_end = bound["first_candle_start_clock"] + sum(d * n for d, n in bound["candle_span_runs"])
            assert reconstructed_end == bound["last_candle_end_clock"]
            assert sum(n for _, n in bound["candle_span_runs"]) == bound["candles"]
            for field in bound["last_position_receptive_fields"]:
                assert field["actual_end_offset_minutes"] == field["newest_candle_end_clock"] - field["oldest_candle_end_clock"]
                assert field["actual_source_span_minutes"] == field["newest_candle_end_clock"] - field["oldest_candle_start_clock"]
        if interval == 30:
            assert any(f["actual_end_offset_minutes"] != f["nominal_end_offset_minutes"]
                       for b in audit["bounds"] for f in b["last_position_receptive_fields"])


def test_temporal_preprocessing_is_training_only_and_retains_missingness():
    train = np.array([[[1., np.nan, 2.], [1., 1., 0.]],
                      [[2., 3., 4.], [1., 1., 0.]]], dtype=np.float32)
    prep = SequencePreprocessor().fit(train)
    before = prep.mean.copy()
    transformed = prep.transform(train * 100)
    np.testing.assert_array_equal(before, prep.mean)
    assert np.isfinite(transformed).all()
    assert transformed.shape[1] == 2 * train.shape[1] + 1
    np.testing.assert_array_equal(transformed[:, -1], (train * 100)[:, -1])
