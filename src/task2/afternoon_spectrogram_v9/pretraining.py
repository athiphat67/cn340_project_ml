"""Masked reconstruction of valid time patches; no labels or held-out rows."""
import torch
from torch import nn


def corrupt(image, fraction):
    valid = image[:, -1:]
    # Hide every signal channel/frequency together at each selected clock frame.
    hidden = (torch.rand((len(image), 1, 1, image.shape[-1])) < fraction).to(image.dtype)*valid
    result = image.clone()
    result[:, :-1] *= 1-hidden
    result[:, -1:] *= 1-hidden
    return result, hidden


def pretrain(net, image, config):
    decoder = nn.Linear(net.output.in_features, image[:, :-1].numel()//len(image))
    optimizer = torch.optim.AdamW(list(net.encoders.parameters())+list(decoder.parameters()),
                                 lr=config['learning_rate'], weight_decay=config['weight_decay'])
    history = []
    before = [p.detach().clone() for p in net.encoders.parameters()]
    for _ in range(config['epochs']):
        net.train(); optimizer.zero_grad(set_to_none=True)
        masked, hidden = corrupt(image, config['mask_fraction'])
        embedding = net.encoders[0](masked)
        reconstruction = decoder(embedding).reshape_as(image[:, :-1])
        loss = ((reconstruction-image[:, :-1]).square()*hidden).sum()/(hidden.sum()*reconstruction.shape[1]).clamp_min(1)
        if not torch.isfinite(loss): raise ValueError('Nonfinite pretraining loss')
        loss.backward(); torch.nn.utils.clip_grad_norm_(list(net.encoders.parameters())+list(decoder.parameters()), 1., error_if_nonfinite=True)
        optimizer.step(); history.append(float(loss.detach()))
    change = sum(float((p.detach()-old).square().sum()) for p, old in zip(net.encoders.parameters(), before))
    return dict(loss_curve=history, encoder_change_squared=change, hidden_fraction=config['mask_fraction'])
