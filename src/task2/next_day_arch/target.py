"""Next-trading-session outcome construction.

For a prediction made on trading day ``d``, Up means that the following
trading session's final SET close is strictly greater than day ``d``'s final
SET close. Ties are Not Up. Missing current or following closes remain
unlabeled instead of silently becoming Not Up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def build_outcomes(daily: pd.DataFrame, label: pd.DataFrame) -> pd.DataFrame:
    """Align target, return, and realization date to each prediction-day row."""
    required_daily = {"symbol", "trade_date"}
    required_label = {"symbol", "trade_date", "label_close"}
    if missing := required_daily - set(daily.columns):
        raise ValueError(f"daily frame is missing columns {sorted(missing)}")
    if missing := required_label - set(label.columns):
        raise ValueError(f"label frame is missing columns {sorted(missing)}")

    base = daily[["symbol", "trade_date"]].copy()
    base["_position"] = np.arange(len(base))
    merged = base.merge(
        label[["symbol", "trade_date", "label_close"]],
        on=["symbol", "trade_date"],
        how="left",
        validate="one_to_one",
    ).sort_values(["symbol", "trade_date"], kind="stable")

    grouped = merged.groupby("symbol", sort=False)
    merged["next_label_close"] = grouped["label_close"].shift(-1)
    merged["outcome_date"] = grouped["trade_date"].shift(-1)
    valid = merged["label_close"].notna() & merged["next_label_close"].notna()
    merged["target"] = np.nan
    merged.loc[valid, "target"] = (
        merged.loc[valid, "next_label_close"] > merged.loc[valid, "label_close"]
    ).astype("float64")
    merged["next_session_return"] = np.nan
    nonzero = valid & merged["label_close"].ne(0.0)
    merged.loc[nonzero, "next_session_return"] = (
        merged.loc[nonzero, "next_label_close"]
        / merged.loc[nonzero, "label_close"]
        - 1.0
    )

    result = merged.sort_values("_position", kind="stable")[
        [
            "label_close",
            "next_label_close",
            "outcome_date",
            "target",
            "next_session_return",
        ]
    ].reset_index(drop=True)
    result.index = daily.index
    return result

