"""Restore trusted local bundles without fitting or changing their decisions."""
from __future__ import annotations

import joblib
import numpy as np
import torch

from paper_cnn_arch.models import PaperCNN
from paper_cnn_arch.preprocessing import ImagePreprocessor
from spectral_v2_arch.runtime import batch_scores, resolve_device
from .config import TARGET
from .training import adapter_for


def predict_bundle(path, raw: np.ndarray, expected_target: str = TARGET) -> np.ndarray:
    bundle = joblib.load(path)
    if bundle["target"] != expected_target or bundle["information_boundary"] != "completed_session":
        raise ValueError("incompatible target or information boundary")
    cfg, model = bundle["configuration"], bundle["model"]
    if model in {"mlp", "logreg", "histgb"}:
        X = bundle["imputer"].transform(raw)[:, bundle["selected"]]
        adapter = adapter_for(model, cfg)
        return np.mean([adapter.predict_proba(state, X) for state in bundle["states"]], axis=0)
    paper = cfg["paper"]
    device = resolve_device(paper)
    X = ImagePreprocessor.restore(bundle["preprocessing"], paper).transform(raw)
    scores = []
    for state in bundle["states"]:
        fitted = PaperCNN(model, bundle["shape"], paper).to(device)
        fitted.load_state_dict(state)
        scores.append(batch_scores(fitted, X, device, paper["training"]["inference_batch_size"]))
        del fitted
    return np.mean(scores, axis=0)
