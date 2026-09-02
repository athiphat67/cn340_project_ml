"""v3 prediction from a saved bundle.

Loads a v3 ensemble bundle, rebuilds the members sharing one scaler, scales raw
features and returns averaged P(Up) (and optionally a decision) for new rows.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from v3_arch.models import torch_training as tt
from v3_arch.models.torch_gru import build_gru_from_bundle
from v3_arch.models.torch_mlp import build_mlp_from_bundle


def load_predictor(bundle: dict):
    """Return a callable ``predict(X) -> P(Up)`` plus metadata for a saved bundle."""
    model_name = bundle["model_name"]
    scaler = tt.QuantileScaler.from_state(bundle["scaler"])
    state_dicts = bundle.get("state_dicts", [bundle["state_dict"]] if "state_dict" in bundle else [])
    if not state_dicts:
        raise ValueError("bundle has no model state dicts")

    members = []
    for sd in state_dicts:
        member_bundle = dict(bundle)
        member_bundle["state_dict"] = sd
        if model_name == "torch_gru":
            members.append(build_gru_from_bundle(member_bundle))
        else:
            members.append(build_mlp_from_bundle(member_bundle))
    resolved = tt.resolve_device(bundle.get("device"))
    threshold = float(bundle.get("threshold", 0.5))

    def predict(X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype="float64")
        scaled = scaler.transform(X)
        return tt.ensemble_proba(members, scaled, resolved)

    return {
        "predict_proba": predict,
        "model_name": model_name,
        "ensemble_size": len(members),
        "seeds": bundle.get("seeds"),
        "threshold": threshold,
        "feature_names": bundle.get("feature_names"),
        "symbol": bundle.get("symbol"),
    }


def predict_from_bundle(path: str | Path, X: np.ndarray) -> dict:
    bundle = tt.load_bundle(path)
    info = load_predictor(bundle)
    proba = info["predict_proba"](X)
    info["probabilities"] = proba
    info["predictions"] = (proba >= info["threshold"]).astype(int)
    return info