"""pipeline helpers for the v3 run seam (Seam B).

``assemble_symbol_dataset`` combines real 30m splits from disk into a per-symbol
dataset (features/target/weights + train/valid index), and ``gru_window_dataset``
materialises Zone-A-safe weighted windows for the GRU candidate.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import dataset as ds
from .models.torch_gru import make_windows


def assemble_symbol_dataset(cfg: dict, symbol: str) -> dict:
    """Load 30m splits and assemble one symbol's modeling dataset (Seam A wrapper).

    Returns a dict with ``X``, ``y``, ``weight`` per split plus feature names and
    metadata, mirroring the v2 ``assemble_symbol_dataset`` contract so the run
    seam stays constant.
    """
    data_cfg = cfg["data"]
    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    split_dir = data_cfg["split_dir"]
    split_files = data_cfg.get("split_files", {"train": "train.parquet", "valid": "valid.parquet"})

    combined = ds.load_combined(split_dir, split_files)
    dataset = ds.assemble_symbol_dataset(combined, symbol, split_dir, split_files, lam)
    split_names = list(split_files)
    built = {
        "X": dataset.X,
        "target": dataset.target,
        "sample_weight": dataset.sample_weight,
        "splits": split_names,
        "feature_names": list(dataset.X.columns),
        "symbol": symbol,
        "interval": data_cfg.get("interval", "30min"),
        "combine": dataset,
    }
    for split in split_names:
        X, y, w = pull_split(built, split)
        built[split] = {"X": X, "y": y, "weight": w}
    return built


def load_combined_frame(cfg: dict) -> pd.DataFrame:
    """Return the combined (train+valid) 30m frame from the config's split files."""
    data_cfg = cfg["data"]
    split_dir = data_cfg["split_dir"]
    split_files = data_cfg.get("split_files", {"train": "train.parquet", "valid": "valid.parquet"})
    return ds.load_combined(split_dir, split_files)


def pull_split(built: dict, split: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (X, y, weight) numpy arrays for one split label."""
    dataset = built["combine"]
    view = dataset.view(split)
    return (
        view["X"].to_numpy(dtype="float64"),
        view["y"].to_numpy(dtype="float64"),
        view["weight"].to_numpy(dtype="float64"),
    )


def gru_window_dataset(built: dict, seq_len: int) -> dict:
    """Build Zone-A-safe windows for train/valid with per-target weights."""
    result = {}
    for split in ("train", "valid"):
        X, y, w = pull_split(built, split)
        win_X, win_y, win_w = make_windows(X, y, w, seq_len)
        result[split] = {"X": win_X, "y": win_y, "weight": win_w}
    return result