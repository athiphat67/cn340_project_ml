"""v3 MLP candidate on engineered 30m daily features (PyTorch)."""

from __future__ import annotations

import numpy as np
import torch
from torch import nn

from . import torch_training as tt


class TorchMLP(nn.Module):
    """Linear(in, units) -> ReLU -> Dropout -> Linear(units, units//2) -> ReLU -> Linear(units//2, 1)."""

    def __init__(self, n_features: int, units: int = 64, dropout: float = 0.2) -> None:
        super().__init__()
        mid = max(1, units // 2)
        self.net = nn.Sequential(
            nn.Linear(n_features, units),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(units, mid),
            nn.ReLU(),
            nn.Linear(mid, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


def train_mlp(
    X_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    X_val: np.ndarray,
    y_val: np.ndarray,
    w_val: np.ndarray | None,
    cfg: dict,
    seed: int,
    feature_names: list[str] | None = None,
    device: str | None = None,
    report_step=None,
) -> tuple[TorchMLP, dict]:
    """Train the MLP; returns (model, bundle-part). Scaling lives in the bundle."""
    from v3_arch.config import config_hash

    tt.set_all_seeds(seed)
    training_cfg = cfg["training"]
    units = int(cfg.get("hidden_units", 64))
    dropout = float(cfg.get("dropout", 0.2))
    resolved = tt.resolve_device(device)

    scaler = tt.QuantileScaler().fit(np.asarray(X_train, dtype="float64"))
    Xtr = scaler.transform(np.asarray(X_train, dtype="float64"))
    Xva = scaler.transform(np.asarray(X_val, dtype="float64"))

    n_features = Xtr.shape[1]
    model = TorchMLP(n_features, units=units, dropout=dropout)
    result = tt.train_torch_classifier(
        model,
        Xtr.astype("float32"), np.asarray(y_train, dtype="float32"),
        None if w_train is None else np.asarray(w_train, dtype="float32"),
        Xva.astype("float32"), np.asarray(y_val, dtype="float32"),
        None if w_val is None else np.asarray(w_val, dtype="float32"),
        training_cfg, seed, resolved, report_step=report_step,
    )
    model.load_state_dict({k: v.to(resolved) for k, v in result["best_state"].items()})

    bundle = {
        "model_name": "torch_mlp",
        "state_dict": result["best_state"],
        "scaler": scaler.state(),
        "feature_names": feature_names or [f"f{i}" for i in range(n_features)],
        "seed": seed,
        "device": str(resolved),
        "config_hash": config_hash(cfg),
        "best_val_loss": result["best_val_loss"],
        "epochs_trained": result["epochs_trained"],
        "best_epoch": result["best_epoch"],
        "history": result["history"],
        "n_features": n_features,
        "dropout": dropout,
        "hidden_units": units,
        "focal_gamma": result["focal_gamma"],
    }
    return model, bundle


def train_mlp_fixed_epochs(
    X_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    cfg: dict,
    seed: int,
    epochs: int,
    feature_names: list[str] | None = None,
    device: str | None = None,
) -> tuple[TorchMLP, dict]:
    """Refit a fresh MLP on all supplied rows for a selected epoch count."""
    from v3_arch.config import config_hash

    tt.set_all_seeds(seed)
    training_cfg = cfg["training"]
    units = int(cfg.get("hidden_units", 64))
    dropout = float(cfg.get("dropout", 0.2))
    resolved = tt.resolve_device(device)
    scaler = tt.QuantileScaler().fit(np.asarray(X_train, dtype="float64"))
    Xtr = scaler.transform(np.asarray(X_train, dtype="float64"))
    model = TorchMLP(Xtr.shape[1], units=units, dropout=dropout)
    result = tt.train_torch_fixed_epochs(
        model, Xtr.astype("float32"), np.asarray(y_train, dtype="float32"),
        None if w_train is None else np.asarray(w_train, dtype="float32"),
        training_cfg, seed, resolved, epochs,
    )
    model.load_state_dict({key: value.to(resolved) for key, value in result["state"].items()})
    bundle = {
        "model_name": "torch_mlp",
        "state_dict": result["state"],
        "scaler": scaler.state(),
        "feature_names": feature_names or [f"f{i}" for i in range(Xtr.shape[1])],
        "seed": seed,
        "device": str(resolved),
        "config_hash": config_hash(cfg),
        "epochs_trained": int(epochs),
        "history": result["history"],
        "n_features": int(Xtr.shape[1]),
        "dropout": dropout,
        "hidden_units": units,
        "focal_gamma": result["focal_gamma"],
    }
    return model, bundle


def build_mlp_from_bundle(bundle: dict, device: str | None = None) -> TorchMLP:
    model = TorchMLP(
        int(bundle["n_features"]),
        units=int(bundle.get("hidden_units", 64)),
        dropout=float(bundle.get("dropout", 0.2)),
    )
    model.load_state_dict(bundle["state_dict"])
    resolved = tt.resolve_device(device or bundle.get("device"))
    return model.to(resolved)


def load_model_from_bundle(bundle: dict, device: str | None = None) -> tuple[TorchMLP, tt.QuantileScaler]:
    return build_mlp_from_bundle(bundle, device), tt.QuantileScaler.from_state(bundle["scaler"])
