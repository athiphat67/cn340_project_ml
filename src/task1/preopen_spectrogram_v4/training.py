"""Reuse V3's factory-injected optimizer; only image adapter/factory are new."""
from __future__ import annotations

import copy

import numpy as np
import torch

from ..preopen_cnn.model import device_for, early_stop_split
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v3.training import train_network
from .features import InputTransform
from .model import network_for


def fit_candidate(pack, indices, spec, config):
    indices = np.asarray(indices, dtype=int)
    if pack.y is None or not set(np.unique(pack.y[indices])).issubset({0, 1}):
        raise ValueError('Binary training labels required')
    early_train, early_valid = early_stop_split(indices, config)
    early = InputTransform(spec, config).fit(pack, early_train)
    x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in config['seeds']:
        _, epoch, curve = train_network(x, pack.y[early_train], spec, config, seed,
                                        config['training']['max_epochs'], (v, pack.y[early_valid]), factory=network_for)
        epochs.append(epoch); curves.append(curve)
    prep = InputTransform(spec, config).fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses = [], []
    for seed, epoch in zip(config['seeds'], epochs, strict=True):
        state, _, curve = train_network(x, pack.y[indices], spec, config, seed, epoch, factory=network_for)
        states.append(state); losses.append(curve[-1]['train_loss'])
    return FittedModel(copy.deepcopy(spec), prep, states, {
        'training_rows': len(indices), 'training_start': str(pack.target_dates[indices[0]].date()),
        'training_end': str(pack.target_dates[indices[-1]].date()),
        'early_training_end': str(pack.target_dates[early_train[-1]].date()),
        'early_tail_start': str(pack.target_dates[early_valid[0]].date()),
        'early_training_rows': len(early_train), 'early_tail_rows': len(early_valid),
        'seeds': config['seeds'], 'selected_epochs': epochs, 'early_curves': curves,
        'final_training_losses': losses, 'input_columns': spec['columns'],
        'retained_channels': prep.retained_columns, 'image_channels': prep.image_channels,
        'input_shape': list(x.shape[1:]), 'early_retained_channels': early.retained_columns,
        'parameters_per_network': sum(p.numel() for p in network_for(spec, x.shape[1]).parameters())})


def predict_members(model, pack, indices, config):
    x = model.normalizer.transform(pack, indices)
    device = device_for(config)
    xt = torch.as_tensor(x, device=device)
    members = []
    for state in model.states:
        net = network_for(model.spec, x.shape[1]).to(device)
        net.load_state_dict(state); net.eval()
        with torch.inference_mode():
            members.append(torch.sigmoid(net(xt)).cpu().numpy().astype(float))
    result = np.stack(members)
    if not np.isfinite(result).all() or ((result < 0) | (result > 1)).any():
        raise ValueError('Invalid probabilities')
    return result


def predict_probability(model, pack, indices, config):
    return predict_members(model, pack, indices, config).mean(0)
