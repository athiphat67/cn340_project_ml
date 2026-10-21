"""Inner-only stopping selection and fresh fixed-epoch CNN refits."""

from __future__ import annotations

import copy
import hashlib

import numpy as np
import torch
from sklearn.metrics import balanced_accuracy_score

from v3_arch.models.torch_training import WeightedBinaryFocalLoss, set_all_seeds, train_torch_fixed_epochs
from spectral_v2_arch.runtime import resolve_device, batch_logits, batch_scores

from .models import SpectralCNN
from .spectral import SpectralNormalizer


def make_model(architecture: str, params: dict, seed: int) -> SpectralCNN:
    set_all_seeds(seed)
    return SpectralCNN(architecture, int(params["width"]), int(params["dense"]), float(params["dropout"]))


def normalizer_hash(normalizer: SpectralNormalizer) -> str:
    return hashlib.sha256(normalizer.mean.tobytes() + normalizer.std.tobytes()).hexdigest()


def select_epochs(architecture: str, params: dict, cfg: dict, X_train: np.ndarray,
                  y_train: np.ndarray, weights: np.ndarray, X_valid: np.ndarray,
                  y_valid: np.ndarray, trial=None) -> tuple[int, float]:
    """Select epochs on unweighted inner BA at the fixed 0.5 score threshold."""
    seed = int(cfg["seed"])
    device = resolve_device(cfg)
    model = make_model(architecture, params, seed).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=params["lr"], weight_decay=params["weight_decay"])
    loss = WeightedBinaryFocalLoss(gamma=cfg["training"]["focal_gamma"])
    scheduler_cfg = cfg["training"]["scheduler"]
    scheduler = (torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(
        optimizer, T_0=scheduler_cfg["t_0"], T_mult=scheduler_cfg["t_mult"], eta_min=scheduler_cfg["eta_min"])
        if scheduler_cfg["enabled"] else None)
    X, y, w = (torch.as_tensor(value, dtype=torch.float32) for value in (X_train, y_train, weights))
    generator = torch.Generator().manual_seed(seed)
    best, best_epoch, stale = -1.0, 1, 0
    for epoch in range(int(cfg["training"]["max_epochs"])):
        model.train()
        indices = torch.randperm(len(y), generator=generator)
        batches = list(indices.split(int(params["batch_size"])))
        for number, batch in enumerate(batches):
            optimizer.zero_grad(set_to_none=True)
            value = loss(model(X[batch].to(device)), y[batch].to(device), w[batch].to(device))
            if not torch.isfinite(value):
                raise ValueError("nonfinite training loss")
            value.backward()
            optimizer.step()
            if scheduler is not None:
                scheduler.step(epoch + number / len(batches))
        predictions = (batch_logits(model, X_valid, device, cfg['training']['inference_batch_size']) >= 0).astype(int)
        score = float(balanced_accuracy_score(y_valid, predictions))
        if trial is not None:
            trial.report(score, epoch)
        if score > best + 1e-12:
            best, best_epoch, stale = score, epoch + 1, 0
        else:
            stale += 1
        if stale >= int(cfg["training"]["patience"]):
            break
    return best_epoch, best


def refit_predict(architecture: str, params: dict, cfg: dict, X_train: np.ndarray,
                  y_train: np.ndarray, weights: np.ndarray, X_valid: np.ndarray,
                  epochs: int) -> tuple[np.ndarray, list[dict], SpectralNormalizer, int]:
    """Refit fresh preprocessing and three seeded models without outer labels."""
    normalizer = SpectralNormalizer(cfg["preprocessing"]["std_floor"]).fit(X_train)
    train, valid = normalizer.transform(X_train), normalizer.transform(X_valid)
    training_cfg = {**copy.deepcopy(cfg["training"]), **params}
    device = resolve_device(cfg)
    models, states = [], []
    for seed in cfg["ensemble"]["seeds"]:
        model = make_model(architecture, params, seed).to(device)
        fit = train_torch_fixed_epochs(model, train, y_train, weights, training_cfg, seed,
                                       device, epochs)
        model.load_state_dict(fit["state"])
        models.append(batch_scores(model, valid, device, cfg['training']['inference_batch_size']))
        states.append(fit["state"])
    parameter_count = sum(value.numel() for value in model.parameters())
    return np.stack(models), states, normalizer, parameter_count
