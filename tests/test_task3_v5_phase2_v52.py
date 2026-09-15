from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from src.task3.versions5.pipeline.phase2_v52 import _supporting, composite_block, member_features

BANGKOK = ZoneInfo('Asia/Bangkok')


def _bars(day: date, poison: float | None = None) -> pd.DataFrame:
    rows = []
    for minute, price in [(time(10, 0), 100.0), (time(10, 1), 101.0),
                          (time(15, 58), 102.0)]:
        stamp = datetime.combine(day, minute, BANGKOK)
        rows.append({'trade_date': day, 'timestamp': stamp,
                     'bar_end': stamp+timedelta(minutes=1), 'open': price,
                     'high': price+1, 'low': price-1, 'close': price,
                     'is_complete': True, 'is_set_trading_window': True})
    if poison is not None:
        stamp = datetime.combine(day, time(15, 59), BANGKOK)
        rows.append({'trade_date': day, 'timestamp': stamp,
                     'bar_end': stamp+timedelta(minutes=1), 'open': poison,
                     'high': poison, 'low': poison, 'close': poison,
                     'is_complete': True, 'is_set_trading_window': True})
    return pd.DataFrame(rows)


def test_member_transforms_ignore_every_bar_after_the_cutoff():
    day = date(2025, 1, 2)
    clean = member_features(_bars(day), [day], 15*3600+59*60)
    poisoned = member_features(_bars(day, poison=9999), [day], 15*3600+59*60)
    pd.testing.assert_frame_equal(clean, poisoned)


def test_member_transform_matches_the_v52_volatility_units():
    day = date(2025, 1, 2)
    result = member_features(_bars(day), [day], 15*3600+59*60)
    closes = np.array([100.0, 101.0, 102.0])
    expected = np.sqrt(np.square(np.diff(np.log(closes))).sum()/2)
    assert result.realized_volatility_per_bar.iloc[0] == expected
    assert result.open_to_cutoff_return.iloc[0] == pytest.approx(0.02)


def test_composite_uses_equal_weight_and_target_relative_return():
    members = {
        'A': pd.DataFrame({'open_to_cutoff_return':[0.01], 'intraday_range':[0.02],
                           'realized_volatility_per_bar':[0.03]}),
        'B': pd.DataFrame({'open_to_cutoff_return':[-0.01], 'intraday_range':[0.04],
                           'realized_volatility_per_bar':[0.05]}),
    }
    own = pd.DataFrame({'open_to_cutoff_return':[0.02]})
    block = composite_block(members, ['A','B'], own, 'market')
    assert block.market_open_to_cutoff_return.iloc[0] == 0.0
    assert block.market_intraday_range.iloc[0] == 0.03
    assert block.market_relative_return.iloc[0] == 0.02
    assert block.market_breadth.iloc[0] == 0.5


def test_supporting_bootstrap_resamples_every_fold():
    rows = []
    for fold, parent_prediction in ((1, 2.0), (2, 0.0)):
        for index in range(20):
            rows.append({'fold_id': fold, 'trade_date': date(2025, fold, index+1),
                         'actual_close': 0.0, 'predicted_close': parent_prediction})
    parent = pd.DataFrame(rows)
    child = parent.copy()
    child['predicted_close'] = 1.0
    config = {'diagnostics': {'bootstrap_seed': 340, 'bootstrap_repetitions': 500,
                              'block_length_sessions': 5, 'confidence': 0.90,
                              'dm_hac_lags': 3}}
    result = _supporting(child, parent, config)
    # Fold 1 favors the child by 3 squared-error units; fold 2 favors the parent by 1.
    # Sampling only fold 1 would incorrectly center the interval at 3 instead of 1.
    assert result['mean'] == pytest.approx(1.0)
    low, high = result['block_bootstrap_90pct']
    assert low == pytest.approx(1.0)
    assert high == pytest.approx(1.0)
