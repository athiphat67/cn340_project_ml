"""TRAIN-only optimization checks and independent inner-fold negative controls."""
from __future__ import annotations

import copy

import numpy as np
import torch

from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.model import device_for, seed_everything
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v7.losses import binary_loss, fit_class_weights
from ..preopen_v3.evaluate import metrics
from .features import DualTransform
from .model import DualCNN
from .training import digest, predict_probability, train_network


def score(truth, probability, threshold):
    raw = np.asarray(probability, dtype=float)
    p = np.clip(raw, 1e-12, 1-1e-12)
    y = np.asarray(truth)
    return {**metrics(y, raw, threshold), 'unweighted_bce': float(-np.mean(y*np.log(p)+(1-y)*np.log1p(-p)))}


def gradient_check(pack, training, spec, config):
    n = config['sanity']['examples_per_class']
    indices = np.sort(np.concatenate([training[pack.y[training] == k][:n] for k in [0, 1]]))
    if len(indices) != 2*n:
        raise ValueError('Diagnostic TRAIN prefix needs both classes')
    prep = DualTransform(spec, config).fit(pack, indices)
    x = prep.transform(pack, indices)
    seed_everything(config['sanity']['seed'], config['training']['cpu_threads'])
    device = device_for(config); net = DualCNN(spec, [v.shape[1] for v in x]).to(device)
    xt = tuple(torch.as_tensor(v, device=device) for v in x)
    yt = torch.as_tensor(pack.y[indices], device=device, dtype=torch.float32)
    _, weights = fit_class_weights(pack.y[indices], spec)
    before = {k: p.detach().clone() for k, p in net.named_parameters()}
    optimizer = torch.optim.AdamW(net.parameters(), lr=config['training']['learning_rate'], weight_decay=spec['weight_decay'])
    loss = binary_loss(net(xt), yt, spec, torch.as_tensor(weights, device=device, dtype=torch.float32))
    loss.backward()
    gradients = {k: float(p.grad.norm()) if p.grad is not None else None for k, p in net.named_parameters()}
    if any(v is None or not np.isfinite(v) or v <= 0 for v in gradients.values()):
        raise ValueError('Missing, zero or nonfinite gradient in a fusion parameter tensor')
    optimizer.step()
    updates = {k: float((p-before[k]).detach().norm()) for k, p in net.named_parameters()}
    if not all(v > 0 for v in updates.values()):
        raise ValueError('Fusion parameter tensor did not update')
    return {'status': 'PASS', 'scope': 'Single optimizer step on first outer TRAIN only; NOT forecast accuracy',
            'target_dates': list(pack.target_dates[indices].strftime('%Y-%m-%d')),
            'gradient_norms': gradients, 'parameter_update_norms': updates}


def shuffled_labels(pack, training, seed):
    """Return a copy of y; do not move labels across the held-out split boundary."""
    y = pack.y.copy()
    y[training] = np.random.default_rng(seed).permutation(y[training])
    return y


def negative_control(pack, first_training, spec, config):
    # Last INNER fold of first outer TRAIN prefix, never an outer/Test date.
    training, validation = list(chronological_splits(first_training, config, inner=True))[-1]
    prep = DualTransform(spec, config).fit(pack, training)
    x = prep.transform(pack, training)
    settings = config['negative_control']; rows = []
    for seed in settings['permutation_seeds']:
        y = shuffled_labels(pack, training, seed)
        state, _, _ = train_network(x, y[training], spec, config, settings['network_seed'], settings['epochs'])
        model = FittedModel(spec, prep, [state], {})
        probability = predict_probability(model, pack, validation, config)
        train_probability = predict_probability(model, pack, training, config)
        rows.append({'permutation_seed': seed, 'network_seed': settings['network_seed'], 'epochs': settings['epochs'],
            'shuffled_training_labels_sha256': digest(y[training].tolist()),
            'held_out_labels_sha256': digest(y[validation].tolist()),
            'class_counts_unchanged': bool(np.array_equal(np.bincount(y[training], minlength=2), np.bincount(pack.y[training], minlength=2))),
            'held_out_labels_unchanged': bool(np.array_equal(y[validation], pack.y[validation])),
            'training_shuffled_score': score(y[training], train_probability, config['threshold']),
            'validation_predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                'probability_odd': float(p)} for i, p in zip(validation, probability, strict=True)],
            'validation_score': score(pack.y[validation], probability, config['threshold'])})
    return {'scope': 'NEGATIVE_CONTROL_ONLY_NOT_A_CANDIDATE_OR_TUNING_FEEDBACK',
        'training_start': str(pack.target_dates[training[0]].date()), 'training_end': str(pack.target_dates[training[-1]].date()),
        'validation_start': str(pack.target_dates[validation[0]].date()), 'validation_end': str(pack.target_dates[validation[-1]].date()),
        'settings': settings, 'normalizer_fit_dates': prep.fit_dates,
        'baseline': score(pack.y[validation], np.full(len(validation), pack.y[training].mean()), config['threshold']),
        'rows': rows, 'limitations': ['Five permutations on one inner fold are a diagnostic, not proof that leakage is impossible.',
            'Raw accuracy can exceed 50% due to class imbalance or period shifts.',
            'No changes to main candidates/threshold/epochs are made in response to these scores.']}
