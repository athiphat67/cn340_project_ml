"""Shared PyTorch utilities for the v3 architecture.

Trainer rules: weighted binary focal loss (gamma configurable), AdamW, cosine
annealing with warm restarts, early stopping on validation loss, train-fold-only
QuantileTransformer scaling stored in the bundle, full seeding, CUDA/CPU. All
hyperparameters come from the config dict. Bundles can hold N model state dicts
(one per ensemble seed) sharing a single scaler.
"""

from __future__ import annotations

import copy
import math
import random
from pathlib import Path

import joblib
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

BUNDLE_VERSION = 3


def set_all_seeds(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def resolve_device(device: str | None = None) -> torch.device:
    if device is not None:
        return torch.device(device)
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


class QuantileScaler:
    """QuantileTransformer(normal) fitted on the training fold only."""

    def __init__(self, n_quantiles: int = 1000) -> None:
        from sklearn.preprocessing import QuantileTransformer

        self.transformer = QuantileTransformer(
            n_quantiles=n_quantiles, output_distribution="normal", random_state=0
        )

    def fit(self, X: np.ndarray) -> "QuantileScaler":
        self.transformer.fit(np.asarray(X, dtype="float64"))
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype="float64")
        if X.shape[1] != self.transformer.n_features_in_:
            raise ValueError(
                f"scaler expected {self.transformer.n_features_in_} features, got {X.shape[1]}"
            )
        return self.transformer.transform(X)

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        return self.fit(X).transform(X)

    def state(self) -> dict:
        # Serialize the fitted transformer (complex sklearn state) so predictions
        # reproduce exactly without refitting.
        import io

        buf = io.BytesIO()
        joblib.dump(self.transformer, buf)
        return {"n_quantiles": self.transformer.n_quantiles, "transformer": buf.getvalue()}

    @classmethod
    def from_state(cls, state: dict) -> "QuantileScaler":
        import io

        obj = cls(n_quantiles=int(state["n_quantiles"]))
        if "transformer" in state:
            obj.transformer = joblib.load(io.BytesIO(state["transformer"]))
        return obj


class WeightedBinaryFocalLoss(nn.Module):
    """Focal loss over BCE logits with per-sample weights.

    loss = mean( (1 - p_t)**gamma * BCEWithLogits(x, y) * w ), where p_t is the
    probability of the true class. Reduces to weighted BCE when gamma == 0.
    """

    def __init__(self, gamma: float = 2.0, reduction: str = "mean") -> None:
        super().__init__()
        self.gamma = float(gamma)
        self.reduction = reduction

    def forward(
        self, logits: torch.Tensor, targets: torch.Tensor, weights: torch.Tensor | None = None
    ) -> torch.Tensor:
        bce = nn.functional.binary_cross_entropy_with_logits(logits, targets, reduction="none")
        p = torch.sigmoid(logits)
        p_t = p * targets + (1.0 - p) * (1.0 - targets)
        focal = (1.0 - p_t) ** self.gamma * bce
        if weights is not None:
            focal = focal * weights
        if self.reduction == "mean":
            return focal.mean()
        if self.reduction == "sum":
            return focal.sum()
        return focal


def _loader(
    X: np.ndarray,
    y: np.ndarray,
    w: np.ndarray | None,
    batch_size: int,
    shuffle: bool,
    seed: int,
) -> DataLoader:
    generator = torch.Generator()
    generator.manual_seed(seed)
    tensors = [
        torch.tensor(X, dtype=torch.float32),
        torch.tensor(np.asarray(y, dtype="float32")),
    ]
    if w is not None:
        tensors.append(torch.tensor(np.asarray(w, dtype="float32")))
    dataset = TensorDataset(*tensors)
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, generator=generator)


def train_torch_classifier(
    model: nn.Module,
    X_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    X_val: np.ndarray,
    y_val: np.ndarray,
    w_val: np.ndarray | None,
    training_cfg: dict,
    seed: int,
    device: torch.device,
    report_step=None,
) -> dict:
    """Generic binary trainer with weighted focal loss + cosine annealing.

    Returns best weights, history, epochs trained, gamma, scheduler params.
    ``report_step(epoch_idx, val_loss)`` is an optional HPO hook: call it each
    epoch to feed a pruner; raising there aborts training (trial pruned).
    """
    set_all_seeds(seed)
    model = model.to(device)

    gamma = float(training_cfg.get("focal_gamma", 0.0))
    loss_fn = WeightedBinaryFocalLoss(gamma=gamma).to(device)

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=float(training_cfg["lr"]),
        weight_decay=float(training_cfg["weight_decay"]),
    )
    sched_cfg = training_cfg.get("scheduler", {})
    scheduler = None
    if sched_cfg.get("enabled", True):
        scheduler = torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(
            optimizer,
            T_0=int(sched_cfg.get("t_0", 10)),
            T_mult=int(sched_cfg.get("t_mult", 2)),
            eta_min=float(sched_cfg.get("eta_min", 0.0)),
        )

    batch_size = int(training_cfg["batch_size"])
    max_epochs = int(training_cfg["max_epochs"])
    patience = int(training_cfg["patience"])

    train_loader = _loader(X_train, y_train, w_train, batch_size, shuffle=True, seed=seed)
    X_val_t = torch.tensor(np.asarray(X_val, dtype="float32"), device=device)
    y_val_t = torch.tensor(np.asarray(y_val, dtype="float32"), device=device)
    w_val_t = torch.tensor(np.asarray(w_val, dtype="float32"), device=device) if w_val is not None else None

    best_state: dict | None = None
    best_val_loss = float("inf")
    best_epoch = 1
    epochs_since_best = 0
    history: list[dict[str, float]] = []

    for epoch in range(max_epochs):
        model.train()
        train_loss_sum = 0.0
        n_batches = 0
        for batch in train_loader:
            X_batch, y_batch = batch[0].to(device), batch[1].to(device)
            w_batch = batch[2].to(device) if len(batch) > 2 else None
            optimizer.zero_grad()
            logits = model(X_batch)
            loss = loss_fn(logits, y_batch, w_batch)
            loss.backward()
            optimizer.step()
            if scheduler is not None:
                scheduler.step(epoch + n_batches / max(len(train_loader), 1))
            train_loss_sum += float(loss.item())
            n_batches += 1
        model.eval()
        with torch.no_grad():
            val_loss = float(loss_fn(model(X_val_t), y_val_t, w_val_t).item())
        history.append({"epoch": epoch + 1, "train_loss": train_loss_sum / max(n_batches, 1), "val_loss": val_loss})
        if report_step is not None:
            report_step(epoch, val_loss)
        if val_loss < best_val_loss - 1e-9:
            best_val_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())
            best_epoch = epoch + 1
            epochs_since_best = 0
        else:
            epochs_since_best += 1
            if epochs_since_best >= patience:
                break

    if best_state is None:
        best_state = copy.deepcopy(model.state_dict())
    cpu_state = {k: v.detach().to("cpu") for k, v in best_state.items()}
    return {
        "best_state": cpu_state,
        "best_val_loss": best_val_loss,
        "epochs_trained": len(history),
        "best_epoch": best_epoch,
        "history": history,
        "focal_gamma": gamma,
        "scheduler_enabled": sched_cfg.get("enabled", True),
    }


def train_torch_fixed_epochs(
    model: nn.Module,
    X_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    training_cfg: dict,
    seed: int,
    device: torch.device,
    epochs: int,
) -> dict:
    """Fit fresh model state for an inner-selected fixed epoch count."""
    if epochs < 1:
        raise ValueError("epochs must be at least one")
    set_all_seeds(seed)
    model = model.to(device)
    gamma = float(training_cfg.get("focal_gamma", 0.0))
    loss_fn = WeightedBinaryFocalLoss(gamma=gamma).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=float(training_cfg["lr"]),
        weight_decay=float(training_cfg["weight_decay"]),
    )
    sched_cfg = training_cfg.get("scheduler", {})
    scheduler = None
    if sched_cfg.get("enabled", True):
        scheduler = torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(
            optimizer,
            T_0=int(sched_cfg.get("t_0", 10)),
            T_mult=int(sched_cfg.get("t_mult", 2)),
            eta_min=float(sched_cfg.get("eta_min", 0.0)),
        )
    loader = _loader(
        X_train, y_train, w_train, int(training_cfg["batch_size"]),
        shuffle=True, seed=seed,
    )
    history = []
    for epoch in range(int(epochs)):
        model.train()
        total = 0.0
        batches = 0
        for batch in loader:
            X_batch, y_batch = batch[0].to(device), batch[1].to(device)
            w_batch = batch[2].to(device) if len(batch) > 2 else None
            optimizer.zero_grad()
            loss = loss_fn(model(X_batch), y_batch, w_batch)
            loss.backward()
            optimizer.step()
            if scheduler is not None:
                scheduler.step(epoch + batches / max(len(loader), 1))
            total += float(loss.item())
            batches += 1
        history.append({"epoch": epoch + 1, "train_loss": total / max(batches, 1)})
    state = {key: value.detach().to("cpu") for key, value in model.state_dict().items()}
    return {
        "state": state,
        "epochs_trained": int(epochs),
        "history": history,
        "focal_gamma": gamma,
        "scheduler_enabled": sched_cfg.get("enabled", True),
    }


def predict_logits(model: nn.Module, X: np.ndarray, device: torch.device) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        tensor = torch.tensor(np.asarray(X, dtype="float32"), device=device)
        out = model(tensor).detach().cpu().numpy()
        return out.squeeze(-1) if out.ndim > 1 and out.shape[-1] == 1 else out


def predict_proba_up(model: nn.Module, X_scaled: np.ndarray, device: torch.device) -> np.ndarray:
    logits = predict_logits(model, X_scaled, device)
    return 1.0 / (1.0 + np.exp(-logits))


def ensemble_proba(models: list[nn.Module], X_scaled: np.ndarray, device: torch.device) -> np.ndarray:
    """Average raw sigmoid probabilities across ensemble members."""
    probs = np.stack([predict_proba_up(m, X_scaled, device) for m in models], axis=0)
    return probs.mean(axis=0)


def save_bundle(bundle: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"bundle_version": BUNDLE_VERSION, **bundle}, path)
    return path


def load_bundle(path: str | Path) -> dict:
    return joblib.load(path)


def last_quarter_metric(history: list[dict], key: str = "val_loss") -> float:
    """Mean of the last quarter of ``history``; 0.0 when empty."""
    if not history:
        return 0.0
    k = max(1, len(history) // 4)
    tail = [row[key] for row in history[-k:]]
    return float(np.mean(tail))
