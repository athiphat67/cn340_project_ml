"""P5 production prediction path for Task 2 (cutoff-aware, append-only).

``predict_latest`` loads the newest trained bundle for a symbol, builds the
feature row for the latest complete day (Zone-A lags + day-``t`` open only, so
nothing after the 16:00 cutoff can enter), scores it and appends one record to
``data/predictions/``. Existing rows are never rewritten.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

import pandas as pd

from v2_arch.config import get_section
from v2_arch.models import torch_training as tt
from v2_arch.models.torch_gru import load_model_from_bundle as load_gru_bundle
from v2_arch.models.torch_gru import make_windows
from v2_arch.models.torch_mlp import load_model_from_bundle as load_mlp_bundle
from v2_arch.pipeline import assemble_symbol_dataset

PREDICTION_COLUMNS = [
    "date",
    "symbol",
    "task",
    "model_name",
    "model_version",
    "proba_up",
    "pred_label",
    "cutoff_ts",
    "created_at",
]


def latest_bundle(artifacts_dir: str | Path, symbol: str) -> Path:
    """Newest bundle file for the symbol; raises when nothing is trained yet."""
    artifacts = Path(artifacts_dir)
    bundles = sorted(artifacts.glob(f"*_{symbol}_*.joblib"), key=lambda p: p.stat().st_mtime)
    if not bundles:
        raise FileNotFoundError(f"no trained model bundle for {symbol} under {artifacts}")
    return bundles[-1]


def _score_latest(bundle: dict, ds: dict) -> float:
    """P(Up) for the final feature row using the bundle's stored scaler."""
    model_name = str(bundle["model_name"])
    if model_name == "torch_gru":
        model, scaler = load_gru_bundle(bundle, device="cpu")
        seq_len = int(bundle["seq_len"])
        windows, _ = make_windows(ds["X_all"], ds["y_all"], seq_len)
        window = windows[-1:]
        flat = window.reshape(-1, window.shape[-1])
        scaled = scaler.transform(flat).reshape(window.shape)
    elif model_name == "torch_mlp":
        model, scaler = load_mlp_bundle(bundle, device="cpu")
        scaled = scaler.transform(ds["X_all"].tail(1).to_numpy(dtype="float64"))
    else:
        raise ValueError(f"unknown bundle model_name '{model_name}'")
    proba = tt.predict_proba_up(model, scaled, tt.resolve_device("cpu"))
    return float(proba[-1])


def predict_latest(cfg: dict, symbol: str | None = None) -> dict:
    """Append one cutoff-aware prediction record; returns the written row."""
    data_cfg = get_section(cfg, "data")
    symbols = [str(s) for s in data_cfg["symbols"]]
    symbol = symbol or symbols[0]
    if symbol not in symbols:
        raise ValueError(f"symbol '{symbol}' not in configured symbols {symbols}")

    paths = get_section(cfg, "paths")
    bundle_path = latest_bundle(paths["artifacts_dir"], symbol)
    bundle = tt.load_bundle(bundle_path)

    ds = assemble_symbol_dataset(cfg, symbol)
    cutoff_ts = pd.Timestamp(ds["timestamps_all"].iloc[-1])
    proba_up = _score_latest(bundle, ds)
    eval_cfg = get_section(cfg, "evaluation")
    threshold = float(bundle.get("threshold", eval_cfg.get("threshold", 0.5)))
    record = {
        "date": cutoff_ts.date().isoformat(),
        "symbol": symbol,
        "task": "task2",
        "model_name": str(bundle["model_name"]),
        "model_version": str(bundle.get("config_hash", ""))[:12],
        "proba_up": f"{proba_up:.6f}",
        "pred_label": int(proba_up >= threshold),
        "cutoff_ts": cutoff_ts.isoformat(),
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }

    predictions_dir = Path(paths["predictions_dir"])
    predictions_dir.mkdir(parents=True, exist_ok=True)
    csv_path = predictions_dir / f"task2_{symbol}_predictions.csv"
    is_new = not csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if is_new:
            writer.writerow(PREDICTION_COLUMNS)
        writer.writerow([record[column] for column in PREDICTION_COLUMNS])
    record["csv_path"] = str(csv_path)
    return record
