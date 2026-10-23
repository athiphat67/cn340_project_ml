"""Factory-injected training runtime, shared by both new readouts.

Historical modules are frozen/hash-registered research, so do not refactor or
monkeypatch them. This isolated runtime preserves their optimizer/stopping order
and is tested bitwise against the historical control on CPU (and real GPU OOF).
Feature construction and all preprocessing remain the existing implementations.
"""
from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_cnn.model import device_for, early_stop_split, seed_everything
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v2.features import InputTransform
from .model import network_for


def train_network(x, y, spec, config, seed, epochs, validation=None, *, factory=network_for):
    """Fresh deterministic network; validation tail only chooses refit epochs."""
    seed_everything(seed, config["training"]["cpu_threads"])
    device = device_for(config)
    net = factory(spec, x.shape[1]).to(device)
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


def fit_candidate(pack, indices, spec, config):
    indices = np.asarray(indices, dtype=int)
    if pack.y is None or not set(np.unique(pack.y[indices])).issubset({0, 1}):
        raise ValueError("Binary training labels required")
    early_train, early_valid = early_stop_split(indices, config)
    early = InputTransform(spec, config).fit(pack, early_train)
    x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in config["seeds"]:
        _, selected, curve = train_network(x, pack.y[early_train], spec, config, seed,
                                           config["training"]["max_epochs"], (v, pack.y[early_valid]))
        epochs.append(selected)
        curves.append(curve)
    prep = InputTransform(spec, config).fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses = [], []
    for seed, epoch in zip(config["seeds"], epochs, strict=True):
        state, _, curve = train_network(x, pack.y[indices], spec, config, seed, epoch)
        states.append(state)
        losses.append(curve[-1]["train_loss"])
    return FittedModel(copy.deepcopy(spec), prep, states, {
        "training_rows": len(indices), "training_start": str(pack.target_dates[indices[0]].date()),
        "training_end": str(pack.target_dates[indices[-1]].date()),
        "early_training_end": str(pack.target_dates[early_train[-1]].date()),
        "early_tail_start": str(pack.target_dates[early_valid[0]].date()),
        "early_training_rows": len(early_train), "early_tail_rows": len(early_valid),
        "seeds": config["seeds"], "selected_epochs": epochs, "early_curves": curves,
        "final_training_losses": losses, "input_columns": spec["columns"],
        "retained_channels": prep.retained_columns, "image_channels": prep.image_channels,
        "input_shape": list(x.shape[1:]), "early_retained_channels": early.retained_columns,
        "parameters_per_network": sum(p.numel() for p in network_for(spec, x.shape[1]).parameters())})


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
    """Research inference accepts y=None; this is not an approved live API."""
    return predict_members(model, pack, indices, config).mean(axis=0)
