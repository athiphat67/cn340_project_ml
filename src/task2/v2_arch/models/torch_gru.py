"""P4b — sequence ANN candidate: GRU over trailing daily windows (PyTorch).

Windows of length ``seq_len`` end at day ``t-1`` (Zone-A safe): the feature
rows fed for target ``t`` cover positions ``[t-seq_len, t-1]`` and the builder
asserts that no window ever touches its own target row or anything after it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from torch import nn

from v2_arch.config import config_hash
from v2_arch.models import torch_training as tt


class GRUClassifier(nn.Module):
    """GRU(input=n_features, hidden=64, layers=1, batch_first=True) -> Linear(64,1)."""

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
        last_hidden = outputs[:, -1, :]
        return self.head(last_hidden).squeeze(-1)


def make_windows(
    features: pd.DataFrame | np.ndarray,
    targets: pd.Series | np.ndarray,
    seq_len: int,
    symbols: pd.Series | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Build (n_samples, seq_len, n_features) windows ending at t-1 for target t.

    Row ``i`` of the output predicts ``targets[i]`` from rows ``[i-seq_len, i-1]``.
    The assertion ``max window index <= i-1`` is enforced explicitly so any
    future refactor that lets a window see row ``i`` fails loudly.
    """
    X = features if isinstance(features, np.ndarray) else features.to_numpy(dtype="float64")
    y = targets.to_numpy(dtype="float64") if isinstance(targets, (pd.Series, pd.DataFrame)) else np.asarray(targets, dtype="float64")
    if symbols is not None and pd.Series(symbols).nunique() > 1:
        raise ValueError("make_windows expects a single symbol; split the frame first")
    if seq_len < 1:
        raise ValueError("seq_len must be >= 1")
    if len(X) != len(y):
        raise ValueError("features and targets lengths differ")
    if len(X) <= seq_len:
        raise ValueError(f"need more than seq_len={seq_len} rows to build windows")

    windows = []
    labels = []
    for i in range(seq_len, len(X)):
        start, end_exclusive = i - seq_len, i
        assert start >= 0, "window starts before data begins"
        max_index_used = end_exclusive - 1
        assert max_index_used <= i - 1, "leakage: window reached the target row"
        window = X[start:end_exclusive]
        if not np.isfinite(window).all():
            continue
        if not np.isfinite(y[i]):
            continue
        windows.append(window)
        labels.append(y[i])
    return np.asarray(windows, dtype="float64"), np.asarray(labels, dtype="float64")


def train_gru(
    X_train_windows: np.ndarray,
    y_train: np.ndarray,
    X_val_windows: np.ndarray,
    y_val: np.ndarray,
    cfg: dict,
    seed: int,
    feature_names: list[str] | None = None,
    device: str | None = None,
) -> tuple[GRUClassifier, dict]:
    """Train the GRU; trainer rules identical to P4a. Returns model and bundle."""
    training_cfg = cfg["training"]
    hidden_size = int(cfg.get("hidden_size", 64))
    num_layers = int(cfg.get("num_layers", 1))
    resolved = tt.resolve_device(device)
    tt.set_all_seeds(seed)

    scaler = tt.Standardizer().fit(X_train_windows.reshape(-1, X_train_windows.shape[-1]))
    shape_train = X_train_windows.shape
    shape_val = X_val_windows.shape
    Xtr = scaler.transform(X_train_windows.reshape(-1, shape_train[-1])).reshape(shape_train)
    Xva = scaler.transform(X_val_windows.reshape(-1, shape_val[-1])).reshape(shape_val)

    model = GRUClassifier(Xtr.shape[-1], hidden_size=hidden_size, num_layers=num_layers)
    result = tt.train_torch_classifier(
        model, Xtr.astype("float32"), np.asarray(y_train, dtype="float32"),
        Xva.astype("float32"), np.asarray(y_val, dtype="float32"),
        training_cfg, seed, resolved,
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
        "pos_weight": result.get("pos_weight"),
    }
    return model, bundle


def load_model_from_bundle(bundle: dict, device: str | None = None) -> tuple[GRUClassifier, tt.Standardizer]:
    model = GRUClassifier(len(bundle["feature_names"]), hidden_size=int(bundle["hidden_size"]), num_layers=int(bundle["num_layers"]))
    model.load_state_dict(bundle["state_dict"])
    resolved = tt.resolve_device(device or bundle.get("device"))
    return model.to(resolved), tt.Standardizer.from_state(bundle["scaler"])
