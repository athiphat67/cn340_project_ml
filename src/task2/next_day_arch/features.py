"""Cutoff-safe features for the next-session target.

The original v3 features use bars available by 16:00.  The additional
official-close family deliberately lags the canonical closing price by one
session because the current session's official close is not known at the
prediction cutoff.  Peer features are the cross-symbol mean excluding the
row's own symbol; with the configured two-stock universe this is the other
stock's lagged feature on the same prediction date.
"""

from __future__ import annotations

import pandas as pd

from v3_arch import features as v3_features


OWN_OFFICIAL_CLOSE_FEATURES = [
    "off_dist_sma5",
    "off_upfrac20",
    "off_cum10",
    "off_std3",
    "off_dist_sma20",
    "off_dist_ema20",
    "off_mean20",
    "off_std20",
    "off_upfrac60",
    "off_dist_ema40",
    "off_dist_sma60",
]
PEER_OFFICIAL_CLOSE_FEATURES = [
    "peer_off_upfrac60",
    "peer_off_dist_sma60",
]
OFFICIAL_CLOSE_FEATURES = [
    *OWN_OFFICIAL_CLOSE_FEATURES,
    *PEER_OFFICIAL_CLOSE_FEATURES,
]


def enabled_features() -> list[str]:
    """Return all features available to next-session candidate models."""
    return [*v3_features.enabled_features(), *OFFICIAL_CLOSE_FEATURES]


def official_close_features(
    daily: pd.DataFrame,
    label: pd.DataFrame,
) -> pd.DataFrame:
    """Build features using official closes known before the current cutoff."""
    required_daily = {"symbol", "trade_date"}
    required_label = {"symbol", "trade_date", "label_close"}
    if not required_daily.issubset(daily.columns):
        raise ValueError("daily frame must contain symbol and trade_date")
    if not required_label.issubset(label.columns):
        raise ValueError("label frame must contain symbol, trade_date, and label_close")

    closes = label.set_index(["symbol", "trade_date"])["label_close"]
    aligned = daily.loc[:, ["symbol", "trade_date"]].copy()
    aligned["label_close"] = closes.reindex(
        pd.MultiIndex.from_frame(aligned[["symbol", "trade_date"]])
    ).to_numpy()

    parts = []
    for _, group in aligned.groupby("symbol", sort=False):
        official = group["label_close"].astype("float64").reset_index(drop=True)
        known_return = official.pct_change(fill_method=None).shift(1)
        known_up = known_return.gt(0).where(known_return.notna()).astype("float64")
        part = pd.DataFrame(index=group.index)
        part["off_dist_sma5"] = (
            official.shift(1) / official.rolling(5).mean().shift(1) - 1.0
        ).to_numpy()
        part["off_upfrac20"] = known_up.rolling(20).mean().to_numpy()
        part["off_cum10"] = (official.shift(1) / official.shift(11) - 1.0).to_numpy()
        part["off_std3"] = known_return.rolling(3).std().to_numpy()
        part["off_dist_sma20"] = (
            official.shift(1) / official.rolling(20).mean().shift(1) - 1.0
        ).to_numpy()
        part["off_dist_ema20"] = (
            official.shift(1)
            / official.ewm(span=20, adjust=False).mean().shift(1)
            - 1.0
        ).to_numpy()
        part["off_mean20"] = known_return.rolling(20).mean().to_numpy()
        part["off_std20"] = known_return.rolling(20).std().to_numpy()
        part["off_upfrac60"] = known_up.rolling(60).mean().to_numpy()
        part["off_dist_ema40"] = (
            official.shift(1)
            / official.ewm(span=40, adjust=False).mean().shift(1)
            - 1.0
        ).to_numpy()
        part["off_dist_sma60"] = (
            official.shift(1) / official.rolling(60).mean().shift(1) - 1.0
        ).to_numpy()
        parts.append(part)

    own = pd.concat(parts).reindex(daily.index)
    keyed = pd.concat(
        [aligned[["symbol", "trade_date"]], own[OWN_OFFICIAL_CLOSE_FEATURES]],
        axis=1,
    )
    peer_source_names = ["off_upfrac60", "off_dist_sma60"]
    date_groups = keyed.groupby("trade_date", sort=False)
    totals = date_groups[peer_source_names].transform("sum")
    counts = date_groups[peer_source_names].transform("count")
    peer = (totals - keyed[peer_source_names]) / (counts - 1).replace(
        0, float("nan")
    )
    peer.columns = PEER_OFFICIAL_CLOSE_FEATURES
    matrix = pd.concat([own, peer], axis=1).reindex(daily.index)
    return matrix.loc[:, OFFICIAL_CLOSE_FEATURES].astype("float64")


def build_features(daily: pd.DataFrame, label: pd.DataFrame) -> pd.DataFrame:
    """Combine the original cutoff features with lagged official-close features."""
    original = v3_features.build_features(daily)
    official = official_close_features(daily, label)
    return pd.concat([original, official], axis=1).loc[:, enabled_features()]
