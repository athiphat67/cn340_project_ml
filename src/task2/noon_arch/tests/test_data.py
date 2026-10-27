"""Observable source/target and calendar contracts for the morning campaign."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from noon_arch.config import default_config
from noon_arch.data import aggregate_clock, build_clock, prepare_source
from noon_arch.target import daily_prices, build_outcomes


def minute_source(days=70, symbol="KBANK", start="2024-04-01"):
    rng = np.random.default_rng(27)
    rows = []
    last = 100.0
    for day in pd.bdate_range(start, periods=days, tz="Asia/Bangkok"):
        for first, end in [("09:55", "12:30"), ("13:55", "16:38")]:
            index = pd.date_range(f"{day.date()} {first}", f"{day.date()} {end}",
                                  freq="min", inclusive="left", tz="Asia/Bangkok")
            for stamp in index:
                opening = last
                last *= np.exp(rng.normal(0, 0.0006))
                rows.append((stamp, stamp + pd.Timedelta(minutes=1), symbol,
                             opening, max(opening, last) + 0.01,
                             min(opening, last) - 0.01, last, rng.integers(10, 100)))
    return pd.DataFrame(rows, columns=["timestamp", "bar_end", "symbol", "open",
                                      "high", "low", "close", "volume"])


def test_strict_labels_never_skip_invalid_next_session():
    cfg = default_config()
    source = minute_source(5)
    dates = source.timestamp.dt.normalize().unique()
    bad = source.timestamp.eq(dates[2] + pd.Timedelta(hours=12, minutes=29))
    source = source.loc[~bad].copy()
    target = build_outcomes(daily_prices(prepare_source(source, cfg), cfg))
    assert target.outcome_date.iloc[1] == dates[2].tz_localize(None)
    assert pd.isna(target.target.iloc[1])
    assert pd.isna(target.target.iloc[-1])
    tied = daily_prices(prepare_source(source, cfg), cfg)
    tied.loc[1, "morning_close"] = tied.loc[1, "morning_open"]
    assert build_outcomes(tied).target.iloc[0] == 0
    late = source.loc[~(source.timestamp.dt.normalize().eq(dates[3]) &
                       source.timestamp.dt.hour.eq(9))].copy()
    late = late.loc[~(late.timestamp.eq(dates[3] + pd.Timedelta(hours=10)))]
    assert not daily_prices(prepare_source(late, cfg), cfg).morning_valid.iloc[3]


def test_clock_preserves_gaps_whole_day_and_equivalent_endpoints():
    cfg = default_config()
    source = minute_source(3)
    missing = source.timestamp.iloc[50]
    source = source.loc[source.timestamp.ne(missing)].copy()
    original = source.copy(deep=True)
    clock, daily = build_clock(prepare_source(source, cfg), cfg)
    assert clock.loc[clock.timestamp.eq(missing), "close"].isna().all()
    ends = []
    for interval in cfg["timeframes"]:
        candles = aggregate_clock(clock, interval)
        end = candles.groupby("trade_date").last()
        ends.append(end.clock_end.to_numpy())
        assert (candles.expected_minutes <= interval).all()
        assert candles.close.iloc[-1] == source.close.iloc[-1]
        assert candles.timestamp.iloc[-1].hour == 16
    for end in ends[1:]:
        np.testing.assert_array_equal(ends[0], end)
    assert daily.complete.all()
    pd.testing.assert_frame_equal(source, original)


def test_historical_afternoon_calendar_and_source_validation():
    cfg = default_config()
    source = minute_source(1, start="2024-03-22")
    source = source.loc[~source.timestamp.dt.hour.eq(13)]
    source = source.loc[~((source.timestamp.dt.hour == 14) & (source.timestamp.dt.minute < 25))]
    clock, _ = build_clock(prepare_source(source, cfg), cfg)
    afternoon = clock.loc[clock.phase.eq("afternoon")]
    assert afternoon.timestamp.iloc[0].strftime("%H:%M") == "14:25"
    with pytest.raises(ValueError, match="duplicate"):
        prepare_source(pd.concat([source, source.iloc[:1]]), cfg)
    naive = source.copy()
    naive["timestamp"] = naive.timestamp.dt.tz_localize(None)
    with pytest.raises(ValueError, match="timezone"):
        prepare_source(naive, cfg)


def test_incomplete_closing_session_is_not_a_completed_prediction_day():
    cfg = default_config()
    source = minute_source(2)
    first = source.timestamp.dt.normalize().iloc[0]
    source = source.loc[~(source.timestamp.dt.normalize().eq(first) & source.timestamp.dt.hour.eq(16))]
    clock, daily = build_clock(prepare_source(source, cfg), cfg)
    assert not daily.complete.iloc[0]
    assert clock.loc[clock.trade_date.eq(first.tz_localize(None)), "session_close"].isna().all()
