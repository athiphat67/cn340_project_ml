"""Loss-injected compatible runtime; historical optimizers remain hash-frozen.

Shared preprocessing/architecture/seed/early-stop helpers are reused. The old
runtime has no criterion hook; this scoped adapter preserves its order and must
reproduce its BCE states, curves, epochs and real OOF probabilities.
"""
from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_cnn.model import device_for, early_stop_split, seed_everything
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v4.features import InputTransform
from .losses import binary_loss, fit_class_weights
from .model import network_for


def train_network(x, y, spec, config, seed, epochs, validation=None):
    seed_everything(seed, config['training']['cpu_threads'])
    device = device_for(config)
    net = network_for(spec, x.shape[1]).to(device)
    settings = config['training']
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=spec['weight_decay'])
    xt = torch.as_tensor(x, device=device)
    yt = torch.as_tensor(np.asarray(y, dtype=np.float32), device=device)
    _, weights = fit_class_weights(y, spec)
    weights = torch.as_tensor(weights, device=device, dtype=torch.float32)
    if validation is not None:
        vx = torch.as_tensor(validation[0], device=device)
        vy = torch.as_tensor(np.asarray(validation[1], dtype=np.float32), device=device)
    history, best_epoch, best_loss, stale = [], 1, float('inf'), 0
    for epoch in range(1, epochs+1):
        net.train()
        order = torch.randperm(len(xt), device=device)
        losses = []
        for indices in order.split(settings['batch_size']):
            optimizer.zero_grad(set_to_none=True)
            loss = binary_loss(net(xt[indices]), yt[indices], spec, weights)
            if not torch.isfinite(loss):
                raise ValueError('Nonfinite training objective')
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), settings['gradient_clip'], error_if_nonfinite=True)
            optimizer.step()
            losses.append((loss.detach(), len(indices)))
        entry = {'epoch': epoch, 'train_loss': float(sum(value*size for value, size in losses).item()/len(xt))}
        if validation is not None:
            net.eval()
            with torch.inference_mode():
                # Same epoch-selection criterion for EVERY candidate. No weights
                # fitted to tail labels, no target/outer feedback in stopping.
                valid_loss = float(F.binary_cross_entropy_with_logits(net(vx), vy).item())
            if not np.isfinite(valid_loss):
                raise ValueError('Nonfinite early-tail BCE')
            entry['early_tail_loss'] = valid_loss
            if valid_loss < best_loss-settings['min_delta']:
                best_loss, best_epoch, stale = valid_loss, epoch, 0
            else:
                stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings['min_epochs'] and stale >= settings['patience']:
            break
    state = {name: value.detach().cpu().clone() for name, value in net.state_dict().items()}
    return state, best_epoch if validation is not None else epochs, history


def fit_candidate(pack, indices, spec, config):
    if pack.y is None:
        raise ValueError('Training needs labels')
    indices = np.asarray(indices, dtype=int)
    early_train, early_valid = early_stop_split(indices, config)
    early = InputTransform(spec, config).fit(pack, early_train)
    x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in config['seeds']:
        _, epoch, curve = train_network(x, pack.y[early_train], spec, config, seed,
                                        config['training']['max_epochs'], (v, pack.y[early_valid]))
        epochs.append(epoch); curves.append(curve)
    prep = InputTransform(spec, config).fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses, gates = [], [], []
    for seed, epoch in zip(config['seeds'], epochs, strict=True):
        state, _, curve = train_network(x, pack.y[indices], spec, config, seed, epoch)
        states.append(state); losses.append(curve[-1]['train_loss'])
        if spec['frequency_gate']:
            gates.append((torch.softmax(state['gate_logits'], 0)*3).tolist())
    counts, weights = fit_class_weights(pack.y[indices], spec)
    early_counts, early_weights = fit_class_weights(pack.y[early_train], spec)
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
        'class_counts': counts, 'class_weights': weights, 'early_class_counts': early_counts,
        'early_class_weights': early_weights, 'class_weight_order': ['Even', 'Odd'],
        'early_stopping_metric': 'unweighted_binary_cross_entropy', 'frequency_gates_by_seed': gates,
        'parameters_per_network': sum(p.numel() for p in network_for(spec, x.shape[1]).parameters())})


def predict_members(model, pack, indices, config):
    x = model.normalizer.transform(pack, indices)
    xt = torch.as_tensor(x, device=device_for(config))
    members = []
    for state in model.states:
        net = network_for(model.spec, x.shape[1]).to(device_for(config))
        net.load_state_dict(state); net.eval()
        with torch.inference_mode():
            members.append(torch.sigmoid(net(xt)).cpu().numpy().astype(float))
    result = np.stack(members)
    if not np.isfinite(result).all() or ((result < 0) | (result > 1)).any():
        raise ValueError('Invalid probabilities')
    return result


def predict_probability(model, pack, indices, config):
    return predict_members(model, pack, indices, config).mean(0)


def sanity_check(pack, training, specs, config):
    """First TRAIN prefix only, balanced32 examples; no forecasting score."""
    settings = config['sanity']
    n = settings['examples_per_class']
    indices = np.sort(np.concatenate([training[pack.y[training] == k][:n] for k in [0, 1]]))
    if len(indices) != 2*n:
        raise ValueError('Both training classes required for diagnostics')
    local = copy.deepcopy(config)
    local['training']['learning_rate'] = settings['learning_rate']
    records = []
    for original in specs:
        spec = {**original, 'dropout': 0., 'weight_decay': 0.}
        prep = InputTransform(spec, local).fit(pack, indices)
        x, y = prep.transform(pack, indices), pack.y[indices]
        seed_everything(settings['seed'], local['training']['cpu_threads'])
        net = network_for(spec, x.shape[1]).to(device_for(local))
        xt = torch.as_tensor(x, device=device_for(local))
        yt = torch.as_tensor(y, device=device_for(local), dtype=torch.float32)
        _, weights = fit_class_weights(y, spec)
        w = torch.as_tensor(weights, device=device_for(local), dtype=torch.float32)
        before = {k: p.detach().clone() for k, p in net.named_parameters()}
        optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=0.)
        loss = binary_loss(net(xt), yt, spec, w); loss.backward()
        gradients = {k: float(p.grad.norm()) if p.grad is not None else None for k, p in net.named_parameters()}
        if any(v is None or not np.isfinite(v) for v in gradients.values()):
            raise ValueError('Nonfinite/missing diagnostic gradient')
        optimizer.step()
        updates = {k: float((p-before[k]).detach().norm()) for k, p in net.named_parameters()}
        if not all(v > 0 for v in updates.values()):
            raise ValueError('No update for a diagnostic parameter tensor')
        state, _, _ = train_network(x, y, spec, local, settings['seed'], settings['epochs'])
        net.load_state_dict(state); net.eval()
        with torch.inference_mode():
            accuracy = float(((net(xt) >= 0).long() == yt.long()).float().mean())
        records.append({'candidate': original['id'], 'gradient_norms': gradients, 'parameter_update_norms': updates,
                        'tiny_training_accuracy_NOT_FORECAST': accuracy, 'memorization_reached_95pct': accuracy >= .95})
        print(f'SANITY {pack.symbol} {original["id"]}: training-only memorization={accuracy:.3f}', flush=True)
    return {'scope': 'First outer training prefix only; NOT forecasting accuracy',
            'settings': settings, 'training_dates': [str(d.date()) for d in pack.target_dates[indices]],
            'status': 'PASS' if all(r['memorization_reached_95pct'] for r in records) else 'MEMORIZATION_NOT_REACHED',
            'records': records}
