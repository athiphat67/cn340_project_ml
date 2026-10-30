"""Existing indicator CNNs plus a bounded causal temporal candidate."""
from __future__ import annotations

import copy

import torch
from torch import nn
from torch.nn import functional as F

from paper_cnn_arch.models import PaperCNN
from paper_cnn_arch.preprocessing import ImagePreprocessor
from .temporal import SequencePreprocessor


def representation(variant: str) -> str:
    return "tatane" if variant.startswith("tatane") else variant


def preprocessor(variant: str, cfg: dict):
    return (SequencePreprocessor(cfg["paper"]["preprocessing"]["std_floor"]) if variant == "temporal"
            else ImagePreprocessor(representation(variant), cfg["paper"]))


class CausalBlock(nn.Module):
    def __init__(self, channels: int, kernel: int, dilation: int, dropout: float):
        super().__init__()
        self.padding = (kernel - 1) * dilation
        self.first = nn.Conv1d(channels, channels, kernel, dilation=dilation)
        self.second = nn.Conv1d(channels, channels, kernel, dilation=dilation)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x):
        value = self.dropout(F.relu(self.first(F.pad(x, (self.padding, 0)))))
        value = self.dropout(self.second(F.pad(value, (self.padding, 0))))
        return F.relu(x + value)


class TemporalCNN(nn.Module):
    def __init__(self, channels: int, width: int, depth: int, cfg: dict, interval: int):
        super().__init__()
        settings = cfg["temporal"]
        self.project = nn.Conv1d(channels, width, 1)
        self.blocks = nn.Sequential(*[CausalBlock(width, settings["kernel_size"], minutes // interval,
                                                 settings["dropout"])
                                     for minutes in settings["dilation_minutes"][:depth]])
        self.head = nn.Linear(width, 1)

    def forward(self, x):
        mask = x[:, -1:, :]
        values = self.blocks(F.relu(self.project(x)))
        pooled = (values * mask).sum(dim=2) / mask.sum(dim=2).clamp_min(1)
        return self.head(pooled).squeeze(-1)


def build_model(variant: str, shape: tuple, cfg: dict, params: dict, interval: int):
    if variant == "temporal":
        return TemporalCNN(shape[0], params["width"], params["depth"], cfg, interval)
    paper = copy.deepcopy(cfg["paper"])
    if variant in {"tatane16", "tatane32"}:
        paper["models"]["tatane"]["dense"] = cfg["head_widths"][variant]
    return PaperCNN(representation(variant), shape, paper)
