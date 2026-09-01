"""Shared helpers for Task 3 v3 EDA (docs/04_eda_audit_plan_task3_v3.md).

Hard seal rule (docs/04 section 1.1 item 2): every script must not read any
row-level value (bar_end, session, OHLC, ...) for trade_date >= S2_SEALED
start (2025-08-26). SEAL_BOUNDARY below is the last allowed date and every
loader truncates to it before returning. The only exception is pure
trade_date counting (see `raw_trading_day_count`), which the plan explicitly
allows past the boundary.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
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

INPUTS = {
    "I1_ADVANC_10M": REPO_ROOT / "data/final_data/master-data-10m-v3/ADVANC_10M_20170412_20260828.parquet",
    "I2_KBANK_10M": REPO_ROOT / "data/final_data/master-data-10m-v3/KBANK_10M_20170407_20260828.parquet",
    "I3_LABELS": REPO_ROOT / "data/final_data/master-prices-v1-1/master_prices_v1_1.parquet",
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


def load_10m(symbol: str, seal: bool = True) -> pd.DataFrame:
    df = pd.read_parquet(BARS_10M[symbol])
    if seal:
        df = df[df["trade_date"] <= SEAL_BOUNDARY].copy()
    for col in ["open", "high", "low", "close", "volume", "tick_volume", "spread"]:
        if col in df.columns:
            df[col] = df[col].astype("float64")
    return df.reset_index(drop=True)


def load_labels(seal: bool = True) -> pd.DataFrame:
    df = pd.read_parquet(INPUTS["I3_LABELS"])
    if seal:
        df = df[df["trade_date"] <= SEAL_BOUNDARY].copy()
    for col in ["open", "high", "low", "close", "volume"]:
        if col in df.columns:
            df[col] = df[col].astype("float64")
    return df.reset_index(drop=True)


def load_holidays() -> pd.DataFrame:
    return pd.read_csv(INPUTS["I5_HOLIDAYS"], parse_dates=["date"])


def load_ca_ledger() -> dict:
    with open(INPUTS["I4_CA_LEDGER"]) as f:
        return json.load(f)


def session_close_and_cutoff(day_bars: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    """day_bars: rows of ONE trade_date for one symbol.
    Returns (session_close, c_t) per protocol sec 4.2 step 2-3.
    session_close = max bar_end among session in {morning, afternoon} (intermission excluded, sec 4.11).
    """
    core = day_bars[day_bars["session"].isin(["morning", "afternoon"])]
    if core.empty:
        return pd.NaT, pd.NaT
    session_close = core["bar_end"].max()
    fifteen59 = pd.Timestamp(
        year=session_close.year, month=session_close.month, day=session_close.day,
        hour=15, minute=59, second=0, tz=session_close.tz,
    )
    c_t = min(fifteen59, session_close - pd.Timedelta(minutes=10))
    return session_close, c_t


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
