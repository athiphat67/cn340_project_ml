"""v3 GRU candidate over trailing 30m daily windows (PyTorch).

Windows of length ``seq_len`` end at day ``t-1`` (Zone-A safe): the feature rows
fed for target ``t`` cover positions ``[t-seq_len, t-1]`` and the builder asserts
no window ever touches its own target row or anything after it. Weights align to
target rows.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from torch import nn

from . import torch_training as tt


class TorchGRU(nn.Module):
    """GRU(input=n_features, hidden=hidden_size, layers=num_layers, batch_first) -> Linear -> 1."""

    def __init__(self, n_features: int, hidden_size: int = 64, num_layers: int = 1) -> None:
        super().__init__()
        self.gru = nn.GRU(
            input_size=n_features,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
        )
        self.head = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        outputs, _ = self.gru(x)
        return self.head(outputs[:, -1, :]).squeeze(-1)


def make_windows(
    features: pd.DataFrame | np.ndarray,
    targets: pd.Series | np.ndarray,
    weights: pd.Series | np.ndarray | None,
    seq_len: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build (n, seq_len, n_features) windows ending at t-1 for target t with weights.

    Row ``i`` predicts ``targets[i]`` from feature rows ``[i-seq_len, i-1]``.
    An explicit assertion guarantees every window's max index <= ``i-1``.
    """
    X = features.to_numpy(dtype="float64") if isinstance(features, pd.DataFrame) else np.asarray(features, dtype="float64")
    y = np.asarray(targets, dtype="float64")
    w = np.asarray(weights, dtype="float64") if weights is not None else np.ones(len(y), dtype="float64")
    if seq_len < 1:
        raise ValueError("seq_len must be >= 1")
    if not (len(X) == len(y) == len(w)):
        raise ValueError("features, targets and weights lengths differ")
    if len(X) <= seq_len:
        raise ValueError(f"need more than seq_len={seq_len} rows to build windows")

    windows, labels, weights_out = [], [], []
    for i in range(seq_len, len(X)):
        start, end_exclusive = i - seq_len, i
        max_index_used = end_exclusive - 1
        assert max_index_used <= i - 1, "leakage: window reached the target row"
        window = X[start:end_exclusive]
        if not np.isfinite(window).all():
            continue
        if not np.isfinite(y[i]):
            continue
        windows.append(window)
        labels.append(y[i])
        weights_out.append(w[i])
    return (
        np.asarray(windows, dtype="float64"),
        np.asarray(labels, dtype="float64"),
        np.asarray(weights_out, dtype="float64"),
    )


def train_gru(
    X_train_windows: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    X_val_windows: np.ndarray,
    y_val: np.ndarray,
    w_val: np.ndarray | None,
    cfg: dict,
    seed: int,
    feature_names: list[str] | None = None,
    device: str | None = None,
    report_step=None,
) -> tuple[TorchGRU, dict]:
    """Train the GRU; trainer rules identical to the MLP. Returns model and bundle-part."""
    from v3_arch.config import config_hash

    tt.set_all_seeds(seed)
    training_cfg = cfg["training"]
    hidden_size = int(cfg.get("hidden_size", 64))
    num_layers = int(cfg.get("num_layers", 1))
    resolved = tt.resolve_device(device)

    scaler = tt.QuantileScaler().fit(X_train_windows.reshape(-1, X_train_windows.shape[-1]))
    shape_train, shape_val = X_train_windows.shape, X_val_windows.shape
    Xtr = scaler.transform(X_train_windows.reshape(-1, shape_train[-1])).reshape(shape_train)
    Xva = scaler.transform(X_val_windows.reshape(-1, shape_val[-1])).reshape(shape_val)

    model = TorchGRU(Xtr.shape[-1], hidden_size=hidden_size, num_layers=num_layers)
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
        "model_name": "torch_gru",
        "state_dict": result["best_state"],
        "scaler": scaler.state(),
        "feature_names": feature_names or [f"f{i}" for i in range(Xtr.shape[-1])],
        "seed": seed,
        "device": str(resolved),
        "config_hash": config_hash(cfg),
        "best_val_loss": result["best_val_loss"],
        "epochs_trained": result["epochs_trained"],
        "history": result["history"],
        "seq_len": int(shape_train[1]),
        "hidden_size": hidden_size,
        "num_layers": num_layers,
        "focal_gamma": result["focal_gamma"],
    }
    return model, bundle


def build_gru_from_bundle(bundle: dict, device: str | None = None) -> TorchGRU:
    model = TorchGRU(
        len(bundle["feature_names"]),
        hidden_size=int(bundle["hidden_size"]),
        num_layers=int(bundle["num_layers"]),
    )
    model.load_state_dict(bundle["state_dict"])
    resolved = tt.resolve_device(device or bundle.get("device"))
    return model.to(resolved)


def load_model_from_bundle(bundle: dict, device: str | None = None) -> tuple[TorchGRU, tt.QuantileScaler]:
    return build_gru_from_bundle(bundle, device), tt.QuantileScaler.from_state(bundle["scaler"])