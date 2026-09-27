"""Registered M4 candidate procedures for Task 3 v5.2.

Every candidate exposes the same contract: it receives training and validation
inputs that the runner has already scaled with training-only statistics, and it
returns a prediction in raw `T3_LOG_RETURN` space. The runner owns the price
inverse, so no candidate ever sees a price or a validation label.
"""

from __future__ import annotations

from typing import Any

import os

# This assignment is load-bearing and must run before any OpenMP-linked import
# below. torch, xgboost, lightgbm and catboost each ship their own libomp, so a
# process holding more than one of them either segfaults inside a booster fit or
# deadlocks inside a torch kernel (BCEWithLogitsLoss is the one this pipeline
# hits). Pinning one OpenMP thread is also what the M4 plan asks for, so this is
# the declared single-thread setting doing double duty, not a workaround bolted
# on top of it. KMP_DUPLICATE_LIB_OK does not fix the deadlock and is not used.
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np
from catboost import CatBoostRegressor
from lightgbm import LGBMRegressor
from xgboost import XGBRegressor

import torch
from torch import nn
from torch.nn import functional as F

TRACK_A = (
    "A01_RIDGE",
    "A02_DT",
    "A03_ET",
    "A04_RF",
    "A05_XGB",
    "A06_LGBM",
    "A07_CAT",
    "A08_ANN1",
    "A09_ANN2",
    "A10_HURDLE",
)
TRACK_B = ("B01_FLAT_MLP", "B02_GRU", "B03_TCN")

# Candidates that take raw (unscaled) feature values; every other candidate is
# fitted on the standardized matrix.
RAW_FEATURE_CANDIDATES = ("A02_DT", "A03_ET", "A04_RF", "A05_XGB", "A06_LGBM", "A07_CAT")


class Scaler:
    """Mean/population-SD standardizer fitted only from permitted training rows."""

    def __init__(self, train: np.ndarray):
        values = np.asarray(train, dtype=np.float64)
        self.mean = values.mean(axis=0)
        self.scale = values.std(axis=0, ddof=0)
        if np.any(self.scale == 0.0):
            raise ValueError("zero standard deviation in a training column")

    def apply(self, values: np.ndarray) -> np.ndarray:
        return (np.asarray(values, dtype=np.float64) - self.mean) / self.scale

    def undo(self, values: np.ndarray) -> np.ndarray:
        return np.asarray(values, dtype=np.float64) * self.scale + self.mean

    def stats(self) -> dict[str, Any]:
        return {"mean": np.atleast_1d(self.mean).tolist(), "scale": np.atleast_1d(self.scale).tolist()}


def _mlp(widths: tuple[int, ...]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for index in range(len(widths) - 1):
        layers.append(nn.Linear(widths[index], widths[index + 1]))
        if index < len(widths) - 2:
            layers.append(nn.ReLU())
    return nn.Sequential(*layers)


class _GRUHead(nn.Module):
    def __init__(self, features: int, hidden: int):
        super().__init__()
        self.gru = nn.GRU(features, hidden, num_layers=1, batch_first=True, bidirectional=False)
        self.head = nn.Linear(hidden, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        output, _ = self.gru(x)  # zero initial state, reset for every batch and fold
        return self.head(output[:, -1, :])


class _CausalBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int, *, dilation: int, kernel: int):
        super().__init__()
        self.pad = (kernel - 1) * dilation
        self.first = nn.Conv1d(in_channels, out_channels, kernel, dilation=dilation)
        self.second = nn.Conv1d(out_channels, out_channels, kernel, dilation=dilation)
        self.project = nn.Conv1d(in_channels, out_channels, 1) if in_channels != out_channels else None

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        hidden = F.relu(self.first(F.pad(x, (self.pad, 0))))
        hidden = F.relu(self.second(F.pad(hidden, (self.pad, 0))))
        residual = x if self.project is None else self.project(x)
        return hidden + residual


class _TCNHead(nn.Module):
    def __init__(self, features: int, channels: int, dilations: tuple[int, ...], kernel: int):
        super().__init__()
        sizes = [features] + [channels] * len(dilations)
        self.blocks = nn.ModuleList(
            _CausalBlock(sizes[index], sizes[index + 1], dilation=dilation, kernel=kernel)
            for index, dilation in enumerate(dilations)
        )
        self.head = nn.Linear(channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        hidden = x.transpose(1, 2)  # (batch, channel, time)
        for block in self.blocks:
            hidden = block(hidden)
        return self.head(hidden[:, :, -1])


def parameter_count(module: nn.Module) -> int:
    return int(sum(parameter.numel() for parameter in module.parameters()))


def _train(
    module: nn.Module,
    x: np.ndarray,
    y: np.ndarray,
    *,
    seed: int,
    settings: dict[str, Any],
    loss_name: str,
) -> dict[str, Any]:
    """One shared fixed-budget training loop: chronological batches, no early stopping."""
    torch.manual_seed(seed)
    for layer in module.modules():  # re-initialise under the fold seed, no warm starts
        if hasattr(layer, "reset_parameters"):
            layer.reset_parameters()
    features = torch.tensor(np.asarray(x, dtype=np.float32))
    target = torch.tensor(np.asarray(y, dtype=np.float32)).reshape(-1, 1)
    optimizer = torch.optim.AdamW(
        module.parameters(),
        lr=settings["learning_rate"],
        weight_decay=settings["weight_decay"],
        betas=tuple(settings["betas"]),
        eps=settings["eps"],
    )
    criterion = nn.BCEWithLogitsLoss() if loss_name == "bce_with_logits" else nn.MSELoss()
    batch = int(settings["batch_size"])
    trace: list[float] = []
    module.train()
    for _ in range(int(settings["epochs"])):
        total, seen = 0.0, 0
        for start in range(0, len(features), batch):  # chronological, shuffle=false
            chunk = features[start : start + batch]  # final partial batch is kept
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(module(chunk), target[start : start + batch])
            loss.backward()
            norm = nn.utils.clip_grad_norm_(module.parameters(), settings["gradient_clip"])
            optimizer.step()
            total += float(loss.item()) * len(chunk)
            seen += len(chunk)
        trace.append(total / max(seen, 1))
    if not np.isfinite(trace[-1]):
        raise FloatingPointError("non-finite training loss")
    module.eval()
    return {
        "epochs": int(settings["epochs"]),
        "first_epoch_loss": float(trace[0]),
        "final_epoch_loss": float(trace[-1]),
        "final_gradient_norm": float(norm),
        "parameters": parameter_count(module),
        "training_rows": int(len(features)),
        "budget_limited": bool(trace[-1] < trace[-2]) if len(trace) > 1 else True,
    }


def _predict(module: nn.Module, x: np.ndarray) -> np.ndarray:
    with torch.no_grad():
        return module(torch.tensor(np.asarray(x, dtype=np.float32))).reshape(-1).numpy().astype(np.float64)


def _estimator(name: str, seed: int, settings: dict[str, Any]):
    parameters = settings["candidates"][name]["parameters"]
    if name == "A01_RIDGE":
        from sklearn.linear_model import Ridge

        return Ridge(**parameters)
    if name == "A02_DT":
        from sklearn.tree import DecisionTreeRegressor

        return DecisionTreeRegressor(random_state=seed, **parameters)
    if name == "A03_ET":
        from sklearn.ensemble import ExtraTreesRegressor

        return ExtraTreesRegressor(random_state=seed, n_jobs=1, **parameters)
    if name == "A04_RF":
        from sklearn.ensemble import RandomForestRegressor

        return RandomForestRegressor(random_state=seed, n_jobs=1, **parameters)
    if name == "A05_XGB":
        return XGBRegressor(random_state=seed, n_jobs=1, **parameters)
    if name == "A06_LGBM":
        return LGBMRegressor(random_state=seed, n_jobs=1, **parameters)
    if name == "A07_CAT":
        return CatBoostRegressor(random_seed=seed, thread_count=1, **parameters)
    raise ValueError(f"{name} is not a fitted scikit-learn style candidate")


def fit_predict_track_a(
    name: str,
    *,
    x_train: np.ndarray,
    x_valid: np.ndarray,
    y_train: np.ndarray,
    z_train: np.ndarray,
    seed: int,
    settings: dict[str, Any],
) -> tuple[np.ndarray, dict[str, Any]]:
    """Return validation predictions in raw log-return space plus fit evidence.

    `x_*` are the raw 11-column matrices; scaling is applied here from training
    rows only. `y_train` is the raw training log return, `z_train` the raw
    zero/non-zero move label used by the Hurdle procedure only.
    """
    y_scaler = Scaler(y_train.reshape(-1, 1))
    y_train_std = y_scaler.apply(y_train.reshape(-1, 1)).reshape(-1)
    if name in RAW_FEATURE_CANDIDATES:
        train_matrix, valid_matrix, x_stats = x_train, x_valid, None
    else:
        x_scaler = Scaler(x_train)
        train_matrix, valid_matrix = x_scaler.apply(x_train), x_scaler.apply(x_valid)
        x_stats = x_scaler.stats()
    evidence: dict[str, Any] = {"x_scaler": x_stats, "y_scaler": y_scaler.stats(), "fits": 1}

    if name == "A10_HURDLE":
        moving = int(z_train.sum())
        classes = int(len(np.unique(z_train)))
        evidence |= {"moving_training_rows": moving, "distinct_classes": classes, "fits": 2}
        if classes < 2 or moving < settings["hurdle"]["minimum_moving_training_rows"]:
            evidence["eligible"] = False
            raise SupportFailure(name, evidence)
        evidence["eligible"] = True
        width = settings["candidates"][name]["hidden_width"]
        classifier = _mlp((train_matrix.shape[1], width, 1))
        evidence["classifier"] = _train(
            classifier,
            train_matrix,
            z_train.astype(np.float64),
            seed=seed,
            settings=settings["neural"],
            loss_name="bce_with_logits",
        )
        regressor = _mlp((train_matrix.shape[1], width, 1))
        evidence["regressor"] = _train(
            regressor,
            train_matrix[z_train.astype(bool)],
            y_train_std[z_train.astype(bool)],
            seed=seed + settings["hurdle"]["regressor_seed_offset"],
            settings=settings["neural"],
            loss_name="mse",
        )
        probability = 1.0 / (1.0 + np.exp(-_predict(classifier, valid_matrix)))
        magnitude = y_scaler.undo(_predict(regressor, valid_matrix).reshape(-1, 1)).reshape(-1)
        evidence["mean_move_probability"] = float(probability.mean())
        return probability * magnitude, evidence

    if name in ("A08_ANN1", "A09_ANN2"):
        widths = (train_matrix.shape[1], *settings["candidates"][name]["hidden_widths"], 1)
        network = _mlp(widths)
        evidence["training"] = _train(
            network, train_matrix, y_train_std, seed=seed, settings=settings["neural"], loss_name="mse"
        )
        standardized = _predict(network, valid_matrix)
    else:
        estimator = _estimator(name, seed, settings)
        estimator.fit(train_matrix, y_train_std)
        evidence["training"] = {"training_rows": int(len(train_matrix))}
        standardized = np.asarray(estimator.predict(valid_matrix), dtype=np.float64)
    return y_scaler.undo(standardized.reshape(-1, 1)).reshape(-1), evidence


def fit_predict_track_b(
    name: str,
    *,
    windows_train: np.ndarray,
    windows_valid: np.ndarray,
    y_train: np.ndarray,
    seed: int,
    settings: dict[str, Any],
) -> tuple[np.ndarray, dict[str, Any]]:
    """Sequence candidates. `windows_*` are already-scaled (n, timesteps, features)."""
    y_scaler = Scaler(y_train.reshape(-1, 1))
    y_train_std = y_scaler.apply(y_train.reshape(-1, 1)).reshape(-1)
    parameters = settings["candidates"][name]["parameters"]
    timesteps, features = windows_train.shape[1], windows_train.shape[2]
    if name == "B01_FLAT_MLP":
        network = _mlp((timesteps * features, parameters["hidden_width"], 1))
        train_input = windows_train.reshape(len(windows_train), -1)
        valid_input = windows_valid.reshape(len(windows_valid), -1)
    elif name == "B02_GRU":
        network = _GRUHead(features, parameters["hidden_size"])
        train_input, valid_input = windows_train, windows_valid
    elif name == "B03_TCN":
        network = _TCNHead(
            features,
            parameters["channels"],
            tuple(parameters["dilations"]),
            parameters["kernel_size"],
        )
        train_input, valid_input = windows_train, windows_valid
    else:
        raise ValueError(f"{name} is not a registered Track B candidate")
    evidence: dict[str, Any] = {"y_scaler": y_scaler.stats(), "fits": 1}
    evidence["training"] = _train(
        network, train_input, y_train_std, seed=seed, settings=settings["neural"], loss_name="mse"
    )
    standardized = _predict(network, valid_input)
    return y_scaler.undo(standardized.reshape(-1, 1)).reshape(-1), evidence


class SupportFailure(RuntimeError):
    """A procedure is ineligible in a fold because its predeclared support rule failed."""

    def __init__(self, name: str, evidence: dict[str, Any]):
        super().__init__(f"{name} failed its predeclared support preflight")
        self.evidence = evidence


def receptive_field(dilations: tuple[int, ...], kernel: int, convolutions_per_block: int) -> int:
    return 1 + sum(convolutions_per_block * (kernel - 1) * dilation for dilation in dilations)
