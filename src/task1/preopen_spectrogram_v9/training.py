"""Existing controls, fixed score fusion and a scoped two-image training loop."""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_cnn.model import device_for, early_stop_split, seed_everything
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v7.losses import binary_loss, fit_class_weights
from ..preopen_spectrogram_v8 import training as parent
from .features import DualTransform, chronological_indices
from .model import DualCNN


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def fit_key(pack, indices, spec, config):
    return digest({'symbol': pack.symbol, 'indices': np.asarray(indices).tolist(),
        'target_dates': list(pack.target_dates[indices].strftime('%Y-%m-%d')),
        'train_labels': pack.y[indices].tolist(), 'candidate': spec, 'seeds': config['seeds'], 'training': config['training']})


def train_network(x, y, spec, config, seed, epochs, validation=None):
    seed_everything(seed, config['training']['cpu_threads'])
    device = device_for(config); settings = config['training']
    net = DualCNN(spec, [v.shape[1] for v in x]).to(device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=spec['weight_decay'])
    xt = tuple(torch.as_tensor(v, device=device) for v in x)
    yt = torch.as_tensor(np.asarray(y, dtype=np.float32), device=device)
    _, weights = fit_class_weights(y, spec)
    weights = torch.as_tensor(weights, device=device, dtype=torch.float32)
    if validation is not None:
        vx = tuple(torch.as_tensor(v, device=device) for v in validation[0])
        vy = torch.as_tensor(np.asarray(validation[1], dtype=np.float32), device=device)
    history, best_epoch, best_loss, stale = [], 1, float('inf'), 0
    for epoch in range(1, epochs+1):
        net.train(); order = torch.randperm(len(yt), device=device); losses = []
        for indices in order.split(settings['batch_size']):
            optimizer.zero_grad(set_to_none=True)
            loss = binary_loss(net(tuple(v[indices] for v in xt)), yt[indices], spec, weights)
            if not torch.isfinite(loss):
                raise ValueError('Nonfinite fusion training objective')
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), settings['gradient_clip'], error_if_nonfinite=True)
            optimizer.step(); losses.append((loss.detach(), len(indices)))
        entry = {'epoch': epoch, 'train_loss': float(sum(v*n for v, n in losses).item()/len(yt))}
        if validation is not None:
            net.eval()
            with torch.inference_mode():
                value = float(F.binary_cross_entropy_with_logits(net(vx), vy).item())
            if not np.isfinite(value):
                raise ValueError('Nonfinite early-tail BCE')
            entry['early_tail_loss'] = value
            if value < best_loss-settings['min_delta']:
                best_loss, best_epoch, stale = value, epoch, 0
            else:
                stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings['min_epochs'] and stale >= settings['patience']:
            break
    return {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}, best_epoch if validation is not None else epochs, history


def fit_candidate(pack, indices, spec, config):
    indices = chronological_indices(pack, indices, labels=True)
    if spec['id'] in ['daily_control', 'prior_m1']:
        model = parent.fit_candidate(pack, indices, spec, config)
    elif spec['id'] == 'dual_image_fusion':
        early_train, early_valid = early_stop_split(indices, config)
        early = DualTransform(spec, config).fit(pack, early_train)
        x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
        epochs, curves = [], []
        for seed in config['seeds']:
            _, epoch, curve = train_network(x, pack.y[early_train], spec, config, seed, config['training']['max_epochs'], (v, pack.y[early_valid]))
            epochs.append(epoch); curves.append(curve)
        prep = DualTransform(spec, config).fit(pack, indices); x = prep.transform(pack, indices)
        states, losses = [], []
        for seed, epoch in zip(config['seeds'], epochs, strict=True):
            state, _, curve = train_network(x, pack.y[indices], spec, config, seed, epoch)
            states.append(state); losses.append(curve[-1]['train_loss'])
        counts, weights = fit_class_weights(pack.y[indices], spec)
        ec, ew = fit_class_weights(pack.y[early_train], spec)
        model = FittedModel(copy.deepcopy(spec), prep, states, {
            'training_rows': len(indices), 'training_start': str(pack.target_dates[indices[0]].date()),
            'training_end': str(pack.target_dates[indices[-1]].date()),
            'early_training_end': str(pack.target_dates[early_train[-1]].date()),
            'early_tail_start': str(pack.target_dates[early_valid[0]].date()),
            'early_training_rows': len(early_train), 'early_tail_rows': len(early_valid),
            'seeds': config['seeds'], 'selected_epochs': epochs, 'early_curves': curves,
            'final_training_losses': losses, 'input_columns': spec['columns'],
            'retained_channels': prep.retained_columns, 'early_retained_channels': early.retained_columns,
            'input_shape': [list(v.shape[1:]) for v in x], 'image_channels': [v.shape[1] for v in x],
            'class_counts': counts, 'class_weights': weights, 'early_class_counts': ec, 'early_class_weights': ew,
            'class_weight_order': ['Even', 'Odd'], 'early_stopping_metric': 'unweighted_binary_cross_entropy',
            'frequency_gates_by_seed': [], 'normalizer_fit_dates': prep.fit_dates,
            'early_normalizer_fit_dates': early.fit_dates, 'normalizer_source_dates': prep.source_dates,
            'early_normalizer_source_dates': early.source_dates,
            'parameters_per_network': sum(p.numel() for p in DualCNN(spec, [v.shape[1] for v in x]).parameters())})
    else:
        raise ValueError('Only registered trainable candidates may be fitted')
    model.diagnostics['fit_key'] = fit_key(pack, indices, spec, config)
    return model


@dataclass
class LateModel:
    spec: dict
    dependencies: list
    diagnostics: dict


def compose_late(pack, indices, spec, dependencies, config):
    indices = chronological_indices(pack, indices, labels=True)
    if spec['weights'] != [.5, .5] or len(dependencies) != 2:
        raise ValueError('Only fixed 50/50 combination was registered')
    for model, parent_spec in zip(dependencies, spec['dependency_specs'], strict=True):
        if model.spec != parent_spec or model.diagnostics['fit_key'] != fit_key(pack, indices, parent_spec, config):
            raise ValueError('Late fusion requires models fitted to this exact training prefix, not future refits')
    return LateModel(copy.deepcopy(spec), dependencies, {
        'training_rows': len(indices), 'training_start': str(pack.target_dates[indices[0]].date()),
        'training_end': str(pack.target_dates[indices[-1]].date()), 'seeds': config['seeds'],
        'fit_key': fit_key(pack, indices, spec, config), 'weights': spec['weights'],
        'dependency_diagnostics_sha256': [digest(m.diagnostics) for m in dependencies],
        'parameters_per_network': sum(m.diagnostics['parameters_per_network'] for m in dependencies),
        'additional_trainable_parameters': 0, 'no_meta_model_or_weight_search': True})


def fit_group(pack, indices, specs, config):
    result = {}
    for spec in specs:
        if spec['id'] == 'late_mean':
            result[spec['id']] = compose_late(pack, indices, spec, [result['daily_control'], result['prior_m1']], config)
        else:
            result[spec['id']] = fit_candidate(pack, indices, spec, config)
    return result


def predict_members(model, pack, indices, config):
    indices = chronological_indices(pack, indices)
    if model.spec['id'] == 'late_mean':
        return sum(w*predict_members(m, pack, indices, config) for w, m in zip(model.spec['weights'], model.dependencies, strict=True))
    if model.spec['id'] != 'dual_image_fusion':
        return parent.predict_members(model, pack, indices, config)
    x = model.normalizer.transform(pack, indices)
    device = device_for(config); xt = tuple(torch.as_tensor(v, device=device) for v in x)
    members = []
    for state in model.states:
        net = DualCNN(model.spec, [v.shape[1] for v in x]).to(device)
        net.load_state_dict(state); net.eval()
        with torch.inference_mode():
            members.append(torch.sigmoid(net(xt)).cpu().numpy().astype(float))
    result = np.stack(members)
    if not np.isfinite(result).all() or ((result < 0) | (result > 1)).any():
        raise ValueError('Invalid probabilities')
    return result


def predict_probability(model, pack, indices, config):
    return predict_members(model, pack, indices, config).mean(0)


def group_members(models, pack, indices, config):
    values = {k: predict_members(v, pack, indices, config) for k, v in models.items() if k != 'late_mean'}
    values['late_mean'] = (values['daily_control']+values['prior_m1'])/2
    return values
