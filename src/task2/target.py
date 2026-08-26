"""Target construction for Task 2.

Label per build guide decision 0.2: ``Up = 1`` when ``close(t) > close(t-1)``,
otherwise ``Down = 0`` (ties map to Down). The first row of each symbol has no
previous close, so its label is undefined and left as NaN.
"""

from __future__ import annotations

import pandas as pd


def build_target(df: pd.DataFrame) -> pd.Series:
    """Build the binary up/down target aligned to ``df``'s index.

    ``df`` must contain ``symbol``, ``timestamp`` and ``close``. Rows are
    evaluated per symbol in timestamp order regardless of the incoming order.
    """
    needed = {"symbol", "timestamp", "close"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"build_target requires columns {sorted(missing)}")
    ordered = df.sort_values(["symbol", "timestamp"], kind="stable")
    prev_close = ordered.groupby("symbol")["close"].shift(1)
    target = (ordered["close"] > prev_close).astype("float64")
    target[prev_close.isna()] = float("nan")
    target.name = "target"
    return target.reindex(df.index)
