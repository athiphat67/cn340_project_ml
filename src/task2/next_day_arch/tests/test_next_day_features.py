from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.features import (
    OFFICIAL_CLOSE_FEATURES,
    official_close_features,
)


def _frames(n_days: int = 90) -> tuple[pd.DataFrame, pd.DataFrame]:
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    daily = pd.concat(
        [
            pd.DataFrame({"symbol": symbol, "trade_date": dates})
            for symbol in ("KBANK", "ADVANC")
        ],
        ignore_index=True,
    )
    label = daily.copy()
    day_number = np.tile(np.arange(n_days), 2)
    symbol_offset = np.repeat([0.0, 50.0], n_days)
    label["label_close"] = (
        100.0 + symbol_offset + day_number + np.sin(day_number)
    )
    return daily, label


def test_official_close_features_have_expected_order_and_are_finite_after_warmup():
    daily, label = _frames()

    matrix = official_close_features(daily, label)

    assert list(matrix.columns) == OFFICIAL_CLOSE_FEATURES
    for symbol in ("KBANK", "ADVANC"):
        rows = daily["symbol"].eq(symbol)
        assert matrix.loc[rows].iloc[62:].notna().all(axis=None)


def test_current_official_close_cannot_change_current_cutoff_features():
    daily, label = _frames()
    baseline = official_close_features(daily, label)
    changed = label.copy()
    row = daily.index[daily["symbol"].eq("KBANK")][70]
    changed.loc[row, "label_close"] *= 10.0

    mutated = official_close_features(daily, changed)

    pd.testing.assert_series_equal(baseline.loc[row], mutated.loc[row])
    assert not baseline.loc[row + 1].equals(mutated.loc[row + 1])


def test_peer_features_are_lagged_other_symbol_features():
    daily, label = _frames()

    matrix = official_close_features(daily, label)
    kb_rows = daily.index[daily["symbol"].eq("KBANK")]
    adv_rows = daily.index[daily["symbol"].eq("ADVANC")]

    np.testing.assert_allclose(
        matrix.loc[kb_rows, "peer_off_upfrac60"].to_numpy(),
        matrix.loc[adv_rows, "off_upfrac60"].to_numpy(),
        equal_nan=True,
    )
    np.testing.assert_allclose(
        matrix.loc[adv_rows, "peer_off_dist_sma60"].to_numpy(),
        matrix.loc[kb_rows, "off_dist_sma60"].to_numpy(),
        equal_nan=True,
    )
