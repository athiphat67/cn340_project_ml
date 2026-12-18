"""Task 3 v8 loaders for every raw source (DATA_SPEC S1-S8) with the K07 date guard.

Every loader cuts `trade_date >= blocked_from` (2026-09-05) before values reach the caller, asks for an
`end` only below that date, and records the sha256 of each file it opened plus the window it returned,
so `manifest()` can show what was read (T5, L10, L11). Prices are raw (not dividend-adjusted).
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import yaml

ROOT = Path(__file__).resolve().parents[4]
# M5 points this at configs/m5.yaml (test window unblocked); every other run uses the dev config
CONFIG = ROOT / os.environ.get("TASK3_V8_CONFIG", "src/task3/versions8/configs/m1.yaml")
PRICE_COLS = ["open", "high", "low", "close", "volume"]

# path -> sha256, and source -> window actually returned. Filled as loaders run.
FILES: dict[str, str] = {}
WINDOWS: dict[str, dict] = {}


@lru_cache(maxsize=1)
def cfg() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def blocked_from() -> date:
    return cfg()["blocked_from"]


def path(key: str) -> Path:
    return ROOT / cfg()["sources"][key]


def sha256(p: Path) -> str:
    key = str(p.relative_to(ROOT)) if p.is_absolute() and ROOT in p.parents else str(p)
    if key not in FILES:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 22), b""):
                h.update(chunk)
        FILES[key] = h.hexdigest()
    return FILES[key]


def _upper(end: date | None) -> date:
    """Exclusive upper bound on trade_date. `end` (the last day the caller wants) may never reach the blocked window."""
    if end is not None and end >= blocked_from():
        raise ValueError(f"asked for trade_date {end} but data from {blocked_from()} on is blocked until M5 (K07)")
    return end + timedelta(days=1) if end is not None else blocked_from()


def _record(source: str, files: list[Path], total_rows: int, df: pd.DataFrame) -> None:
    for f in files:
        sha256(f)
    WINDOWS[source] = {"files": [str(f.relative_to(ROOT)) for f in files], "rows": len(df), "rows_cut": total_rows - len(df),
                       "first": str(df["trade_date"].min()), "last": str(df["trade_date"].max())}
    if len(df) and df["trade_date"].max() >= blocked_from():  # cannot happen after the filters; belt and braces
        raise RuntimeError(f"{source}: rows from the blocked window reached the caller")


def _dates(col: pa.ChunkedArray) -> pa.ChunkedArray:
    return col if pa.types.is_date(col.type) else pc.cast(col, pa.date32())


def load_1m(symbol: str, end: date | None = None) -> pd.DataFrame:
    """1m bars of one stock (S1/S7 or S8), float prices, complete bars only, `trade_date` as date."""
    cut = _upper(end)
    hits = [p for key in ("one_min_main", "one_min_peers") for p in path(key).glob(f"{symbol}_1M_*.parquet")]
    if len(hits) != 1:
        raise FileNotFoundError(f"{symbol}: expected one 1m parquet, found {hits}")
    p = hits[0]
    total = pq.ParquetFile(p).metadata.num_rows
    cols = ["timestamp", "trade_date", "is_complete", "session", *PRICE_COLS]
    t = pq.read_table(p, columns=cols, filters=[("trade_date", "<", cut)])
    t = t.set_column(t.schema.get_field_index("trade_date"), "trade_date", _dates(t["trade_date"]))
    for c in PRICE_COLS:
        t = t.set_column(t.schema.get_field_index(c), c, pc.cast(t[c], pa.float64()))
    df = t.to_pandas()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df[df["is_complete"]].drop(columns="is_complete").reset_index(drop=True)
    df.insert(0, "symbol", symbol)
    if not df["timestamp"].is_monotonic_increasing:
        raise ValueError(f"{symbol}: 1m bars not sorted by time")
    _record(f"1m:{symbol}", [p], total, df)
    return df


def load_official(symbol: str, end: date | None = None) -> pd.DataFrame:
    """Official daily bar (S2): development + sealed snapshots, `close` is the official close C_t."""
    cut = _upper(end)
    parts, total, files = [], 0, []
    for part in ("development", "sealed"):
        p = path("official_daily") / part / "official_daily.parquet"
        d = pd.read_parquet(p, columns=["trade_date", "symbol", "source", *PRICE_COLS])
        files.append(p)
        total += len(d)
        parts.append(d[d["symbol"] == symbol])
    df = pd.concat(parts, ignore_index=True)
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    for c in PRICE_COLS:
        df[c] = df[c].astype(float)
    df = df[df["trade_date"] < cut].sort_values("trade_date").reset_index(drop=True)
    if df["trade_date"].duplicated().any():
        raise ValueError(f"{symbol}: duplicate official_daily dates")
    _record(f"official:{symbol}", files, total, df)
    return df.drop(columns="symbol")


def load_ledger(symbol: str) -> pd.DataFrame:
    """Dividend ledger (S4) for one stock; XD dates in the blocked window are dropped."""
    p = path("ledger")
    df = pd.read_csv(p)
    sha256(p)
    df = df[df["symbol"] == symbol].copy()
    for c in ("xd_date", "record_date", "payment_date"):
        df[c] = pd.to_datetime(df[c]).dt.date
    df["announce_date"] = pd.to_datetime(df["announce_datetime"]).dt.date
    kept = df[df["xd_date"] < blocked_from()].sort_values("xd_date").reset_index(drop=True)
    WINDOWS[f"ledger:{symbol}"] = {"files": [str(p.relative_to(ROOT))], "rows": len(kept), "rows_cut": len(df) - len(kept),
                                   "first": str(kept["xd_date"].min()), "last": str(kept["xd_date"].max())}
    return kept[["xd_date", "dividend_thb", "announce_date", "announce_days_before_xd", "offset_usable", "amount_source"]]


def load_calendar_2021() -> list[date]:
    """Trading days 2021-01-04 on (S3). Earlier days come from the data, see labels.trading_days."""
    p = path("calendar")
    days = [d.date() for d in pd.to_datetime(json.loads(p.read_text())["dates"])]
    sha256(p)
    days = [d for d in days if d < blocked_from()]
    WINDOWS["calendar"] = {"files": [str(p.relative_to(ROOT))], "rows": len(days), "rows_cut": 0,
                           "first": str(min(days)), "last": str(max(days))}
    return days


def load_setsmart(symbol: str, end: date | None = None) -> pd.DataFrame:
    """SETSMART daily (S5): `bid`/`offer` are the book left after the closing auction (EXPERIMENT_LOG 2026-10-20)."""
    cut = _upper(end)
    p = path("setsmart") / f"{symbol}_Y.parquet"
    df = pd.read_parquet(p, columns=["trade_date", "prior", "close", "average", "bid", "offer", "total_volume", "benefit_sign"])
    total = len(df)
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df[df["trade_date"] < cut].reset_index(drop=True)
    for c in ("prior", "close", "average", "bid", "offer", "total_volume"):
        df[c] = df[c].astype(float)
    _record(f"setsmart:{symbol}", [p], total, df)
    return df


def load_futures_daily(minutes: int = 30) -> pd.DataFrame:
    """S501! post-close summary (S6), one row per day: fut_1645, fut_1655, post_close_logret, basis, expiry flags."""
    p = path("futures") / "futures_post_close.parquet"
    df = pd.read_parquet(p)
    total = len(df)
    df = df[df["tf_minutes"] == minutes].copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df[df["trade_date"] < blocked_from()].sort_values("trade_date").reset_index(drop=True)
    _record(f"futures_daily:{minutes}m", [p], total, df)
    return df


def load_futures_bars(minutes: int = 30) -> pd.DataFrame:
    """S501! bars with start time (S6, bar label = start). Used by T6 and by `fut_post` provenance checks."""
    p = path("futures") / "tfex" / f"S501_{minutes}m.parquet"
    df = pd.read_parquet(p)
    total = len(df)
    df = df[df["trade_date"] < blocked_from()].reset_index(drop=True)
    _record(f"futures_bars:{minutes}m", [p], total, df)
    return df


def manifest() -> dict:
    return {"blocked_from": str(blocked_from()), "files": dict(sorted(FILES.items())),
            "windows": dict(sorted(WINDOWS.items()))}
