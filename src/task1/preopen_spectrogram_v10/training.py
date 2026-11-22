"""Reuse frozen optimizer/inference; isolate preprocessing changes and fit provenance."""
from __future__ import annotations

import copy

import numpy as np
import torch

from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.model import device_for, early_stop_split, seed_everything
from ..preopen_spectrogram.model import FittedModel
from ..preopen_spectrogram_v7.losses import binary_loss, fit_class_weights
from ..preopen_spectrogram_v8 import training as parent
from ..preopen_spectrogram_v8.model import network_for
from ..preopen_spectrogram_v9.diagnostics import score, shuffled_labels
from ..preopen_spectrogram_v9.features import chronological_indices
from ..preopen_spectrogram_v9.training import digest, fit_key
from .features import MinuteTransform

predict_members = parent.predict_members
predict_probability = parent.predict_probability
train_network = parent.train_network


def fit_candidate(pack, indices, spec, config):
    indices = chronological_indices(pack, indices, labels=True)
    if spec['id'] == 'prior_m1':
        model = parent.fit_candidate(pack, indices, spec, config)
    else:
        early_train, early_valid = early_stop_split(indices, config)
        early = MinuteTransform(spec, config).fit(pack, early_train)
        x, v = early.transform(pack, early_train), early.transform(pack, early_valid)
        epochs, curves = [], []
        for seed in config['seeds']:
            _, epoch, curve = train_network(x, pack.y[early_train], spec, config, seed,
                config['training']['max_epochs'], (v, pack.y[early_valid]))
            epochs.append(epoch); curves.append(curve)
        prep = MinuteTransform(spec, config).fit(pack, indices)
        x = prep.transform(pack, indices); states, losses = [], []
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
            'final_training_losses': losses, 'input_columns': list(prep.retained_columns),
            'retained_channels': prep.retained_columns, 'image_channels': prep.image_channels,
            'input_shape': list(x.shape[1:]), 'early_retained_channels': early.retained_columns,
            'class_counts': counts, 'class_weights': weights, 'early_class_counts': ec, 'early_class_weights': ew,
            'class_weight_order': ['Even', 'Odd'], 'early_stopping_metric': 'unweighted_binary_cross_entropy',
            'frequency_gates_by_seed': [], 'normalizer_fit_dates': prep.fit_dates,
            'early_normalizer_fit_dates': early.fit_dates, 'normalizer_source_dates': prep.source_dates,
            'early_normalizer_source_dates': early.source_dates,
            'parameters_per_network': sum(p.numel() for p in network_for(spec, x.shape[1]).parameters())})
    model.diagnostics['fit_key'] = fit_key(pack, indices, spec, config)
    return model


def gradient_check(pack, training, specs, config):
    n = config['sanity']['examples_per_class']
    indices = np.sort(np.concatenate([training[pack.y[training] == k][:n] for k in [0, 1]]))
    if len(indices) != 2*n:
        raise ValueError('First TRAIN prefix needs both classes for gradient checks')
    records = []
    for spec in specs:
        prep = MinuteTransform(spec, config).fit(pack, indices)
        x = prep.transform(pack, indices)
        seed_everything(config['sanity']['seed'], config['training']['cpu_threads'])
        device = device_for(config); net = network_for(spec, x.shape[1]).to(device)
        xt = torch.as_tensor(x, device=device); yt = torch.as_tensor(pack.y[indices], device=device, dtype=torch.float32)
        _, weights = fit_class_weights(pack.y[indices], spec)
        before = {k: p.detach().clone() for k, p in net.named_parameters()}
        optimizer = torch.optim.AdamW(net.parameters(), lr=config['training']['learning_rate'], weight_decay=spec['weight_decay'])
        loss = binary_loss(net(xt), yt, spec, torch.as_tensor(weights, device=device, dtype=torch.float32))
        loss.backward()
        gradients = {k: float(p.grad.norm()) if p.grad is not None else None for k, p in net.named_parameters()}
        if any(v is None or not np.isfinite(v) or v <= 0 for v in gradients.values()):
            raise ValueError('Missing/nonfinite/zero diagnostic parameter gradient')
        optimizer.step()
        updates = {k: float((p-before[k]).detach().norm()) for k, p in net.named_parameters()}
        if not all(v > 0 for v in updates.values()):
            raise ValueError('Diagnostic parameter did not update')
        records.append({'candidate': spec['id'], 'gradient_norms': gradients, 'parameter_update_norms': updates})
    return {'status': 'PASS', 'scope': 'ONE_TRAIN_STEP_NOT_FORECAST_OR_MEMORIZATION_SCORE',
            'target_dates': list(pack.target_dates[indices].strftime('%Y-%m-%d')), 'records': records}


def negative_control(pack, first_training, spec, config):
    training, validation = list(chronological_splits(first_training, config, inner=True))[-1]
    prep = MinuteTransform(spec, config).fit(pack, training); x = prep.transform(pack, training)
    settings = config['negative_control']; rows = []
    for seed in settings['permutation_seeds']:
        y = shuffled_labels(pack, training, seed)
        state, _, _ = train_network(x, y[training], spec, config, settings['network_seed'], settings['epochs'])
        model = FittedModel(spec, prep, [state], {})
        probability = predict_probability(model, pack, validation, config)
        train_probability = predict_probability(model, pack, training, config)
        rows.append({'permutation_seed': seed, 'network_seed': settings['network_seed'], 'epochs': settings['epochs'],
            'shuffled_training_labels_sha256': digest(y[training].tolist()), 'held_out_labels_sha256': digest(pack.y[validation].tolist()),
            'class_counts_unchanged': bool(np.array_equal(np.bincount(y[training], minlength=2), np.bincount(pack.y[training], minlength=2))),
            'held_out_labels_unchanged': bool(np.array_equal(y[validation], pack.y[validation])),
            'training_shuffled_score': score(y[training], train_probability, config['threshold']),
            'validation_predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                'probability_odd': float(p)} for i, p in zip(validation, probability, strict=True)],
            'validation_score': score(pack.y[validation], probability, config['threshold'])})
    return {'scope': 'DIAGNOSTIC_ONLY_NOT_SELECTION_FEEDBACK', 'candidate': spec,
        'settings': settings, 'normalizer_fit_dates': prep.fit_dates,
        'training_end': str(pack.target_dates[training[-1]].date()), 'validation_end': str(pack.target_dates[validation[-1]].date()),
        'baseline': score(pack.y[validation], np.full(len(validation), pack.y[training].mean()), config['threshold']), 'rows': rows}
