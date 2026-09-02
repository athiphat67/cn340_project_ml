"""Shared dataset assembly for Task 2 experiments and prediction (P4.5/P5).

Features and targets are computed on the chronologically combined frame so
boundary rows see prior-split history, then sliced by manifest windows -- the
same contract as :func:`task2.load_data.load_combined_dataset`.  Winsoriser
and rolling z-score transforms are applied between feature construction and
complete-case filtering.

Splits are taken from the config ``data.split_files`` (currently ``train`` and
``valid`` only after the 2026-08-27 bake-off restart removed the test split),
so no row from a split outside the configured files can enter the dataset.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from v2_arch.config import get_section
from v2_arch.features import (
    Winsorizer,
    build_features,
    complete_cases,
    resolve_features,
    rolling_zscore,
)
from v2_arch.load_data import combine_splits, load_split_frames
from v2_arch.models.torch_gru import make_windows
from v2_arch.split import assign_split_labels, load_windows
from v2_arch.target import build_target


def assemble_symbol_dataset(cfg: dict, symbol: str) -> dict:
    """Build the per-symbol feature/target dataset sliced by manifest windows.

    Returns ``X``/``y`` per configured split plus the full ordered arrays
    (``X_all``, ``y_all``, ``labels_all``, ``timestamps_all``) that sequence
    models need so windows may reach back across split boundaries into
    legitimate history.  ``splits`` lists the slice keys actually produced
    (the configured ``data.split_files``).
    """
    data_cfg = get_section(cfg, "data")
    interval = str(data_cfg.get("interval", "1d"))
    split_files = dict(data_cfg["split_files"])
    frames = load_split_frames(data_cfg["split_dir"], split_files, interval=interval)
    combined = combine_splits(frames)
    sub = combined[combined["symbol"] == symbol].reset_index(drop=True)
    if sub.empty:
        raise ValueError(f"no rows for symbol {symbol} in splits")

    features_cfg = get_section(cfg, "features")
    groups = features_cfg.get("groups_enabled")
    feature_names = features_cfg.get("feature_names")
    feats_raw = build_features(sub, groups, feature_names)
    resolved = resolve_features(groups, feature_names)

    windows = load_windows(data_cfg["manifest_path"])
    labels_full = assign_split_labels(sub["timestamp"], windows)
    train_mask = (labels_full == "train").to_numpy()

    wins_state = None
    wins_cfg = features_cfg.get("winsorize", {})
    if wins_cfg.get("enabled", False):
        cols = wins_cfg["columns"]
        wins = Winsorizer(
            lower_q=float(wins_cfg.get("lower_quantile", 0.01)),
            upper_q=float(wins_cfg.get("upper_quantile", 0.99)),
            columns=cols,
        )
        wins.fit(feats_raw.loc[train_mask])
        feats = wins.transform(feats_raw)
        wins_state = wins.state()
    else:
        feats = feats_raw

    rz_cfg = features_cfg.get("rolling_zscore", {})
    if rz_cfg.get("enabled", False):
        feats = rolling_zscore(feats, rz_cfg["columns"], int(rz_cfg.get("window", 60)))

    target = build_target(sub)
    idx = complete_cases(feats, target)

    X_all = feats.loc[idx].reset_index(drop=True)
    y_all = target.loc[idx].astype(int).reset_index(drop=True)
    stamps = sub.loc[idx, "timestamp"].reset_index(drop=True)
    labels_all = labels_full.loc[idx].to_numpy()

    split_labels = list(split_files.keys())
    out: dict = {
        "symbol": symbol,
        "interval": interval,
        "feature_names": list(X_all.columns),
        "feature_groups_enabled": list(resolved),
        "windows": windows,
        "splits": split_labels,
        "n_rows": int(len(X_all)),
        "X_all": X_all,
        "y_all": y_all.to_numpy(),
        "labels_all": labels_all,
        "timestamps_all": stamps,
        "winsorizer_state": wins_state,
    }
    for label in split_labels:
        mask = labels_all == label
        if not mask.any():
            raise ValueError(f"empty '{label}' slice for {symbol}; check manifest windows")
        out[label] = {"X": X_all[mask].reset_index(drop=True), "y": y_all[mask]}
    out["train_up_share"] = float(out["train"]["y"].mean())
    return out


def gru_window_dataset(ds: dict, seq_len: int) -> dict[str, dict[str, np.ndarray]]:
    """Slice GRU windows by the split label of each window's target row.

    Window ``i`` covers rows ``[i-seq_len, i-1]`` and predicts row ``i``; rows
    are all finite (complete cases), so window ``j`` maps to row ``j+seq_len``
    and label alignment is asserted rather than assumed.
    """
    Xw, yw = make_windows(ds["X_all"], ds["y_all"], seq_len)
    expected = len(ds["y_all"]) - seq_len
    assert len(Xw) == expected, "window/label misalignment after finite-row filtering"
    labels_w = ds["labels_all"][seq_len:]
    out: dict[str, dict[str, np.ndarray]] = {}
    for label in ds["splits"]:
        mask = labels_w == label
        out[label] = {"X": Xw[mask], "y": yw[mask]}
        if len(out[label]["y"]) == 0:
            raise ValueError(f"empty '{label}' window slice; need more rows than seq_len={seq_len}")
    return out
