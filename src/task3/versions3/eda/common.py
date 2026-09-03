"""Shared helpers for Task 3 v3 EDA (docs/04_eda_audit_plan_task3_v3.md).

Hard seal rule (docs/04 section 1.1 item 2): no script may read a row-level
value (bar_end, session, OHLC, dividend amount, ...) for trade_date >= S2_SEALED
start (2025-08-26). SEAL_BOUNDARY below is the last allowed date.

Three things enforce it here, rather than leaving it to each caller:

* the loaders take **no ``seal`` argument**. There is no way to spell "give me
  the sealed rows too", so no reviewer has to check whether a call site passed
  the flag;
* the bound is pushed into the Parquet scan and the snapshot puts no row group
  across the boundary, so sealed values are never decoded (protocol 3.9);
* `load_ca_ledger` drops corporate-action events dated after the boundary and
  the ledger summary blocks computed over them. An XD date, its amount and even
  its existence are facts about the sealed window.

The only exception is pure trade_date counting (see `raw_trading_day_count`),
which the plan explicitly allows past the boundary.

`cutoff_for` mirrors `pipeline/io/calendar.py`: the cutoff is a function of the
trade_date and of the published session schedule, never of the day's bars.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[4]
EDA_DIR = Path(__file__).resolve().parent
FIG_DIR = EDA_DIR / "figures"
OUT_DIR = EDA_DIR / "output"
FIG_DIR.mkdir(exist_ok=True)
OUT_DIR.mkdir(exist_ok=True)

SEAL_BOUNDARY = date(2025, 8, 25)  # last date in S1_GOLD_DEV; S2_SEALED starts 2025-08-26

# I1-I3 are the point-in-time snapshot pinned by configs/frozen_task3_v3.yaml:
# same rows, same schema, rewritten so that no Parquet row group crosses the seal
# boundary. The `filters=` bound below therefore prunes the sealed row groups
# instead of decoding and discarding them.
INPUTS = {
    "I1_ADVANC_10M": REPO_ROOT / "data/final_data/task3-v3-pit-snapshot/ADVANC_10M_20170412_20260828.parquet",
    "I2_KBANK_10M": REPO_ROOT / "data/final_data/task3-v3-pit-snapshot/KBANK_10M_20170407_20260828.parquet",
    "I3_LABELS": REPO_ROOT / "data/final_data/task3-v3-pit-snapshot/master_prices_v1_1.parquet",
    "I4_CA_LEDGER": REPO_ROOT / "data/processed/reconciliation/20260829T164000000000Z/corporate_action_ledger.json",
    "I5_HOLIDAYS": REPO_ROOT / "data/final_data/master-data-10m-v3/official_calendar/set_holidays_2022_2026.csv",
}

BARS_10M = {"ADVANC": INPUTS["I1_ADVANC_10M"], "KBANK": INPUTS["I2_KBANK_10M"]}

SYMBOLS = ["ADVANC", "KBANK"]

UNIVERSE_START = {"ADVANC": date(2017, 4, 12), "KBANK": date(2017, 4, 7)}
S0_END = date(2020, 12, 30)
S1_START = date(2021, 1, 4)
S1_END = SEAL_BOUNDARY  # 2025-08-25
S2_START = date(2025, 8, 26)

ZONE_A_END = date(2023, 7, 13)  # S0 + S1 training-only prefix, per plan section 1

TZ = "Asia/Bangkok"
# Point-in-time session schedule — mirrors
# src/task3/versions3/registries/session_schedule_registry.json. Regimes A and B
# both close 16:30, so c_t is 15:59 on every scheduled day.
SCHEDULED_CLOSE = time(16, 30)
WALL_CUTOFF = time(15, 59)
CUTOFF_LEAD_MINUTES = 10
SPECIAL_SESSIONS: dict[date, time] = {}  # NO_POINT_IN_TIME_SOURCE

# Ledger blocks computed over the whole window, S2 included (see load_ca_ledger).
CA_SEALED_SUMMARY_KEYS = ("adjusted_price_parity",)
WITHHELD = "WITHHELD_UNTIL_SEAL_OPENS"

TICK_TABLE = [
    (2.0, 0.01),
    (5.0, 0.02),
    (10.0, 0.05),
    (25.0, 0.10),
    (100.0, 0.25),
    (200.0, 0.50),
    (400.0, 1.00),
]


def tick_size(price: float) -> float:
    for upper, tick in TICK_TABLE:
        if price < upper:
            return tick
    return 2.00


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def raw_trading_day_count(symbol: str, start: date | None = None, end: date | None = None) -> int:
    """Count-only access: reads ONLY the trade_date column, never OHLC/session,
    so it is permitted past SEAL_BOUNDARY per docs/04 section 1.1 item 2."""
    tbl = pq.read_table(BARS_10M[symbol], columns=["trade_date"])
    dates = pd.Series(tbl.column("trade_date").to_pandas())
    if start is not None:
        dates = dates[dates >= start]
    if end is not None:
        dates = dates[dates <= end]
    return int(dates.nunique())


def load_10m(symbol: str) -> pd.DataFrame:
    """10m bars up to SEAL_BOUNDARY. There is no argument that lifts the bound."""
    df = pd.read_parquet(
        BARS_10M[symbol], filters=[("trade_date", "<=", SEAL_BOUNDARY)]
    )
    for col in ["open", "high", "low", "close", "volume", "tick_volume", "spread"]:
        if col in df.columns:
            df[col] = df[col].astype("float64")
    return df.reset_index(drop=True)


def load_labels() -> pd.DataFrame:
    """Official daily closes up to SEAL_BOUNDARY. The label is the answer."""
    df = pd.read_parquet(
        INPUTS["I3_LABELS"], filters=[("trade_date", "<=", SEAL_BOUNDARY)]
    )
    for col in ["open", "high", "low", "close", "volume"]:
        if col in df.columns:
            df[col] = df[col].astype("float64")
    return df.reset_index(drop=True)


def load_holidays() -> pd.DataFrame:
    """The published holiday calendar carries no row value of a trading day."""
    return pd.read_csv(INPUTS["I5_HOLIDAYS"], parse_dates=["date"])


def load_ca_ledger() -> dict:
    """Corporate-action ledger with everything about the sealed window removed.

    Events dated after SEAL_BOUNDARY are dropped, and so are the summary blocks
    the ledger computed over the whole window: `adjusted_price_parity` compares
    1,369 daily rows per symbol — S1 plus the sealed year — so its verdict is a
    statement about sealed rows.
    """
    with open(INPUTS["I4_CA_LEDGER"]) as f:
        ledger = json.load(f)
    events = ledger.get("events", [])
    visible = [
        e for e in events if date.fromisoformat(e["event_date"]) <= SEAL_BOUNDARY
    ]
    ledger = dict(ledger)
    ledger["events"] = visible
    withheld = []
    for key in CA_SEALED_SUMMARY_KEYS:
        if key in ledger:
            ledger[key] = WITHHELD
            withheld.append(key)
    ledger["event_visibility"] = {
        "max_event_date": SEAL_BOUNDARY.isoformat(),
        "n_events_visible": len(visible),
        "n_events_withheld": len(events) - len(visible),
        "withheld_blocks": withheld,
    }
    return ledger


def cutoff_for(trade_date: date | pd.Timestamp) -> pd.Timestamp:
    """c_t = min(15:59:00, scheduled_close(t) - 10m), from the schedule alone.

    Mirrors `pipeline/io/calendar.cutoff_for`. The previous helper returned
    `(session_close, c_t)` with `session_close = max(bar_end)` over the day, so
    the cutoff of a day depended on bars ending after it; that is the leak this
    replaces. The observed close is still available as
    `observed_session_close`, and may only be used to drop a day.
    """
    day = pd.Timestamp(trade_date)
    close = pd.Timestamp(
        year=day.year, month=day.month, day=day.day,
        hour=SCHEDULED_CLOSE.hour, minute=SCHEDULED_CLOSE.minute, second=0,
        tz=TZ,
    )
    wall = pd.Timestamp(
        year=day.year, month=day.month, day=day.day,
        hour=WALL_CUTOFF.hour, minute=WALL_CUTOFF.minute, second=0, tz=TZ,
    )
    return min(wall, close - pd.Timedelta(minutes=CUTOFF_LEAD_MINUTES))


def observed_session_close(day_bars: pd.DataFrame) -> pd.Timestamp:
    """max(bar_end) over morning/afternoon bars — post-cutoff information.

    Permitted use: reporting, and dropping a whole day. Never `c_t`.
    """
    core = day_bars[day_bars["session"].isin(["morning", "afternoon"])]
    if core.empty:
        return pd.NaT
    return core["bar_end"].max()


def unscheduled_early_close(day_bars: pd.DataFrame) -> bool:
    """Whether the day ended before its published close (E4, protocol 3.6).

    SPECIAL_SESSIONS is empty because the project has no advance-published
    half-day calendar, so every observed early close lands here.
    """
    observed = observed_session_close(day_bars)
    if pd.isna(observed):
        return False
    day = pd.Timestamp(observed)
    if day.date() in SPECIAL_SESSIONS:
        return False
    scheduled = pd.Timestamp(
        year=day.year, month=day.month, day=day.day,
        hour=SCHEDULED_CLOSE.hour, minute=SCHEDULED_CLOSE.minute, second=0, tz=day.tz,
    )
    return day < scheduled


def forecast_origin(day_bars: pd.DataFrame, c_t: pd.Timestamp) -> dict:
    """Apply availability gate A1-A4 (protocol sec 4.3) and pick forecast origin
    tau* = latest bar_end <= c_t (protocol sec 4.4). Returns dict with L_close,
    L_bar_end, L_lag_bars, n_bars_before_cutoff.
    """
    a1 = day_bars["bar_end"] <= c_t
    a4 = day_bars["session"] != "closing_label"
    a3 = (day_bars["low"] <= day_bars[["open", "close"]].min(axis=1)) & (
        day_bars[["open", "close"]].max(axis=1) <= day_bars["high"]
    )
    valid = day_bars[a1 & a4 & a3].sort_values("bar_end")
    n_before_cutoff = int(valid.shape[0])
    if valid.empty:
        return {"L_close": np.nan, "L_bar_end": pd.NaT, "L_lag_bars": np.nan, "n_bars_before_cutoff": 0}
    last_row = valid.iloc[-1]
    L_bar_end = last_row["bar_end"]
    L_close = float(last_row["close"])

    # ideal last grid bar_end <= c_t, aligned to the 10-minute grid
    ideal_end = c_t.floor("10min")
    if ideal_end > c_t:
        ideal_end -= pd.Timedelta(minutes=10)
    lag_bars = int(round((ideal_end - L_bar_end).total_seconds() / 600))
    lag_bars = max(lag_bars, 0)

    return {
        "L_close": L_close,
        "L_bar_end": L_bar_end,
        "L_lag_bars": lag_bars,
        "n_bars_before_cutoff": n_before_cutoff,
    }


def save_json(obj, name: str) -> Path:
    path = OUT_DIR / name
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, default=str, ensure_ascii=False)
    return path
