"""Prediction helpers for full-history next-session model bundles."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from v3_arch.config import load_config

from .comparison import adapter_for
from .dataset import load_symbol_dataset


def prediction_row(
    adapter,
    bundle: dict,
    latest_X: pd.DataFrame,
    prediction_date: pd.Timestamp,
    gate: dict | None = None,
) -> dict:
    metadata = bundle["metadata"]
    feature_names = list(metadata["features"])
    matrix = latest_X.loc[:, feature_names].to_numpy(dtype="float64", copy=True)
    probabilities = np.mean(
        [adapter.predict_proba(state, matrix) for state in bundle["states"]], axis=0
    )
    probability = float(probabilities[0])
    threshold = float(metadata["threshold"])
    gate = gate or {}
    return {
        "symbol": metadata["symbol"],
        "model": metadata["model"],
        "prediction_date": str(pd.Timestamp(prediction_date).date()),
        "horizon": "next_trading_session",
        "target_session_date": None,
        "probability_up": probability,
        "threshold": threshold,
        "prediction": int(probability >= threshold),
        "label": "Up" if probability >= threshold else "Not Up",
        "deployment_status": metadata.get("deployment_status", "paper_trade_only"),
        "signal_status": gate.get("signal_status", "paper_trade_unreviewed"),
        "paper_trade_eligible": bool(gate.get("paper_trade_eligible", False)),
        "eligible_for_live_orders": False,
    }


def predict_winners(
    config_path: str | Path,
    winners: dict[str, str],
    gates: dict[str, dict] | None = None,
) -> pd.DataFrame:
    """Predict the next trading session from each symbol's newest feature row."""
    cfg = load_config(config_path)
    rows = []
    artifact_dir = Path(cfg["outputs"]["artifacts_dir"])
    for symbol in cfg["data"]["symbols"]:
        model = winners[symbol]
        adapter = adapter_for(model, cfg, device="cpu")
        bundle = adapter.load(artifact_dir / f"{symbol}_{model}_all_history.joblib")
        dataset = load_symbol_dataset(cfg, symbol)
        rows.append(
            prediction_row(
                adapter,
                bundle,
                dataset.latest_X,
                dataset.latest_prediction_date,
                None if gates is None else gates.get(symbol),
            )
        )
    return pd.DataFrame(rows)
