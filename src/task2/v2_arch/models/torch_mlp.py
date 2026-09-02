"""P4a — flat ANN candidate: MLP on engineered daily features (PyTorch)."""

from __future__ import annotations

import numpy as np
import torch
from torch import nn

from v2_arch.config import config_hash
from v2_arch.models import torch_training as tt


class TorchMLP(nn.Module):
    """Linear(in,64) -> ReLU -> Dropout(0.2) -> Linear(64,32) -> ReLU -> Linear(32,1)."""

    def __init__(self, n_features: int, dropout: float = 0.2) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(n_features, 64),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Linear(32, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


def train_mlp(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    cfg: dict,
    seed: int,
    feature_names: list[str] | None = None,
    device: str | None = None,
) -> tuple[TorchMLP, dict]:
    """Train the MLP with train-fold standardization; returns model and bundle.

    The bundle stores scaler params, seed, device and a config hash so any run
    can be reproduced from its artifacts alone.
    """
    training_cfg = cfg["training"]
    dropout = float(cfg.get("dropout", 0.2))
    resolved = tt.resolve_device(device)
    tt.set_all_seeds(seed)

    scaler = tt.Standardizer().fit(np.asarray(X_train, dtype="float64"))
    Xtr = scaler.transform(X_train)
    Xva = scaler.transform(X_val)

    n_features = Xtr.shape[1]
    model = TorchMLP(n_features, dropout=dropout)
    result = tt.train_torch_classifier(
        model, Xtr.astype("float32"), np.asarray(y_train, dtype="float32"),
        Xva.astype("float32"), np.asarray(y_val, dtype="float32"),
        training_cfg, seed, resolved,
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
        "history": result["history"],
        "n_features": n_features,
        "dropout": dropout,
        "pos_weight": result.get("pos_weight"),
    }
    return model, bundle


def load_model_from_bundle(bundle: dict, device: str | None = None) -> tuple[TorchMLP, tt.Standardizer]:
    model = TorchMLP(int(bundle["n_features"]), dropout=float(bundle["dropout"]))
    model.load_state_dict(bundle["state_dict"])
    resolved = tt.resolve_device(device or bundle.get("device"))
    return model.to(resolved), tt.Standardizer.from_state(bundle["scaler"])
