"""Chronological split utilities using the approved shared boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml


SPLIT_NAMES = ("train", "valid", "test")


@dataclass(frozen=True)
class SplitWindow:
    start_date: pd.Timestamp
    end_date_exclusive: pd.Timestamp


def load_split_windows(config_path: Path) -> dict[str, SplitWindow]:
    """Load the already-approved evaluation windows from default.yaml."""

    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    raw = config.get("data", {}).get("evaluation_splits")
    if not isinstance(raw, dict):
        raise ValueError("Shared config must define data.evaluation_splits")

    windows: dict[str, SplitWindow] = {}
    for name in SPLIT_NAMES:
        item = raw.get(name)
        if not isinstance(item, dict):
            raise ValueError(f"Missing evaluation split: {name}")
        window = SplitWindow(
            start_date=pd.Timestamp(item["start_date"]),
            end_date_exclusive=pd.Timestamp(item["end_date_exclusive"]),
        )
        if window.start_date >= window.end_date_exclusive:
            raise ValueError(f"Empty or reversed evaluation split: {name}")
        windows[name] = window

    ordered = [windows[name] for name in SPLIT_NAMES]
    for previous, current in zip(ordered[:-1], ordered[1:], strict=True):
        if previous.end_date_exclusive > current.start_date:
            raise ValueError("Evaluation split windows overlap")
    return windows


def assign_splits(
    frame: pd.DataFrame, windows: dict[str, SplitWindow]
) -> pd.DataFrame:
    """Assign approved chronological split labels without random shuffling."""

    if "split" in frame.columns:
        raise ValueError("Split column already exists")
    if "trade_date" not in frame.columns:
        raise ValueError("Missing trade_date column")

    result = frame.copy()
    dates = pd.to_datetime(result["trade_date"], errors="raise")
    result["split"] = pd.NA
    for name in SPLIT_NAMES:
        window = windows[name]
        mask = (dates >= window.start_date) & (dates < window.end_date_exclusive)
        if result.loc[mask, "split"].notna().any():
            raise ValueError(f"Rows match multiple split windows at {name}")
        result.loc[mask, "split"] = name

    result = result[result["split"].notna()].copy()
    result["split"] = result["split"].astype(str)
    if result.empty:
        raise ValueError("No modeling rows fall inside evaluation windows")

    for symbol in sorted(result["symbol"].unique()):
        symbol_frame = result[result["symbol"] == symbol]
        for name in SPLIT_NAMES:
            subset = symbol_frame[symbol_frame["split"] == name]
            if subset.empty:
                raise ValueError(f"{symbol} has no rows in {name}")
            if subset["target"].nunique() < 2:
                raise ValueError(f"{symbol} {name} contains only one target class")
        maxima = {
            name: symbol_frame.loc[symbol_frame["split"] == name, "trade_date"].max()
            for name in SPLIT_NAMES
        }
        minima = {
            name: symbol_frame.loc[symbol_frame["split"] == name, "trade_date"].min()
            for name in SPLIT_NAMES
        }
        if not (maxima["train"] < minima["valid"] <= maxima["valid"] < minima["test"]):
            raise ValueError(f"Chronological ordering failed for {symbol}")

    return result.sort_values(["symbol", "trade_date"], kind="stable").reset_index(
        drop=True
    )


def split_symbol_frame(frame: pd.DataFrame, symbol: str) -> dict[str, pd.DataFrame]:
    """Return chronological train/valid/test frames for one symbol."""

    symbol_frame = frame[frame["symbol"] == symbol]
    if symbol_frame.empty:
        raise ValueError(f"Unknown or empty symbol: {symbol}")
    return {
        name: symbol_frame[symbol_frame["split"] == name]
        .sort_values("trade_date", kind="stable")
        .reset_index(drop=True)
        for name in SPLIT_NAMES
    }
