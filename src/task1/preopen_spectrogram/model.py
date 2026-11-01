"""Small 2D CNN and matched legacy 1D controls; no raw-input image bypass."""
from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_cnn.model import CausalCNN, device_for, early_stop_split, seed_everything
from .features import InputTransform


class SpectrogramCNN(nn.Module):
    def __init__(self, inputs, width=8, kernel=3, dropout=.25):
        super().__init__()
        self.conv1 = nn.Conv2d(inputs, width, kernel, padding=kernel // 2)
        self.conv2 = nn.Conv2d(width, width, kernel, padding=kernel // 2)
        self.dropout = nn.Dropout(dropout)
        self.output = nn.Linear(2 * width, 1)

    def forward(self, x):
        h = self.dropout(F.gelu(self.conv1(x)))
        h = self.dropout(F.gelu(self.conv2(h)))
        # Whole image plus latest COMPLETE STFT frame; no numerical price skip.
        return self.output(torch.cat([h.mean(dim=(2, 3)), h[:, :, :, -1].mean(dim=2)], dim=1)).squeeze(1)


def network_for(spec, inputs):
    kind = {"sequence": CausalCNN, "spectrogram": SpectrogramCNN}.get(spec["representation"])
    if kind is None:
        raise ValueError("Unknown representation")
    return kind(inputs, spec["width"], spec["kernel"], spec["dropout"])


def train_network(x, y, spec, config, seed, epochs, validation=None):
    """Legacy optimizer/stopping semantics, generalized without mutating old factory.

    Keep this isolated adapter because the approved legacy trainer constructs a
    fixed 1D network. Tests require bitwise equivalence for its 1D path on CPU.
    Early-stop weights are discarded; a fresh all-training refit uses best epoch.
    """
    seed_everything(seed, config["training"]["cpu_threads"])
    device = device_for(config)
    net = network_for(spec, x.shape[1]).to(device)
    settings = config["training"]
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings["learning_rate"], weight_decay=spec["weight_decay"])
    xt = torch.as_tensor(x, device=device)
    yt = torch.as_tensor(np.asarray(y, dtype=np.float32), device=device)
    if validation is not None:
        vx = torch.as_tensor(validation[0], device=device)
        vy = torch.as_tensor(np.asarray(validation[1], dtype=np.float32), device=device)
    history, best_epoch, best_loss, stale = [], 1, float("inf"), 0
    for epoch in range(1, epochs + 1):
        net.train()
        order = torch.randperm(len(xt), device=device)
        losses = []
        for indices in order.split(settings["batch_size"]):
            optimizer.zero_grad(set_to_none=True)
            loss = F.binary_cross_entropy_with_logits(net(xt[indices]), yt[indices])
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite CNN training loss")
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), settings["gradient_clip"], error_if_nonfinite=True)
            optimizer.step()
            losses.append((loss.detach(), len(indices)))
        entry = {"epoch": epoch, "train_loss": float(sum(value * size for value, size in losses).item() / len(xt))}
        if validation is not None:
            net.eval()
            with torch.inference_mode():
                valid_loss = float(F.binary_cross_entropy_with_logits(net(vx), vy).item())
            if not np.isfinite(valid_loss):
                raise ValueError("Nonfinite CNN validation loss")
            entry["early_tail_loss"] = valid_loss
            if valid_loss < best_loss - settings["min_delta"]:
                best_loss, best_epoch, stale = valid_loss, epoch, 0
            else:
                stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings["min_epochs"] and stale >= settings["patience"]:
            break
    return ({name: value.detach().cpu().clone() for name, value in net.state_dict().items()},
            best_epoch if validation is not None else epochs, history)


@dataclass
class FittedModel:
    spec: dict
    normalizer: InputTransform
    states: list[dict]
    diagnostics: dict


def fit_candidate(pack, indices, spec, config):
    indices = np.asarray(indices, dtype=int)
    if pack.y is None or not set(np.unique(pack.y[indices])).issubset({0, 1}):
        raise ValueError("Binary training labels required")
    early_train, early_valid = early_stop_split(indices, config)
    early_prep = InputTransform(spec, config).fit(pack, early_train)
    ex, ev = early_prep.transform(pack, early_train), early_prep.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in config["seeds"]:
        _, selected, history = train_network(ex, pack.y[early_train], spec, config, seed,
                                              config["training"]["max_epochs"], (ev, pack.y[early_valid]))
        epochs.append(selected)
        curves.append(history)
    prep = InputTransform(spec, config).fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses = [], []
    for seed, selected in zip(config["seeds"], epochs, strict=True):
        state, _, history = train_network(x, pack.y[indices], spec, config, seed, selected)
        states.append(state)
        losses.append(history[-1]["train_loss"])
    return FittedModel(copy.deepcopy(spec), prep, states, {
        "training_rows": len(indices), "training_start": str(pack.target_dates[indices[0]].date()),
        "training_end": str(pack.target_dates[indices[-1]].date()), "input_shape": list(x.shape[1:]),
        "retained_channels": prep.retained_columns, "early_retained_channels": early_prep.retained_columns,
        "early_training_rows": len(early_train), "early_tail_rows": len(early_valid),
        "early_training_end": str(pack.target_dates[early_train[-1]].date()),
        "early_tail_start": str(pack.target_dates[early_valid[0]].date()),
        "seeds": config["seeds"], "selected_epochs": epochs, "early_curves": curves,
        "parameters_per_network": sum(p.numel() for p in network_for(spec, x.shape[1]).parameters()),
        "final_training_losses": losses})


def predict_members(model, pack, indices, config):
    x = model.normalizer.transform(pack, indices)
    device = device_for(config)
    xt = torch.as_tensor(x, device=device)
    result = []
    for state in model.states:
        net = network_for(model.spec, x.shape[1]).to(device)
        net.load_state_dict(state)
        net.eval()
        with torch.inference_mode():
            result.append(torch.sigmoid(net(xt)).cpu().numpy().astype(float))
    probability = np.stack(result)
    if not np.isfinite(probability).all() or ((probability < 0) | (probability > 1)).any():
        raise ValueError("Invalid model probabilities")
    return probability


def predict_probability(model, pack, indices, config):
    """Low-level research inference also accepts packs with y=None; NOT live API."""
    return predict_members(model, pack, indices, config).mean(axis=0)
