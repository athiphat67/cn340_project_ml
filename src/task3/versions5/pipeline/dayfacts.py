"""Per symbol-day data-quality facts for the Task 3 v5 DATA READINESS phase.

Every fact is tagged in ``PIT_FACTS`` or ``RETROSPECTIVE_FACTS``.  Only PIT facts
may gate the scoring population: they are computable from information that exists
at the 15:59 cutoff.  Retrospective facts need the official close or the official
daily volume, which arrive after the cutoff, so they are diagnostics only.
"""

from __future__ import annotations

from datetime import time
from typing import Any

import numpy as np
import pandas as pd


# SET continuous-trading bar_end grid (bar_end = trade minute + 1).
MORNING = (time(10, 1), time(12, 30))
AFTERNOON_OPEN = time(14, 31)
SCHEDULED_CLOSE = time(16, 30)

PIT_FACTS = (
    "bars_pre_cutoff",
    "first_bar_end_pre_cutoff",
    "last_bar_end_pre_cutoff",
    "origin_staleness_minutes",
    "first_bar_lateness_minutes",
    "largest_internal_gap_minutes",
    "grid_minutes_present",
    "grid_minutes_expected",
    "minute_fill_ratio",
    "zero_volume_bars_pre_cutoff",
    "cutoff_price",
    "prior_official_closes",
    "pit_class",
)
RETROSPECTIVE_FACTS = (
    "bars_total",
    "last_bar_end",
    "intraday_volume_total",
    "official_volume",
    "volume_reconciliation_ratio",
    "has_atc_bar",
    "atc_close",
    "official_close",
    "atc_equals_official_close",
    "gap_close_minus_cutoff",
    "intraday_tick_volume_total",
    "cutoff_price_inside_daily_range",
    "retrospective_class",
)


def _sec(value: time) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def _segments(cutoff: time) -> list[tuple[int, int]]:
    """Continuous-session bar_end windows that end at or before the cutoff."""
    cut = _sec(cutoff)
    windows = [(_sec(MORNING[0]), _sec(MORNING[1])), (_sec(AFTERNOON_OPEN), _sec(SCHEDULED_CLOSE))]
    return [(lo, min(hi, cut)) for lo, hi in windows if lo <= cut]


def _largest_gap(seconds: np.ndarray, segments: list[tuple[int, int]]) -> int:
    """Longest run of consecutive grid minutes with no bar, counting segment edges."""
    worst = 0
    for lo, hi in segments:
        inside = np.sort(seconds[(seconds >= lo) & (seconds <= hi)])
        edges = np.concatenate([[lo - 60], inside, [hi + 60]])
        worst = max(worst, int(np.diff(edges).max() // 60) - 1)
    return worst


def _classify_pit(row: pd.Series, rules: dict[str, int]) -> str:
    if row["bars_pre_cutoff"] == 0:
        return "NO_ORIGIN"
    reasons = []
    if row["origin_staleness_minutes"] > rules["max_origin_staleness_minutes"]:
        reasons.append("STALE_ORIGIN")
    if row["first_bar_lateness_minutes"] > rules["max_first_bar_lateness_minutes"]:
        reasons.append("LATE_START")
    if row["largest_internal_gap_minutes"] > rules["max_internal_gap_minutes"]:
        reasons.append("INTERNAL_OUTAGE")
    if row["bars_pre_cutoff"] < rules["min_bars_pre_cutoff"]:
        reasons.append("TOO_FEW_BARS")
    return "+".join(reasons) if reasons else "OK"


def _classify_retrospective(row: pd.Series, rules: dict[str, Any]) -> str:
    """Separate a real market halt from a feed outage using volume reconciliation.

    A halted session still delivers essentially all of the day's official volume
    before it stops; a feed outage loses volume that the official tape recorded.
    The MetaTrader real-volume field is itself unreliable on some 2021-2022 days,
    so an implausibly small ratio next to a well-populated minute grid is reported
    as a broken volume field rather than as missing trading activity.
    """
    if row["bars_total"] == 0:
        return "NO_INTRADAY"
    if not np.isfinite(row["official_volume"]) or row["official_volume"] <= 0:
        return "NO_OFFICIAL_VOLUME"
    ratio = row["volume_reconciliation_ratio"]
    if ratio < rules["volume_field_broken_below"] and row["minute_fill_ratio"] >= 0.5:
        return "VOLUME_FIELD_UNRELIABLE"
    if ratio < rules["min_volume_reconciliation_ratio"]:
        return "DATA_FAILURE" if row["pit_class"] != "OK" else "LOW_VOLUME_RECONCILIATION"
    if row["pit_class"] != "OK":
        return "SHORT_SESSION_OR_HALT"
    return "NORMAL"


def build_day_facts(
    intraday: pd.DataFrame,
    daily: pd.DataFrame,
    *,
    symbol: str,
    cutoff: time,
    rules: dict[str, Any],
) -> pd.DataFrame:
    """One row per trade_date present in the official daily calendar for ``symbol``."""
    bars = intraday.loc[intraday["symbol"] == symbol].copy()
    for column in ("open", "high", "low", "close", "volume"):
        bars[column] = bars[column].astype(float)
    bars["sec"] = (
        bars["bar_end"].dt.hour * 3600 + bars["bar_end"].dt.minute * 60 + bars["bar_end"].dt.second
    )
    bars = bars.sort_values(["trade_date", "bar_end"])
    cut = _sec(cutoff)
    segments = _segments(cutoff)
    expected_minutes = sum((hi - lo) // 60 + 1 for lo, hi in segments)
    morning_open_sec = _sec(MORNING[0])

    book = {date: group for date, group in bars.groupby("trade_date", sort=True)}
    day = daily.loc[daily["symbol"] == symbol, ["trade_date", "open", "high", "low", "close", "volume"]]
    day = day.sort_values("trade_date").reset_index(drop=True)
    for column in ("open", "high", "low", "close", "volume"):
        day[column] = day[column].astype(float)

    rows = []
    for position, official in day.iterrows():
        date = official["trade_date"]
        group = book.get(date)
        if group is None:
            group = bars.iloc[0:0]
        pre = group.loc[group["sec"] <= cut]
        grid = pre.loc[
            np.logical_or.reduce([(pre["sec"] >= lo) & (pre["sec"] <= hi) for lo, hi in segments])
        ] if len(pre) else pre
        atc = group.loc[group["session"] == "closing_label"] if "session" in group.columns else group.iloc[0:0]
        intraday_volume = float(group["volume"].sum()) if len(group) else 0.0
        official_volume = float(official["volume"])
        cutoff_price = float(pre["close"].iloc[-1]) if len(pre) else np.nan
        rows.append(
            {
                "symbol": symbol,
                "trade_date": date,
                "bars_total": int(len(group)),
                "bars_pre_cutoff": int(len(pre)),
                "first_bar_end_pre_cutoff": pre["bar_end"].iloc[0].time().isoformat() if len(pre) else None,
                "last_bar_end_pre_cutoff": pre["bar_end"].iloc[-1].time().isoformat() if len(pre) else None,
                "last_bar_end": group["bar_end"].iloc[-1].time().isoformat() if len(group) else None,
                "origin_staleness_minutes": int((cut - pre["sec"].iloc[-1]) // 60) if len(pre) else None,
                "first_bar_lateness_minutes": (
                    int(max(0, (pre["sec"].iloc[0] - morning_open_sec) // 60)) if len(pre) else None
                ),
                "largest_internal_gap_minutes": (
                    _largest_gap(pre["sec"].to_numpy(), segments) if len(pre) else expected_minutes
                ),
                "grid_minutes_present": int(len(grid)),
                "grid_minutes_expected": int(expected_minutes),
                "minute_fill_ratio": float(len(grid)) / expected_minutes,
                "zero_volume_bars_pre_cutoff": int((pre["volume"] == 0).sum()),
                "intraday_tick_volume_total": (
                    float(group["tick_volume"].astype(float).sum()) if len(group) else 0.0
                ),
                "cutoff_price": cutoff_price,
                "prior_official_closes": int(position),
                "intraday_volume_total": intraday_volume,
                "official_volume": official_volume,
                "volume_reconciliation_ratio": (
                    intraday_volume / official_volume if official_volume > 0 else np.nan
                ),
                "has_atc_bar": bool(len(atc)),
                "atc_close": float(atc["close"].iloc[-1]) if len(atc) else np.nan,
                "official_close": float(official["close"]),
                "official_open": float(official["open"]),
                "official_high": float(official["high"]),
                "official_low": float(official["low"]),
            }
        )
    facts = pd.DataFrame(rows)
    facts["atc_equals_official_close"] = np.where(
        facts["has_atc_bar"], np.isclose(facts["atc_close"], facts["official_close"], atol=1e-9), None
    )
    facts["gap_close_minus_cutoff"] = facts["official_close"] - facts["cutoff_price"]
    facts["cutoff_price_inside_daily_range"] = np.where(
        facts["cutoff_price"].notna(),
        facts["cutoff_price"].between(facts["official_low"], facts["official_high"]),
        None,
    )
    facts["pit_class"] = facts.apply(_classify_pit, axis=1, rules=rules)
    facts["retrospective_class"] = facts.apply(_classify_retrospective, axis=1, rules=rules)
    return facts
