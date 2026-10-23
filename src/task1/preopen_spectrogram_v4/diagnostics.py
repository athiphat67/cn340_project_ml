"""Training-only optimizer and tiny-set memorization diagnostics, NOT forecasts."""
from __future__ import annotations

import copy

import numpy as np
import torch
from torch.nn import functional as F

from ..preopen_cnn.model import device_for, seed_everything
from ..preopen_spectrogram_v3.training import train_network
from .features import InputTransform
from .model import network_for


def run_checks(pack, training, specs, config):
    settings = config['diagnostics']
    n = settings['examples_per_class']
    indices = np.sort(np.concatenate([training[pack.y[training] == label][:n] for label in (0, 1)]))
    if len(indices) != 2*n or len(np.unique(pack.y[indices])) != 2:
        raise ValueError('Tiny-set diagnostic requires both training classes')
    local = copy.deepcopy(config)
    local['training']['learning_rate'] = settings['learning_rate']
    records = []
    for original in (specs[0], specs[-1]):
        spec = {**original, 'dropout': settings['dropout'], 'weight_decay': settings['weight_decay']}
        prep = InputTransform(spec, local).fit(pack, indices)
        x, y = prep.transform(pack, indices), pack.y[indices]
        seed_everything(settings['seed'], local['training']['cpu_threads'])
        net = network_for(spec, x.shape[1]).to(device_for(local))
        xt = torch.as_tensor(x, device=device_for(local))
        yt = torch.as_tensor(y, device=device_for(local), dtype=torch.float32)
        snapshot = {k: v.detach().clone() for k, v in net.named_parameters()}
        optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=0)
        optimizer.zero_grad(set_to_none=True)
        loss = F.binary_cross_entropy_with_logits(net(xt), yt)
        loss.backward()
        gradients = {k: float(v.grad.norm().item()) if v.grad is not None else None for k, v in net.named_parameters()}
        if any(v is None or not np.isfinite(v) for v in gradients.values()):
            raise ValueError('Missing/nonfinite diagnostic gradients')
        optimizer.step()
        updates = {k: float((v-snapshot[k]).norm().item()) for k, v in net.named_parameters()}
        if not all(v > 0 for v in updates.values()):
            raise ValueError('Optimizer did not update every parameter tensor')
        state, _, curve = train_network(x, y, spec, local, settings['seed'], settings['epochs'], factory=network_for)
        net.load_state_dict(state); net.eval()
        with torch.inference_mode():
            logits = net(xt)
            accuracy = float(((logits >= 0).long() == yt.long()).float().mean().item())
            final_loss = float(F.binary_cross_entropy_with_logits(logits, yt).item())
        records.append({'candidate': original['id'], 'diagnostic_spec': spec,
                        'training_dates': [str(d.date()) for d in pack.target_dates[indices]],
                        'rows': len(indices), 'gradient_norms': gradients, 'parameter_update_norms': updates,
                        'training_accuracy': accuracy, 'training_loss': final_loss,
                        'first_online_loss': curve[0]['train_loss'], 'last_online_loss': curve[-1]['train_loss'],
                        'epochs': settings['epochs'], 'memorization_reached': accuracy >= settings['minimum_training_accuracy']})
        print(f"SANITY {pack.symbol} {original['id']}: train-only accuracy={accuracy:.4f}; optimizer updates finite", flush=True)
    return {'status': 'PASS' if all(r['memorization_reached'] for r in records) else 'MEMORIZATION_NOT_REACHED',
            'optimizer_gradient_checks': 'PASS', 'scope': 'Balanced tiny subset of FIRST outer training prefix only; NOT predictive accuracy',
            'prefix_training_end': str(pack.target_dates[training[-1]].date()), 'settings': settings, 'records': records}
