from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.target import build_outcomes
from next_day_arch.target import SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET, configured_target
import pytest


def test_next_session_target_aligns_to_following_trading_day_and_maps_tie_to_not_up():
    dates = pd.to_datetime(["2026-08-26", "2026-08-27", "2026-08-28"])
    daily = pd.DataFrame({"symbol": "KBANK", "trade_date": dates})
    labels = pd.DataFrame(
        {
            "symbol": "KBANK",
            "trade_date": dates,
            "label_close": [100.0, 101.0, 101.0],
        }
    )

    outcomes = build_outcomes(daily, labels)

    assert outcomes["target"].tolist()[:2] == [1.0, 0.0]
    assert outcomes["outcome_date"].tolist()[:2] == list(dates[1:])
    assert np.isclose(outcomes.loc[0, "next_session_return"], 0.01)
    assert pd.isna(outcomes.loc[2, "target"])
    assert pd.isna(outcomes.loc[2, "outcome_date"])


def test_missing_current_or_next_close_does_not_create_a_false_not_up_label():
    dates = pd.to_datetime(["2026-08-25", "2026-08-26", "2026-08-27"])
    daily = pd.DataFrame({"symbol": "ADVANC", "trade_date": dates})
    labels = pd.DataFrame(
        {
            "symbol": "ADVANC",
            "trade_date": dates,
            "label_close": [200.0, np.nan, 201.0],
        }
    )

    outcomes = build_outcomes(daily, labels)

    assert outcomes["target"].isna().all()
    assert outcomes["next_session_return"].isna().all()


def test_same_day_target_uses_matching_symbol_date_open_and_final_close():
    # Deliberately shuffled, non-default index; cutoff closes disagree with labels.
    daily = pd.DataFrame({
        "symbol": ["KBANK", "ADVANC", "KBANK", "ADVANC"],
        "trade_date": pd.to_datetime(["2026-08-28", "2026-08-27", "2026-08-27", "2026-08-28"]),
        "open": [100., 200., 100., 200.], "close": [1., 1000., 1000., 1.],
    }, index=[9, 3, 7, 2])
    label = daily[["symbol", "trade_date"]].copy()
    label["label_close"] = [101., 199., 100., 202.]
    result = build_outcomes(daily, label.iloc[::-1], target_name=SAME_DAY_TARGET)
    assert result.index.tolist() == daily.index.tolist()
    assert result.target.tolist() == [1., 0., 0., 1.]
    np.testing.assert_allclose(result.target_return, [.01, -.005, 0., .01])
    assert result.outcome_date.tolist() == daily.trade_date.tolist()


@pytest.mark.parametrize("opening,closing", [
    (np.nan, 100.), (100., np.nan), (0., 100.), (-1., 100.),
    (100., 0.), (np.inf, 100.), (100., np.inf),
])
def test_invalid_same_day_prices_remain_unlabeled(opening, closing):
    daily = pd.DataFrame({"symbol": ["KBANK"], "trade_date": [pd.Timestamp("2026-08-28")], "open": [opening]})
    label = daily[["symbol", "trade_date"]].assign(label_close=closing)
    result = build_outcomes(daily, label, target_name=SAME_DAY_TARGET)
    assert pd.isna(result.target.iloc[0])
    assert pd.isna(result.target_return.iloc[0])


def test_same_day_target_is_independent_of_previous_and_next_session_closes():
    dates = pd.bdate_range("2026-08-26", periods=3)
    daily = pd.DataFrame({"symbol": "KBANK", "trade_date": dates, "open": 100.})
    labels = daily[["symbol", "trade_date"]].assign(label_close=[99., 101., 98.])
    before = build_outcomes(daily, labels, target_name=SAME_DAY_TARGET)
    labels.loc[[0, 2], "label_close"] = [1000., 1.]
    after = build_outcomes(daily, labels, target_name=SAME_DAY_TARGET)
    pd.testing.assert_series_equal(before.iloc[1], after.iloc[1])
    labels.loc[1, "label_close"] = 99.
    assert build_outcomes(daily, labels, target_name=SAME_DAY_TARGET).target.iloc[1] == 0.


def test_unknown_target_fails_instead_of_using_legacy_labels():
    with pytest.raises(ValueError, match="unsupported target"):
        configured_target({"target": {"name": "typo"}})


def test_next_open_close_target_uses_next_trading_session_and_its_own_open():
    dates = pd.to_datetime(['2026-10-16', '2026-10-19', '2026-10-20', '2026-10-21'])
    daily = pd.DataFrame({'symbol': 'KBANK', 'trade_date': dates, 'open': [100., 200., 300., 400.]})
    labels = daily[['symbol', 'trade_date']].assign(label_close=[999., 201., 299., 400.])
    result = build_outcomes(daily, labels, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    assert result.target.iloc[:3].tolist() == [1., 0., 0.]
    assert result.outcome_date.iloc[:3].tolist() == dates[1:].tolist()
    np.testing.assert_allclose(result.target_return.iloc[:3], [.005, -1 / 300, 0.])
    assert pd.isna(result.target.iloc[-1])
    # Current final close is neither required nor part of the target.
    labels.loc[0, 'label_close'] = np.nan
    after = build_outcomes(daily, labels, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    columns = ['next_label_close', 'next_open', 'outcome_date', 'target', 'target_return']
    pd.testing.assert_series_equal(result.loc[0, columns], after.loc[0, columns])


def test_next_open_close_missing_prices_do_not_skip_to_later_sessions():
    dates = pd.bdate_range('2026-10-16', periods=4)
    daily = pd.DataFrame({'symbol': 'KBANK', 'trade_date': dates, 'open': [100., np.nan, 300., 400.]})
    labels = daily[['symbol', 'trade_date']].assign(label_close=[100., 200., np.nan, 401.])
    result = build_outcomes(daily, labels, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    assert result.target.isna().tolist() == [True, True, False, True]
    assert result.outcome_date.iloc[0] == dates[1]
    assert result.outcome_date.iloc[1] == dates[2]


def test_next_open_close_is_grouped_and_preserves_shuffled_input_index():
    daily = pd.DataFrame({'symbol': ['KBANK','ADVANC','KBANK','ADVANC'],
                          'trade_date': pd.to_datetime(['2026-10-19','2026-10-16','2026-10-16','2026-10-19']),
                          'open': [100.,200.,100.,200.]}, index=[8,3,7,1])
    label = daily[['symbol','trade_date']].assign(label_close=[101.,1000.,999.,199.])
    result = build_outcomes(daily, label.iloc[::-1], target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    assert result.index.tolist() == daily.index.tolist()
    assert pd.isna(result.target.loc[8]) and pd.isna(result.target.loc[1])
    assert result.target.loc[7] == 1. and result.target.loc[3] == 0.
