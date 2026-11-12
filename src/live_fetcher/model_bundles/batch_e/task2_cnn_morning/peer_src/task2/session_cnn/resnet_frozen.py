"""Frozen ResNet inference methods from c9056c4; runtime timing uses the central snapshot."""
from __future__ import annotations
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch import nn
from torchvision.models import ResNet18_Weights, ResNet50_Weights, resnet18, resnet50
from ..build_session_stft import MINUTE, TIMEZONE, Settings, stft_coefficients
ARCHITECTURES = {"resnet18": (resnet18, ResNet18_Weights), "resnet50": (resnet50, ResNet50_Weights)}
INPUTS = ("close_to_close", "same_bar")
def digest(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class ResNetTransfer(nn.Module):
    """Keep the ImageNet stem filters, retain the M1 grid, and fit the final residual block."""

    def __init__(self, architecture: str, pretrained: bool = True, weights: str = "IMAGENET1K_V1") -> None:
        super().__init__()
        builder, weight_enum = ARCHITECTURES[architecture]
        backbone = builder(weights=weight_enum[weights] if pretrained else None)
        backbone.conv1.stride = (1, 1)
        self.prefix = nn.Sequential(backbone.conv1, backbone.bn1, backbone.relu,
                                    backbone.layer1, backbone.layer2, backbone.layer3, *backbone.layer4[:-1])
        self.prefix.requires_grad_(False)
        self.block = backbone.layer4[-1]
        self.head = nn.Linear(backbone.fc.in_features, 1)
        self.initial_block = self._snapshot(self.block)
        self.eval()

    @staticmethod
    def _snapshot(module: nn.Module) -> dict[str, torch.Tensor]:
        return {name: value.detach().to(device="cpu", copy=True) for name, value in module.state_dict().items()}

    def encode(self, inputs: torch.Tensor) -> torch.Tensor:
        return self.prefix(inputs)

    def pooled(self, encoded: torch.Tensor) -> torch.Tensor:
        return self.block(encoded).mean(dim=(-2, -1))

    def forward(self, encoded: torch.Tensor) -> torch.Tensor:
        return self.head(self.pooled(encoded)).flatten()

    def reset(self) -> None:
        self.block.load_state_dict(self.initial_block)
        self.head.reset_parameters()

    def delta(self) -> dict:
        return {"block": self._snapshot(self.block), "head": self._snapshot(self.head)}

    def load_delta(self, delta: dict) -> None:
        self.block.load_state_dict(delta["block"])
        self.head.load_state_dict(delta["head"])

def score_ensemble(tensors: np.ndarray, states: list[dict], predict) -> np.ndarray:
    if not len(tensors) or not states:
        raise ValueError("Expected nonempty tensors and checkpoints")
    output = []
    for state in states:
        mean, std = state["mean"].numpy(), state["std"].numpy()
        normalized = ((tensors - mean) / std).astype(np.float32)
        output.append(predict(normalized, state))
    scores = np.stack(output).mean(axis=0)
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite frozen score")
    return scores

def _signed_map(values: np.ndarray, valid: np.ndarray, settings: Settings) -> np.ndarray | None:
    if not (valid[0] and valid[-1]) or valid.mean() < settings.min_observed:
        return None
    if (np.diff(np.flatnonzero(valid)) > settings.max_gap + 1).any():
        return None
    spectrum = stft_coefficients(np.where(valid, values, 0.0), settings)
    trim = (settings.lookback - settings.window) % settings.hop
    windows = np.lib.stride_tricks.sliding_window_view(valid[trim:], settings.window)[::settings.hop]
    coverage = np.broadcast_to(windows.mean(axis=-1), spectrum.shape)
    return np.stack((spectrum.real, spectrum.imag, coverage)).astype(np.float32)

def cutoff_maps(observed: pd.DataFrame, target_date: str, history_date: str, session: str,
                config: dict) -> dict[str, np.ndarray]:
    """Return eligible maps; the caller supplies observed bars and the scheduled history date."""
    settings = Settings(**config["spectrogram"])
    schedule = config["sessions"]
    history_session = "afternoon" if session == "morning" else "morning"
    bounds = schedule[history_session]
    if session == "morning" and history_date >= target_date or session == "afternoon" and history_date != target_date:
        raise ValueError("History date is incompatible with the decision session")
    cutoff = pd.Timestamp(f"{target_date}T{schedule[session]['cutoff']}", tz=TIMEZONE)
    end = pd.Timestamp(f"{history_date}T{bounds['exit']}", tz=TIMEZONE)
    start = pd.Timestamp(f"{history_date}T{bounds['entry']}", tz=TIMEZONE)
    grid = pd.date_range(end=end, periods=settings.lookback + 1, freq=MINUTE)
    if grid[0] - MINUTE < start or end > cutoff:
        raise ValueError("STFT lookback must stay inside the visible trading session")
    ends = pd.DatetimeIndex(pd.to_datetime(observed["bar_end"], utc=True, format="ISO8601"))
    available = pd.to_datetime(observed["available_at"], utc=True, format="ISO8601")
    eligible = ends.isin(grid) & available.le(pd.Timestamp(config.get("availability_cutoff", cutoff)))
    aligned = observed.loc[eligible, ["open", "close"]].set_axis(ends[eligible]).reindex(grid)
    opening = aligned["open"].to_numpy(dtype=np.float64)
    closing = aligned["close"].to_numpy(dtype=np.float64)
    present = np.isfinite(opening) & np.isfinite(closing)
    if (opening[present] <= 0).any() or (closing[present] <= 0).any():
        raise ValueError("Observed prices must be positive")

    signals = (
        (np.diff(np.log(closing)), present[1:] & present[:-1]),
        (closing[1:] / opening[1:] - 1, present[1:]),
    )
    maps = {}
    for name, (values, mask) in zip(INPUTS, signals, strict=True):
        spectrum = _signed_map(values, mask, settings)
        if spectrum is not None:
            maps[name] = spectrum
    return maps
