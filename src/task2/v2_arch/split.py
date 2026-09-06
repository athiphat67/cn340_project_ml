"""Chronological splitting utilities for Task 2."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import pandas as pd


def time_split(index: Sequence, train_frac: float, val_frac: float) -> tuple[list, list, list]:
    """Split a chronologically ordered index into train/val/test slices.

    Asserts strict chronological order (no shuffling), no overlap and full
    coverage. Fractions are applied in order: ``[0, train)``,
    ``[train, train+val)``, remainder test.
    """
    if not 0.0 < train_frac < 1.0 or not 0.0 < val_frac < 1.0 or train_frac + val_frac >= 1.0:
        raise ValueError("fractions must satisfy 0 < train_frac, val_frac and train+val < 1")
    ordered = list(index)
    if len(ordered) != len(set(ordered)):
        raise ValueError("index contains duplicates")
    try:
        if not pd.Series(ordered).is_monotonic_increasing:
            raise AssertionError("index is not in strict chronological order; refusing to shuffle")
    except TypeError:
        pass
    n = len(ordered)
    train_end = int(n * train_frac)
    val_end = int(n * (train_frac + val_frac))
    train, val, test = ordered[:train_end], ordered[train_end:val_end], ordered[val_end:]
    assert not (set(train) & set(val)) and not (set(val) & set(test)) and not (set(train) & set(test))
    assert len(train) + len(val) + len(test) == n
    return train, val, test


def load_windows(manifest_path: str | Path) -> dict[str, dict[str, str]]:
    """Read split date windows from a split manifest JSON.

    Returns ``{"train": {"start": ..., "end_exclusive": ...}, ...}``.  The
    window labels come from the manifest itself, so a train/valid-only
    manifest yields exactly those two windows (no hard-coded ``test``).
    """
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Split manifest not found: {manifest_path}")
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    windows_raw = manifest["windows"]
    windows: dict[str, dict[str, str]] = {}
    for label, window in windows_raw.items():
        start_key = "start_date"
        end_key = "end_date_exclusive"
        if start_key not in window or end_key not in window:
            raise KeyError(f"manifest window '{label}' lacks {start_key}/{end_key}")
        windows[label] = {"start": window[start_key], "end_exclusive": window[end_key]}
    return windows


def assign_split_labels(dates: pd.Series, windows: dict[str, dict[str, str]]) -> pd.Series:
    """Map each date to its split label; dates outside all windows get 'reserved'."""
    stamps = pd.to_datetime(pd.Series(dates).reset_index(drop=True))
    labels = pd.Series("reserved", index=stamps.index, dtype="object")
    for label, window in windows.items():
        start = pd.Timestamp(window["start"])
        end = pd.Timestamp(window["end_exclusive"])
        if isinstance(stamps.dtype, pd.DatetimeTZDtype):
            tz = stamps.dtype.tz
            start = start.tz_localize(tz)
            end = end.tz_localize(tz)
        mask = (stamps >= start) & (stamps < end)
        labels[mask] = label
    return labels
