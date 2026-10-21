"""Read-only real-data contract and mutation gates for the CNN workflow."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .data import inner_partition, original_history, prepare_data, audit_target_prices


def audit_inputs(cfg: dict) -> dict:
    """Prove row coverage, label timing and own-stock cutoff-safe inputs."""
    combined, hashes = original_history(cfg)
    results = {}
    for symbol in cfg["data"]["symbols"]:
        data = prepare_data(combined, symbol, cfg)
        for fold in data.folds:
            inner_partition(data, fold.train, cfg)
            if data.outcome_date.iloc[fold.train].max() >= data.prediction_date.iloc[fold.valid[0]]:
                raise ValueError("outer training outcomes are unavailable at validation cutoff")
        for kind in ("other_stock", "label_bars"):
            changed = combined.copy()
            mask = changed.symbol.ne(symbol) if kind == "other_stock" else changed.timestamp.dt.strftime("%H:%M").eq("16:00")
            changed.loc[mask, ["open", "high", "low", "close"]] *= 1.01
            other = prepare_data(changed, symbol, cfg, reference=data.reference)
            for lookback in data.tensors:
                if not np.array_equal(data.tensors[lookback], other.tensors[lookback]):
                    raise ValueError(f"{kind} mutation changed {symbol} spectral inputs")
        row = len(data.y) // 2
        date = pd.Timestamp(data.prediction_date.iloc[row])
        changed = combined.copy()
        mask = changed.symbol.eq(symbol) & changed.trade_date.gt(date)
        changed.loc[mask, ["open", "high", "low", "close"]] *= 1.01
        other = prepare_data(changed, symbol, cfg, reference=data.reference)
        if not np.array_equal(data.tensors[60][row], other.tensors[60][row]):
            raise ValueError("future rows changed the current input")
        changed = combined.copy()
        mask = changed.symbol.eq(symbol) & changed.trade_date.eq(date) & changed.timestamp.dt.strftime("%H:%M").eq("15:30")
        changed.loc[mask, ["open", "high", "low", "close"]] *= 1.01
        control = prepare_data(changed, symbol, cfg, reference=data.reference)
        if np.array_equal(data.tensors[60][row], control.tensors[60][row]):
            raise ValueError("pre-cutoff control did not change the input")
        results[symbol] = {"pass": True, "target_contract": audit_target_prices(combined, symbol, cfg),
                           "identity_hash": data.identity_hash,
                           "train_rows": int(data.split.eq("train").sum()),
                           "valid_rows": int(data.split.eq("valid").sum()),
                           "tensor_shapes": {str(key): list(value.shape) for key, value in data.tensors.items()},
                           "fold_counts": [[len(fold.train), len(fold.valid)] for fold in data.folds],
                           "checks": ["original_reference_row_identity", "20_and_60_session_coverage", "outer_label_availability",
                                      "inner_purge_label_availability", "other_stock_invariance", "label_bar_invariance",
                                      "future_row_invariance", "pre_cutoff_control"]}
    _, after = original_history(cfg)
    if after != hashes:
        raise ValueError("dataset hashes changed during audit")
    return {"pass": True, "input_hashes": hashes, "stocks": results, "test_scored": False}
