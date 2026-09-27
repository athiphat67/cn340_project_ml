"""Build v3 30-minute split parquets + manifest from the 10-minute SET masters.

The 10m masters carry intraday bars anchored on odd minutes (morning opens
09:50, afternoon opens 14:20) plus a 16:30 closing-auction bar. This module
resamples each symbol onto the canonical v3 30-minute grid (see ``session``)
so that the canonical 16:00 bar aggregates the closing auction and its close
equals the SET daily close, then writes chronological train/valid/test splits
and a manifest recording fixed window boundaries, per-symbol row counts,
checksums, source hashes, and rejected incomplete sessions.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import pandas as pd

from . import session

ATTR_COLUMNS = ("open", "high", "low", "close", "volume")
DATETIME_COLUMN = "timestamp"


def _agg_open(series: pd.Series) -> float:
    return series.iloc[0] if len(series) else float("nan")


def _agg_close(series: pd.Series) -> float:
    return series.iloc[-1] if len(series) else float("nan")


def _assign_canonical_bar(timestamp: pd.Timestamp) -> time | None:
    """Map a 10m bar's ``timestamp`` to its canonical 30m bar start time.

    Returns ``None`` for bars that fall in the lunch gap or outside the session
    (these are dropped). A bar with timestamp ``t`` belongs to the canonical bar
    whose span ``[start, end)`` contains ``t``; the 16:30 closing bar is folded
    into the canonical 16:00 (target) bar.
    """
    minutes = timestamp.hour * 60 + timestamp.minute
    for i, start in enumerate(session._BOUNDARY_MINUTES[:-1]):
        end = session._BOUNDARY_MINUTES[i + 1]
        if start <= minutes < end:
            return session.BAR_TIMES[i]
    return None


def row_signature(df: pd.DataFrame) -> str:
    """Stable SHA-256 over the split frame's stored payload."""
    frame = df.copy()
    if DATETIME_COLUMN in frame.columns:
        frame[DATETIME_COLUMN] = frame[DATETIME_COLUMN].map(
            lambda ts: ts.isoformat() if hasattr(ts, "isoformat") else ts
        )
    payload = frame.to_json(orient="split", date_format="iso")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def file_signature(path: str | Path) -> str:
    """Return the SHA-256 of a file without loading it entirely into memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_master(path: str | Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    df = df.sort_values(DATETIME_COLUMN)
    return df.reset_index(drop=True)


def resample_30m(df: pd.DataFrame) -> pd.DataFrame:
    """Resample one symbol's 10m bars onto the canonical 30m session grid.

    ``df`` must contain ``timestamp``, ``open``, ``high``, ``low``, ``close``,
    ``volume`` and ``trade_date`` columns. The result is indexed by
    ``(trade_date, bar_time)`` with columns ``open/high/low/close/volume`` and
    ``session``. Bars outside the session or inside the lunch gap are dropped.
    """
    required = {"timestamp", "trade_date"} | set(ATTR_COLUMNS)
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Resampler input missing columns: {sorted(missing)}")

    df = df.copy()
    df["bar_time"] = df["timestamp"].map(_assign_canonical_bar)
    df = df.dropna(subset=["bar_time"]).copy()
    df["session"] = df["bar_time"].map(
        lambda t: "morning" if t in session.MORNING_BAR_TIMES else "afternoon"
    )

    grouped = df.groupby(["trade_date", "bar_time"], sort=True)
    out = grouped.agg(
        open=(ATTR_COLUMNS[0], _agg_open),
        high=(ATTR_COLUMNS[1], "max"),
        low=(ATTR_COLUMNS[2], "min"),
        close=(ATTR_COLUMNS[3], _agg_close),
        volume=(ATTR_COLUMNS[4], "sum"),
    )
    session_series = df.groupby(["trade_date", "bar_time"], sort=True)["session"].first()
    out = out.join(session_series)
    out = out.reset_index()

    ts = pd.to_datetime(
        out["trade_date"].astype(str) + " " + out["bar_time"].astype(str)
    )
    out.insert(0, "timestamp", pd.DatetimeIndex(ts).tz_localize(_tz(df)))
    return out.sort_values(["trade_date", "timestamp"]).reset_index(drop=True)


def reject_incomplete_sessions(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Remove days that do not contain the complete canonical 11-bar grid.

    Split boundaries are assigned before this function is called. Therefore a
    rejected day never shifts a later day into another split.
    """
    expected = {t.strftime("%H:%M") for t in session.BAR_TIMES}
    rejected: list[dict[str, Any]] = []
    accepted_dates: list[Any] = []
    for trade_date, group in df.groupby("trade_date", sort=True):
        observed = {
            value.strftime("%H:%M") if hasattr(value, "strftime") else str(value)[:5]
            for value in group["bar_time"]
        }
        if observed == expected and len(group) == len(expected):
            accepted_dates.append(trade_date)
        else:
            rejected.append(
                {
                    "trade_date": _iso_date(trade_date),
                    "observed_bars": int(len(group)),
                    "missing_bar_times": sorted(expected - observed),
                }
            )
    clean = df[df["trade_date"].isin(accepted_dates)].copy()
    return clean.reset_index(drop=True), rejected


def _tz(df: pd.DataFrame) -> str | None:
    if DATETIME_COLUMN in df.columns and not df[DATETIME_COLUMN].empty:
        arr = df[DATETIME_COLUMN]
        first = arr.iloc[0]
        if hasattr(first, "tz"):
            return str(first.tz)
    return None


def split_days(
    dates: list[date], train_frac: float, val_frac: float, test_frac: float
) -> dict[str, list[date]]:
    """Chronological day-level split into train/valid/test without shuffling."""
    fractions = (float(train_frac), float(val_frac), float(test_frac))
    if any(value <= 0.0 for value in fractions) or abs(sum(fractions) - 1.0) > 1e-9:
        raise ValueError("train/validation/test fractions must be positive and sum to 1")
    dates = sorted(dates)
    n = len(dates)
    n_train = int(round(n * train_frac))
    n_val = int(round(n * val_frac))
    if n_train + n_val >= n:
        raise ValueError("split fractions leave no reserved test days")
    return {
        "train": dates[:n_train],
        "valid": dates[n_train : n_train + n_val],
        "test": dates[n_train + n_val :],
    }


def build_splits(
    master_dir: str | Path,
    master_files: dict[str, str],
    out_dir: str | Path,
    symbols: list[str],
    train_frac: float,
    val_frac: float,
    test_frac: float,
    split_files: dict[str, str],
) -> pd.DataFrame:
    """Resample all masters, write per-symbol + combined splits, return the manifest."""
    master_dir = Path(master_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    required_splits = {"train", "valid", "test"}
    if set(split_files) != required_splits:
        raise ValueError(f"split_files must contain exactly {sorted(required_splits)}")
    combined: dict[str, list[pd.DataFrame]] = {name: [] for name in split_files}
    rejected_sessions: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}

    for symbol in symbols:
        path = master_dir / master_files[symbol]
        source_hashes[symbol] = file_signature(path)
        raw = load_master(path)
        resampled = resample_30m(raw)
        resampled["symbol"] = symbol
        dates = sorted(pd.unique(resampled["trade_date"]).tolist())
        split_date_map = split_days(dates, train_frac, val_frac, test_frac)

        for split, day_set in split_date_map.items():
            candidate = resampled[resampled["trade_date"].isin(day_set)].copy()
            frame, rejected = reject_incomplete_sessions(candidate)
            rejected_sessions.extend(
                {"symbol": symbol, "split": split, **item} for item in rejected
            )
            combined[split].append(frame)
            path_out = out_dir / f"{symbol}_{split}.parquet"
            frame.to_parquet(path_out, index=False)
            records.append(
                {
                    "symbol": symbol,
                    "split": split,
                    "rows": int(len(frame)),
                    "days": int(frame["trade_date"].nunique()),
                    "start": _iso_date(frame["trade_date"].min()),
                    "end": _iso_date(frame["trade_date"].max()),
                    "boundary_start": _iso_date(day_set[0]),
                    "boundary_end": _iso_date(day_set[-1]),
                    "path": str(path_out),
                    "sha256": row_signature(frame),
                }
            )

    combined_records: dict[str, dict] = {}
    for split, frames in combined.items():
        if frames:
            full = pd.concat(frames, ignore_index=True).sort_values(
                ["symbol", "timestamp"]
            ).reset_index(drop=True)
            path_out = out_dir / split_files[split]
            full.to_parquet(path_out, index=False)
            combined_records[split] = {
                "rows": int(len(full)),
                "days": int(full["trade_date"].nunique()),
                "start": _iso_date(full["trade_date"].min()),
                "end": _iso_date(full["trade_date"].max()),
                "path": str(path_out),
                "sha256": row_signature(full),
            }

    manifest = {
        "pipeline_version": "v3",
        "interval": "30min",
        "grid": [t.strftime("%H:%M") for t in session.BAR_TIMES],
        "grid_hour": "Asia/Bangkok",
        "source": {
            symbol: str((master_dir / master_files[symbol]).resolve())
            for symbol in symbols
        },
        "source_sha256": source_hashes,
        "split_fracs": {"train": train_frac, "valid": val_frac, "test": test_frac},
        "per_symbol": records,
        "combined": combined_records,
        "quality": {
            "policy": "reject_incomplete_canonical_11_bar_sessions",
            "approved_partial_session_exceptions": [],
            "rejected_incomplete_sessions": rejected_sessions,
        },
        "timezone_aware": bool(combined_records),
    }
    manifest_path = out_dir / "split_manifest.json"
    manifest_path.write_text(_manifest_text(manifest), encoding="utf-8")
    return manifest_path


def _iso_date(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _manifest_text(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, default=str)


def main(argv: list[str] | None = None) -> int:
    """CLI driver: resample masters into 30m splits + manifest from config.

    Usage: ``python -m v3_arch.build_splits_30m <config>``
    """
    import sys

    from .config import get_section, load_config

    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print("usage: python -m v3_arch.build_splits_30m <config.yaml>", file=sys.stderr)
        return 2
    cfg = load_config(argv[0])
    data_cfg = get_section(cfg, "data")
    splits_cfg = get_section(cfg, "splits")
    manifest_path = build_splits(
        data_cfg["master_dir"],
        data_cfg["master_files"],
        data_cfg["split_dir"],
        data_cfg["symbols"],
        splits_cfg["train_frac"],
        splits_cfg["val_frac"],
        splits_cfg["test_frac"],
        {
            **data_cfg["split_files"],
            "test": data_cfg["reserved_test_file"],
        },
    )
    print(f"wrote 30m splits + manifest to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
