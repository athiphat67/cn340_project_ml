"""Next-session open-to-close outcomes and explicitly supported archived variants.

The default helper retains the legacy contract: on trading day ``d``, the following
trading session's final SET close is strictly greater than day ``d``'s final
SET close. Ties are Not Up. Missing current or following closes remain
unlabeled instead of silently becoming Not Up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


NEXT_SESSION_TARGET = "next_session_close_gt_current_session_close"
SAME_DAY_TARGET = "same_session_close_gt_open"
NEXT_SESSION_OPEN_CLOSE_TARGET = "next_session_close_gt_next_session_open"


def configured_target(cfg: dict) -> str:
    """Validate the configured target, preserving legacy callers without a target."""
    name = cfg.get("target", {}).get("name", NEXT_SESSION_TARGET)
    if name not in {NEXT_SESSION_TARGET, SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET}:
        raise ValueError(f"unsupported target {name!r}")
    return name


def target_description(name: str) -> str:
    """Human-readable contract for reports; never infer it from a package name."""
    configured_target({"target": {"name": name}})
    return {
        NEXT_SESSION_TARGET: "Up means close(d+1) > close(d).",
        SAME_DAY_TARGET: "Up means close(d) > open(d).",
        NEXT_SESSION_OPEN_CLOSE_TARGET: "Up means close(d+1) > open(d+1), for the next trading session.",
    }[name]


def build_same_day_outcomes(daily: pd.DataFrame, label: pd.DataFrame) -> pd.DataFrame:
    """Compare the final close with the same session's first canonical-bar open.

    The daily cutoff close is an input, never the final-close label. Missing,
    nonfinite or nonpositive prices remain unlabeled. Preserve caller row order.
    """
    for frame, required in (
        (daily, {"symbol", "trade_date", "open"}),
        (label, {"symbol", "trade_date", "label_close"}),
    ):
        if missing := required - set(frame.columns):
            raise ValueError(f"same-day outcome frame is missing columns {sorted(missing)}")
    merged = daily[["symbol", "trade_date", "open"]].merge(
        label[["symbol", "trade_date", "label_close"]],
        on=["symbol", "trade_date"], how="left", validate="one_to_one", sort=False,
    )
    opening = pd.to_numeric(merged["open"], errors="coerce")
    closing = pd.to_numeric(merged["label_close"], errors="coerce")
    valid = np.isfinite(opening) & np.isfinite(closing) & opening.gt(0) & closing.gt(0)
    result = pd.DataFrame({
        "label_close": closing,
        "outcome_date": merged["trade_date"],
        "target": (closing > opening).astype(float).where(valid),
        "target_return": (closing / opening.where(valid) - 1.0).where(valid),
    })
    result.index = daily.index
    return result


def build_next_open_close_outcomes(daily: pd.DataFrame, label: pd.DataFrame) -> pd.DataFrame:
    """On d predict close(d+1) > open(d+1), per symbol and trading session.

    Shift the session calendar, not just nonmissing labels: an unresolved next
    session must not be replaced by a later outcome. Neither price on d is part
    of the comparison. The final row remains an inference-only row.
    """
    same_day = build_same_day_outcomes(daily, label)
    ordered = daily[["symbol", "trade_date", "open"]].copy()
    ordered["_position"] = np.arange(len(ordered))
    for column in ("label_close", "target", "target_return"):
        ordered[column] = same_day[column].to_numpy()
    ordered = ordered.sort_values(["symbol", "trade_date"], kind="stable")
    grouped = ordered.groupby("symbol", sort=False)
    result = pd.DataFrame({
        "label_close": ordered["label_close"],
        "next_label_close": grouped["label_close"].shift(-1),
        "next_open": grouped["open"].shift(-1),
        "outcome_date": grouped["trade_date"].shift(-1),
        "target": grouped["target"].shift(-1),
        "target_return": grouped["target_return"].shift(-1),
        "_position": ordered["_position"],
    }).sort_values("_position", kind="stable").drop(columns="_position")
    result.index = daily.index
    return result


def build_outcomes(
    daily: pd.DataFrame, label: pd.DataFrame, *, target_name: str = NEXT_SESSION_TARGET,
) -> pd.DataFrame:
    """Align target, return, and realization date to each prediction-day row."""
    configured_target({"target": {"name": target_name}})
    if target_name == SAME_DAY_TARGET:
        return build_same_day_outcomes(daily, label)
    if target_name == NEXT_SESSION_OPEN_CLOSE_TARGET:
        return build_next_open_close_outcomes(daily, label)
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

