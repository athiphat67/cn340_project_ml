"""Task 3 v8 bars and per-day price facts from 1m data (DATA_SPEC §3).

Sessions in the MT5 1m files. The session opens at a random second in the last 5 minutes of its pre-open, so
bars at 09:55-09:59 (morning), 14:25-14:29 (afternoon before 2024-03-25) and 13:55-13:59 (`intermission`,
from 2024-03-25) are already continuous trading and carry the opening auction. `closing_label` is the closing
auction (ATC). Everything that is not `closing_label` is continuous trading.

A bucket of Δ minutes counts from the nominal open of its half-day (10:00; 14:30 before 2024-03-25, 14:00
after); bars before the nominal open join the first bucket. Buckets never cross lunch or midnight. 150 and
120 minutes divide by every Δ in {1, 5, 10, 15, 30}. Buckets with no 1m bar are absent, never filled.

Bar returns: the first bar of a half-day returns open→close (its open is the opening auction price), every later bar
returns close→close from the previous bar of the same half-day. So RV covers the whole of each half-day at every Δ;
only the lunch gap (`r_lunch`) and the ATC jump stay out (DECISIONS open question 7, settled 2026-10-20).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline.load import cfg

MORNING_OPEN = 10 * 60


def pm_open(trade_date: pd.Series) -> pd.Series:
    """Nominal afternoon open in minutes after midnight for each date."""
    new = trade_date >= cfg()["afternoon_open_change"]
    return pd.Series(np.where(new, 14 * 60, 14 * 60 + 30), index=trade_date.index)


def continuous(m1: pd.DataFrame) -> pd.DataFrame:
    """Continuous-trading bars with `half` ('am'/'pm') and `minute` (minute of day of the bar start)."""
    c = m1[m1["session"] != "closing_label"].copy()
    c["half"] = np.where(c["session"] == "morning", "am", "pm")
    c["minute"] = c["timestamp"].dt.hour * 60 + c["timestamp"].dt.minute
    return c


def build_bars(m1: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Δ-minute bars: trade_date, half, bucket (minute of day of the bucket start), OHLCV, n_1m, ret (log close-to-close
    to the previous bar of the same half-day; open-to-close for the first bar of a half-day)."""
    c = continuous(m1)
    opens = np.where(c["half"] == "am", MORNING_OPEN, pm_open(c["trade_date"]))
    c["bucket"] = opens + np.maximum(0, (c["minute"].to_numpy() - opens) // minutes) * minutes
    g = c.groupby(["trade_date", "half", "bucket"], sort=True)
    bars = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
                 volume=("volume", "sum"), n_1m=("close", "size")).reset_index()
    prev = bars.groupby(["trade_date", "half"])["close"].shift()
    bars["ret"] = np.log(bars["close"] / prev.fillna(bars["open"]))
    return bars


def day_facts(m1: pd.DataFrame, deltas: list[int]) -> pd.DataFrame:
    """One row per trade_date that has any 1m bar: O, P_last, H, L, total volume, ATC close, r_lunch, and per Δ the
    realized variance `rv_{Δ}` (sum of squared bar returns inside a half-day) with its return count `nret_{Δ}`."""
    c = continuous(m1)
    day = c.groupby("trade_date")
    facts = pd.DataFrame({"O": day["open"].first(), "P_last": day["close"].last(), "H": day["high"].max(),
                          "L": day["low"].min(), "n_cont": day.size()})
    facts["has_am"] = c[c["half"] == "am"].groupby("trade_date").size().reindex(facts.index).fillna(0) > 0
    facts["has_pm"] = c[c["half"] == "pm"].groupby("trade_date").size().reindex(facts.index).fillna(0) > 0
    am_last = c[c["half"] == "am"].groupby("trade_date")["close"].last()
    pm_first = c[c["half"] == "pm"].groupby("trade_date")["open"].first()
    facts["r_lunch"] = np.log(pm_first / am_last).reindex(facts.index)
    atc = m1[m1["session"] == "closing_label"].groupby("trade_date")["close"].last()
    facts["atc_close"] = atc.reindex(facts.index)
    facts["volume"] = m1.groupby("trade_date")["volume"].sum().reindex(facts.index)   # all sessions, incl. the ATC bar
    facts["volume_cont"] = day["volume"].sum()                                          # continuous trading only
    for d in deltas:
        b = build_bars(m1, d)
        sq = (b["ret"] ** 2).groupby(b["trade_date"])
        facts[f"rv_{d}"] = sq.sum(min_count=1).reindex(facts.index)
        facts[f"nret_{d}"] = b["ret"].notna().groupby(b["trade_date"]).sum().reindex(facts.index)
    facts.index.name = "trade_date"
    return facts
