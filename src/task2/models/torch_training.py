"""Shared PyTorch training utilities for Task 2 ANN candidates (P4a/P4b).

Trainer rules (build guide): BCEWithLogitsLoss, AdamW(lr=1e-3, weight_decay=
1e-4), batch 64, max 200 epochs, early stop patience 20 on validation loss,
train-fold standardization stored in the bundle, full seeding, CUDA with CPU
fallback. All hyperparameters come from the config dict, never hard-coded.
"""

from __future__ import annotations

import copy
import random
from pathlib import Path

import joblib
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

BUNDLE_VERSION = 1


def set_all_seeds(seed: int) -> None:
    """Seed python, numpy and torch (CPU + all CUDA devices)."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def resolve_device(device: str | None = None) -> torch.device:
    """Pick CUDA when available unless an explicit device is requested."""
    if device is not None:
        return torch.device(device)
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


class Standardizer:
    """Mean/std scaler fitted on the training fold only."""

    def __init__(self) -> None:
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None

    def fit(self, X: np.ndarray) -> "Standardizer":
        X = np.asarray(X, dtype="float64")
        self.mean_ = X.mean(axis=0)
        std = X.std(axis=0)
        self.std_ = np.where(std == 0.0, 1.0, std)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.mean_ is None or self.std_ is None:
            raise RuntimeError("Standardizer must be fitted before transform")
        return (np.asarray(X, dtype="float64") - self.mean_) / self.std_

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        return self.fit(X).transform(X)

    def state(self) -> dict:
        return {"mean": self.mean_.tolist(), "std": self.std_.tolist()}

    @classmethod
    def from_state(cls, state: dict) -> "Standardizer":
        instance = cls()
        instance.mean_ = np.asarray(state["mean"], dtype="float64")
        instance.std_ = np.asarray(state["std"], dtype="float64")
        return instance


def _loader(X: np.ndarray, y: np.ndarray, batch_size: int, shuffle: bool, seed: int) -> DataLoader:
    generator = torch.Generator()
    generator.manual_seed(seed)
    dataset = TensorDataset(torch.tensor(X, dtype=torch.float32), torch.tensor(y, dtype=torch.float32))
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, generator=generator)


def train_torch_classifier(
    model: nn.Module,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    training_cfg: dict,
    seed: int,
    device: torch.device,
) -> dict:
    """Generic binary trainer; returns best weights plus loss history.

    When ``training_cfg["pos_weight"]`` is truthy, ``BCEWithLogitsLoss`` is
    weighted by ``N_down / N_up`` computed from the training fold so the
    minority ``Up`` class contributes proportionally more to the gradient.
    """
    set_all_seeds(seed)
    model = model.to(device)

    pos_weight_enabled = bool(training_cfg.get("pos_weight", False))
    if pos_weight_enabled:
        y_np = np.asarray(y_train, dtype="float64")
        n_down = float((y_np == 0).sum())
        n_up = float((y_np == 1).sum())
        pw_scalar = n_down / max(n_up, 1.0)
        pos_w = torch.tensor([pw_scalar], dtype=torch.float32, device=device)
        loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_w)
    else:
        pw_scalar = None
        loss_fn = nn.BCEWithLogitsLoss()

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=float(training_cfg["lr"]),
        weight_decay=float(training_cfg["weight_decay"]),
    )
    batch_size = int(training_cfg["batch_size"])
    max_epochs = int(training_cfg["max_epochs"])
    patience = int(training_cfg["patience"])

    train_loader = _loader(X_train, y_train, batch_size, shuffle=True, seed=seed)
    X_val_t = torch.tensor(np.asarray(X_val, dtype="float32"), device=device)
    y_val_t = torch.tensor(np.asarray(y_val, dtype="float32"), device=device)

    best_state: dict | None = None
    best_val_loss = float("inf")
    epochs_since_best = 0
    history: list[dict[str, float]] = []

    for epoch in range(max_epochs):
        model.train()
        train_loss_sum = 0.0
        n_batches = 0
        for X_batch, y_batch in train_loader:
            X_batch, y_batch = X_batch.to(device), y_batch.to(device)
            optimizer.zero_grad()
            logits = model(X_batch)
            loss = loss_fn(logits, y_batch)
            loss.backward()
            optimizer.step()
            train_loss_sum += float(loss.item())
            n_batches += 1
        model.eval()
        with torch.no_grad():
            val_loss = float(loss_fn(model(X_val_t), y_val_t).item())
        history.append({"epoch": epoch + 1, "train_loss": train_loss_sum / max(n_batches, 1), "val_loss": val_loss})
        if val_loss < best_val_loss - 1e-9:
            best_val_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())
            epochs_since_best = 0
        else:
            epochs_since_best += 1
            if epochs_since_best >= patience:
                break

    if best_state is not None:
        model.load_state_dict(best_state)
    else:
        best_state = copy.deepcopy(model.state_dict())

    cpu_state = {k: v.detach().to("cpu") for k, v in best_state.items()}
    return {
        "best_state": cpu_state,
        "best_val_loss": best_val_loss,
        "epochs_trained": len(history),
        "history": history,
        "pos_weight": pw_scalar,
    }


def predict_logits(model: nn.Module, X: np.ndarray, device: torch.device) -> np.ndarray:
    """Logits for already-scaled features, evaluated in inference mode."""
    model.eval()
    with torch.no_grad():
        tensor = torch.tensor(np.asarray(X, dtype="float32"), device=device)
        return model(tensor).detach().cpu().numpy()


def predict_proba_up(model: nn.Module, X_scaled: np.ndarray, device: torch.device) -> np.ndarray:
    """P(Up) via sigmoid of logits."""
    logits = predict_logits(model, X_scaled, device)
    return 1.0 / (1.0 + np.exp(-logits))


def save_bundle(bundle: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"bundle_version": BUNDLE_VERSION, **bundle}, path)
    return path


def load_bundle(path: str | Path) -> dict:
    return joblib.load(path)
