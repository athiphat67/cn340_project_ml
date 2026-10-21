"""Restore saved development-fold bundles; no full-history production refit."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import torch

from spectral_v2_arch.runtime import batch_scores, resolve_device
from next_day_arch.target import NEXT_SESSION_OPEN_CLOSE_TARGET

from .models import PaperCNN
from .preprocessing import ImagePreprocessor


def predict_bundle(path: str | Path, raw: np.ndarray, device: str = "cuda", *,
                   expected_target: str = NEXT_SESSION_OPEN_CLOSE_TARGET) -> np.ndarray:
    """Restore trusted locally generated weights and their fitted preprocessing.

    Caller supplies raw cutoff-safe numeric inputs in the recorded feature order.
    Sigmoid outputs are scores, not a claim of calibrated probabilities.
    """
    bundle = torch.load(path, map_location="cpu", weights_only=False)
    if bundle.get('target') != expected_target:
        raise ValueError('saved CNN target differs from the requested target')
    cfg = copy.deepcopy(bundle["configuration"])
    cfg["training"]["device"] = device
    target = resolve_device(cfg)
    preprocessor = ImagePreprocessor.restore(bundle["preprocessing"], cfg)
    values = preprocessor.transform(raw)
    if list(values.shape[1:]) != bundle["input_shape"]:
        raise ValueError("input shape differs from saved model")
    scores = []
    for state in bundle["states"]:
        model = PaperCNN(bundle["architecture"], tuple(values.shape[1:]), cfg).to(target)
        model.load_state_dict(state)
        scores.append(batch_scores(model, values, target, cfg["training"]["inference_batch_size"]))
        del model
    return np.mean(scores, axis=0)
