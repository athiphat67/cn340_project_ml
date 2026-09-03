"""Same-day SET-close target construction for the v3 30-minute architecture.

Label: ``Up = 1`` when ``label_close(d) > label_close(d-1)``, i.e. whether the
current trading day's SET close is higher than the **previous** trading day's,
where ``label_close`` is the SET daily close captured by the canonical 16:00 bar.
Features are known at 16:00 of day ``d`` and predict the direction of day ``d``'s
own 16:30 close, exactly mirroring the v2 same-day convention at 30m granularity.
Ties map to Down (0). The first trading day of each symbol has no previous close,
so its label is NaN. The label_close (16:30) is strictly after the 16:00 feature
cutoff and never enters the feature matrix.
"""

from __future__ import annotations

import pandas as pd


def build_target(daily: pd.DataFrame, label: pd.DataFrame) -> pd.Series:
    """Return the binary up/down target aligned to ``daily``'s index.

    ``daily`` must contain ``symbol`` and ``trade_date``; ``label`` must contain
    ``symbol``, ``trade_date`` and ``label_close``. The target is defined per
    symbol on the label-close series in chronological order as the same-day
    direction ``label_close(d) > label_close(d-1)``; the first per-symbol row has
    no previous close and is left as NaN.
    """
    merged = daily[["symbol", "trade_date"]].merge(
        label[["symbol", "trade_date", "label_close"]],
        on=["symbol", "trade_date"],
        how="left",
    )
    merged = merged.sort_values(["symbol", "trade_date"], kind="stable")
    prev_close = merged.groupby("symbol")["label_close"].shift(1)
    target = (merged["label_close"] > prev_close).astype("float64")
    target[prev_close.isna()] = float("nan")
    target.name = "target"
    return target.reindex(daily.index)


def daily_set_return(daily: pd.DataFrame, label: pd.DataFrame) -> pd.Series:
    """Trailing same-day SET-close return (label_close(d)/label_close(d-1)-1)."""
    merged = daily[["symbol", "trade_date"]].merge(
        label[["symbol", "trade_date", "label_close"]],
        on=["symbol", "trade_date"],
        how="left",
    )
    merged = merged.sort_values(["symbol", "trade_date"], kind="stable")
    prev_close = merged.groupby("symbol")["label_close"].shift(1)
    ret = merged["label_close"] / prev_close - 1.0
    ret[(merged["label_close"] == 0) | prev_close.isna()] = 0.0
    ret.name = "set_return"
    return ret.reindex(daily.index)