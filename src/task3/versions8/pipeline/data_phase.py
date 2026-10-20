"""Task 3 v8 data phase: the SET/TFEX TradingView export (Jump, 2026-08-31) into checked parquet.

Reads the zip as delivered (nothing is extracted or executed), keeps complete days up to the v8
cutoff, writes one parquet per instrument and timeframe plus `futures_post_close.parquet`, and
reports quality, bar-label and cross-source checks. No label, target or model is touched.

    .venv/bin/python -m src.task3.versions8.pipeline.data_phase --source ~/Downloads/SET_DATA_EXPORT.zip

TradingView labels a bar by its start: the first TFEX 30m bar is 09:45 (TFEX opens 09:45), the
first stock 10m bar is 09:50 (the opening auction). `check_labels` confirms it against our 1m bars.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

CUTOFF = date(2026, 9, 3)        # v8 rule 1: nothing after this date
EXPORT_DAY = date(2026, 8, 31)   # files were written 14:01-14:24 that day, so its bars are partial
OUT = Path("data/final_data/task3-v8-set-export")
ONE_MIN = Path("data/final_data/master_dataset_1min_&_5min/1m")
NAME = re.compile(r"^(?P<exchange>SET_DLY|TFEX)_(?P<symbol>[A-Z0-9]+!?), (?P<tf>\d+)_[0-9a-f]+\.csv$")
FUTURES = "S501!"


def parse_name(member: str) -> dict:
    """`SET_DATA_EXPORT/STOCK/BANK/SET_DLY_KBANK, 10_f4b36.csv` -> group, sector, symbol, minutes."""
    parts = member.split("/")
    match = NAME.match(parts[-1])
    if match is None:
        raise ValueError(f"unexpected file name: {member}")
    folders = parts[1:-1]
    return {"group": folders[0].lower(), "sector": folders[1] if len(folders) > 1 else None,
            "exchange": match["exchange"], "symbol": match["symbol"], "minutes": int(match["tf"])}


def read_bars(raw: bytes, minutes: int) -> pd.DataFrame:
    """Bars with a Bangkok bar start, complete days only (the export day is dropped), never past the cutoff."""
    df = pd.read_csv(io.BytesIO(raw))
    if list(df.columns)[:5] != ["time", "open", "high", "low", "close"] or len(df.columns) > 6:
        raise ValueError(f"unexpected columns: {list(df.columns)}")
    start = pd.to_datetime(df.pop("time"), format="ISO8601").dt.tz_convert("Asia/Bangkok")
    df = df.rename(columns={"Volume": "volume"}).reindex(columns=["open", "high", "low", "close", "volume"]).astype(float)
    df.insert(0, "bar_start", start)
    df.insert(1, "bar_end", start + pd.Timedelta(minutes=minutes))
    df.insert(2, "trade_date", start.dt.date)
    if (df["trade_date"] > CUTOFF).any():
        raise ValueError("bars after the v8 cutoff: wrong file, do not use")
    return df[df["trade_date"] < EXPORT_DAY].reset_index(drop=True)


def quality(df: pd.DataFrame) -> dict:
    per_day = df.groupby("trade_date").size()
    slots = df["bar_start"].dt.strftime("%H:%M")
    lo, hi = df[["open", "close"]].min(axis=1), df[["open", "close"]].max(axis=1)
    return {"rows": len(df), "days": int(per_day.size), "first": str(df["trade_date"].min()),
            "last": str(df["trade_date"].max()), "duplicate_starts": int(df["bar_start"].duplicated().sum()),
            "not_increasing": int((df["bar_start"].diff().dt.total_seconds() <= 0).sum()),
            "missing_prices": int(df[["open", "high", "low", "close"]].isna().sum().sum()),
            "has_volume": bool(df["volume"].notna().any()),
            "ohlc_inconsistent": int(((df["low"] > lo) | (df["high"] < hi)).sum()),
            "non_positive_price": int((df[["open", "high", "low", "close"]] <= 0).any(axis=1).sum()),
            "zero_volume_share": round(float((df["volume"] == 0).mean()), 4),
            "bars_per_day_median": float(per_day.median()), "bars_per_day_min": int(per_day.min()),
            "short_days": int((per_day < per_day.median() * 0.8).sum()),
            "slots": f"{slots.min()}-{slots.max()} ({slots.nunique()})"}


def one_minute(symbol: str) -> pd.DataFrame:
    path = next(ONE_MIN.glob(f"{symbol}_1M_*.parquet"))
    df = pd.read_parquet(path, columns=["timestamp", "trade_date", "close", "session"])
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    return df[df["trade_date"] < EXPORT_DAY].assign(close=lambda d: d["close"].astype(float))


def check_labels(bars: pd.DataFrame, minutes: int, ref: pd.DataFrame) -> dict:
    """Share of export closes equal to our last 1m close inside [start, start+tf) versus [start-tf, start)."""
    ref = ref[ref["trade_date"] >= bars["trade_date"].min()]
    out = {}
    for name, shift in (("bar_start", 0), ("bar_end", -minutes)):
        key = (ref["timestamp"] - pd.Timedelta(minutes=shift)).dt.floor(f"{minutes}min")
        last = ref.assign(key=key).groupby("key")["close"].last()
        joined = bars.set_index("bar_start")["close"].to_frame("export").join(last.rename("one_min"), how="inner")
        out[name] = {"bars": len(joined), "equal_share": round(float(np.isclose(joined["export"], joined["one_min"]).mean()), 4)}
    atc = ref[ref["session"] == "closing_label"].groupby("trade_date")["close"].last()
    last_bar = bars.groupby("trade_date")["close"].last()
    both = pd.concat([last_bar.rename("export"), atc.rename("atc")], axis=1, join="inner")
    out["last_bar_close_equals_atc"] = {"days": len(both), "share": round(float(np.isclose(both["export"], both["atc"]).mean()), 4)}
    return out


def stock_close_times(ref: pd.DataFrame) -> dict:
    """When the official close (ATC bar) prints in our 1m data, 2019 onward."""
    t = ref.loc[(ref["session"] == "closing_label") & (ref["trade_date"] >= date(2019, 1, 1)), "timestamp"]
    return {"days": len(t), "earliest": t.dt.strftime("%H:%M").min(), "latest": t.dt.strftime("%H:%M").max()}


def post_close(fut: pd.DataFrame, minutes: int, index: pd.DataFrame) -> pd.DataFrame:
    """One row per day: futures price at 16:45 (after every stock close, latest 16:40) and at 16:55
    (TFEX close), the move between them, and the daily basis to SET50 for spotting contract rolls."""
    at = lambda hm: fut[fut["bar_start"].dt.strftime("%H:%M") == hm].set_index("trade_date")
    before = at("16:15" if minutes == 30 else "16:35")   # bar ending 16:45
    after = at("16:45")                                  # bar 16:45-16:55
    day = pd.DataFrame({"fut_1645": before["close"], "fut_1655": after["close"],
                        "volume_post": after["volume"]}).dropna()
    day["post_close_logret"] = np.log(day["fut_1655"] / day["fut_1645"])
    index_close = index.groupby("trade_date")["close"].last()
    day["basis"] = np.log(day["fut_1645"] / index_close.reindex(day.index))
    d = pd.Series(pd.to_datetime(day.index), index=day.index)
    day["days_to_month_end"] = d.groupby(d.dt.to_period("M")).rank(ascending=False).astype(int) - 1
    day["near_quarter_expiry"] = d.dt.month.isin([3, 6, 9, 12]) & (day["days_to_month_end"] <= 2)
    day.index.name = "trade_date"
    return day.reset_index().assign(tf_minutes=minutes)


def roll_profile(post: pd.DataFrame) -> dict:
    """Mean |daily change in basis| and sd of the post-close move, by trading days to a quarter-month end.
    A roll of the continuous contract shows as a basis step; the post-close move is within one day."""
    p = post.assign(d_basis=post["basis"].diff().abs(), quarter=pd.to_datetime(post["trade_date"]).dt.month.isin([3, 6, 9, 12]))
    key = np.where(p["quarter"] & (p["days_to_month_end"] <= 4), p["days_to_month_end"].astype(str), "other")
    g = p.groupby(key)
    return {"mean_abs_d_basis_bp": (g["d_basis"].mean() * 1e4).round(1).to_dict(),
            "sd_post_close_bp": (g["post_close_logret"].std() * 1e4).round(1).to_dict(), "days": g.size().to_dict()}


def run(source: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    zip_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    frames, manifest = {}, {"source": source.name, "source_sha256": zip_sha, "cutoff": str(CUTOFF),
                            "dropped_partial_day": str(EXPORT_DAY), "bar_label": "bar_start", "files": []}
    with zipfile.ZipFile(source) as z:
        for member in sorted(n for n in z.namelist() if n.endswith(".csv")):
            meta, raw = parse_name(member), z.read(member)
            df = read_bars(raw, meta["minutes"])
            name = f"{meta['symbol'].rstrip('!')}_{meta['minutes']}m.parquet"
            path = out / meta["group"] / name
            path.parent.mkdir(exist_ok=True)
            df.to_parquet(path, index=False)
            frames[(meta["symbol"], meta["minutes"])] = df
            manifest["files"].append({**meta, "member": member, "member_sha256": hashlib.sha256(raw).hexdigest(),
                                      "output": str(path.relative_to(out)), "quality": quality(df)})
    checks = {}
    for symbol in ("KBANK", "ADVANC"):
        ref = one_minute(symbol)
        checks[symbol] = {f"{m}m": check_labels(frames[(symbol, m)], m, ref) for m in (10, 30)}
        checks[symbol]["official_close_time"] = stock_close_times(ref)
    post = pd.concat([post_close(frames[(FUTURES, m)], m, frames[("SET50", m)]) for m in (10, 30)], ignore_index=True)
    post.to_parquet(out / "futures_post_close.parquet", index=False)
    checks["futures_post_close"] = {
        f"{m}m": {"days": int((part := post[post["tf_minutes"] == m]).shape[0]),
                  "zero_volume_post_share": round(float((part["volume_post"] == 0).mean()), 4),
                  "post_close_sd_bp": round(float(part["post_close_logret"].std() * 1e4), 1),
                  "roll_profile": roll_profile(part.reset_index(drop=True))}
        for m in (10, 30)}
    manifest["checks"] = checks
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    manifest = run(args.source.expanduser(), args.out)
    print(json.dumps({"files": len(manifest["files"]), "checks": manifest["checks"]}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
