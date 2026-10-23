"""Reuse the approved 2D architecture/trainer; only the image adapter changes."""
from __future__ import annotations

import copy

import numpy as np

from ..preopen_cnn.model import early_stop_split
from ..preopen_spectrogram.model import (FittedModel, network_for, predict_members,
                                        predict_probability, train_network)
from .features import InputTransform


def fit_candidate(pack, indices, spec, config):
    indices = np.asarray(indices, dtype=int)
    if pack.y is None or not set(np.unique(pack.y[indices])).issubset({0, 1}):
        raise ValueError("Binary training labels required")
    local = {**config, "training": {**config["training"], "learning_rate": spec["learning_rate"]}}
    early_train, early_valid = early_stop_split(indices, local)
    early = InputTransform(spec, local).fit(pack, early_train)
    x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in local["seeds"]:
        _, selected, curve = train_network(x, pack.y[early_train], spec, local, seed,
                                           local["training"]["max_epochs"], (v, pack.y[early_valid]))
        epochs.append(selected)
        curves.append(curve)
    prep = InputTransform(spec, local).fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses = [], []
    for seed, epoch in zip(local["seeds"], epochs, strict=True):
        state, _, curve = train_network(x, pack.y[indices], spec, local, seed, epoch)
        states.append(state)
        losses.append(curve[-1]["train_loss"])
    return FittedModel(copy.deepcopy(spec), prep, states, {
        "training_rows": len(indices), "training_start": str(pack.target_dates[indices[0]].date()),
        "training_end": str(pack.target_dates[indices[-1]].date()),
        "early_training_end": str(pack.target_dates[early_train[-1]].date()),
        "early_tail_start": str(pack.target_dates[early_valid[0]].date()),
        "early_training_rows": len(early_train), "early_tail_rows": len(early_valid),
        "seeds": local["seeds"], "selected_epochs": epochs, "early_curves": curves,
        "final_training_losses": losses, "input_columns": spec["columns"],
        "retained_channels": prep.retained_columns, "image_channels": prep.image_channels,
        "input_shape": list(x.shape[1:]), "early_retained_channels": early.retained_columns,
        "parameters_per_network": sum(p.numel() for p in network_for(spec, x.shape[1]).parameters())})
