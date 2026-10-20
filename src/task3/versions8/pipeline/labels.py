"""Task 3 v8 calendar, origins, labels `y` and `v`, and the dividend ledger checks (PROTOCOL §1-2, K03, K04, L07).

`base_daily` joins everything known on day t (1m facts, official close, dividend paid out on t). `add_labels` is
the only place that reads t+1. Features (features.py) never touch the columns it adds.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import bars, load

TWENTY_ONE = date(2021, 1, 4)   # first day of the S3 calendar


def trading_days(calendar_2021: list[date], official: dict[str, pd.DataFrame], m1_days: dict[str, set]) -> list[date]:
    """S3 from 2021-01-04; before that every day any source shows as traded (official daily or 1m of any stock).
    A day missing from every source would make a label span two sessions: `gaps_in_calendar` reports suspects."""
    seen = set(calendar_2021)
    for df in official.values():
        seen |= {d for d in df["trade_date"] if d < TWENTY_ONE}
    for days in m1_days.values():
        seen |= {d for d in days if d < TWENTY_ONE}
    return sorted(seen)


def base_daily(raw: dict, deltas: list[int]) -> pd.DataFrame:
    """One row per trading day from the stock's first 1m day: price facts, official close `C`, dividend `D` paid
    out on that day, and the quality flags that decide whether a day may be an origin.

    raw: symbol, m1, official, ledger, calendar (sorted list of dates)."""
    facts = bars.day_facts(raw["m1"], deltas)
    days = [d for d in raw["calendar"] if d >= facts.index.min()]
    df = facts.reindex(days)
    off = raw["official"].set_index("trade_date")
    df["C"] = off["close"].reindex(days)
    df["official_source"] = off["source"].reindex(days)
    ledger = raw["ledger"]
    df["D"] = ledger.groupby("xd_date")["dividend_thb"].sum().reindex(days).fillna(0.0)
    df["has_1m"] = df["n_cont"].notna()
    df["n_cont"] = df["n_cont"].fillna(0).astype(int)
    df["short_day"] = df["n_cont"] < 0.8 * df.loc[df["has_1m"], "n_cont"].median()
    df["day_complete"] = df["has_1m"] & df["has_am"].fillna(False) & df["has_pm"].fillna(False) & df["atc_close"].notna() & df["C"].notna()
    df["cont_ok"] = df["has_1m"] & df["has_am"].fillna(False) & df["has_pm"].fillna(False)   # continuous trading present in both halves
    df["atc_match"] = np.isclose(df["C"], df["atc_close"])
    df["day_ok"] = df["day_complete"] & df["atc_match"]
    df.index.name = "trade_date"
    return df


def add_labels(df: pd.DataFrame, deltas: list[int]) -> pd.DataFrame:
    """Add t+1 columns and labels. y = log((C_{t+1}+D_{t+1})/C_t); v_Δ = r_on,t+1² + RV_{t+1}(Δ)."""
    out = df.copy()
    nxt = df.shift(-1)
    out["next_date"] = pd.Series(df.index, index=df.index).shift(-1)
    out["C_next"], out["D_next"] = nxt["C"], nxt["D"]
    out["y"] = np.log((nxt["C"] + nxt["D"]) / df["C"])
    r_on_next = np.log((nxt["O"] + nxt["D"]) / df["C"])
    out["r_on_next"] = r_on_next
    for d in deltas:
        out[f"v_{d}"] = r_on_next ** 2 + nxt[f"rv_{d}"]
    out["y_ok"] = df["day_ok"] & out["y"].notna()
    out["v_ok"] = out["y_ok"] & nxt["cont_ok"].fillna(False).astype(bool) & out["r_on_next"].notna()   # v needs t+1 continuous trading, not its ATC bar
    return out


def ledger_table(df: pd.DataFrame, ledger: pd.DataFrame) -> pd.DataFrame:
    """L07: one row per ledger event: is XD a trading day, who announced when, and how the price moved around it
    in units of D ((open_t - C_{t-1})/D). A cash dividend should open near -1 on the XD day and near 0 either side."""
    rows = []
    idx = list(df.index)
    for _, e in ledger.iterrows():
        row = {"xd_date": e["xd_date"], "dividend_thb": e["dividend_thb"], "announce_date": e["announce_date"],
               "lead_calendar_days": e["announce_days_before_xd"], "in_calendar": e["xd_date"] in df.index}
        if row["in_calendar"] and idx.index(e["xd_date"]) >= 1:
            i = idx.index(e["xd_date"])
            gap = lambda k: (df["O"].iloc[k] - df["C"].iloc[k - 1]) / e["dividend_thb"] if 1 <= k < len(df) else np.nan
            row |= {"origin_date": idx[i - 1], "gap_day_before": gap(i - 1), "gap_xd_day": gap(i), "gap_day_after": gap(i + 1),
                    "announced_before_origin": bool(pd.notna(e["announce_date"]) and e["announce_date"] <= idx[i - 1])}
        rows.append(row)
    return pd.DataFrame(rows)
