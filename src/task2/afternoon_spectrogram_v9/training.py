"""Select epochs by either BCE or AP; all models train with unweighted BCE."""
import random
import numpy as np
import torch
from torch.nn import functional as F
from sklearn.metrics import average_precision_score, log_loss
from src.task2.afternoon_spectrogram_v4.model import Network
from src.task2.afternoon_spectrogram_v4.training import Fitted, tensors
from src.task2.afternoon_hybrid_v5.training import diagnostics
from .features import Transform
from .pretraining import pretrain


def train(values, labels, layouts, settings, seed, epochs, criterion='bce', validation=None):
    if criterion not in ['bce', 'ap']: raise ValueError('Unknown checkpoint criterion')
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.set_num_threads(settings['cpu_threads']); torch.use_deterministic_algorithms(True)
    images, tab = tensors(values)
    net = Network(layouts, [x.shape[1] for x in images], tab.shape[1])
    supervised_rng = torch.get_rng_state()
    pretext = pretrain(net, images[0], settings['pretraining']) if settings.get('ssl') else None
    torch.set_rng_state(supervised_rng)
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=settings['weight_decay'])
    y = torch.tensor(np.asarray(labels, np.float32))
    if validation is not None:
        vi, vt = tensors(validation[0]); vy = np.asarray(validation[1], int)
        if len(np.unique(vy)) != 2: raise ValueError('AP checkpoint tail requires both classes')
    history, best, best_epoch, stale = [], float('inf'), 1, 0
    for epoch in range(1, epochs+1):
        net.train(); losses = []
        for batch in torch.randperm(len(y)).split(settings['batch_size']):
            optimizer.zero_grad(set_to_none=True)
            loss = F.binary_cross_entropy_with_logits(net([x[batch] for x in images], tab[batch]), y[batch])
            if not torch.isfinite(loss): raise ValueError('Nonfinite loss')
            loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), settings['gradient_clip'], error_if_nonfinite=True)
            optimizer.step(); losses.append(float(loss.detach())*len(batch))
        entry = dict(epoch=epoch, train_bce=sum(losses)/len(y))
        if epoch == 1: entry["pretraining"] = pretext
        if validation is not None:
            net.eval()
            with torch.inference_mode(): p = torch.sigmoid(net(vi, vt)).numpy().astype(float)
            bce, ap = float(log_loss(vy, p, labels=[0, 1])), float(average_precision_score(vy, p))
            entry.update(early_tail_bce=bce, early_tail_ap=ap)
            score = bce if criterion == 'bce' else -ap
            if score < best-settings['min_delta']:
                best, best_epoch, stale = score, epoch, 0
            else: stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings['min_epochs'] and stale >= settings['patience']: break
    return {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}, best_epoch if validation is not None else epochs, history


def fit(packs, data, indices, spec, settings):
    indices = np.asarray(indices, int)
    if not len(indices) or not data.trade_date.iloc[indices].is_monotonic_increasing:
        raise ValueError('Unordered training')
    t = {**settings['training'], 'ssl': spec['pretrain'], 'pretraining': settings['pretraining']}
    n = max(t['early_tail_minimum'], int(np.ceil(len(indices)*t['early_tail_fraction'])))
    first, tail = indices[:-(n+t['gap'])], indices[-n:]
    if len(first) < 20: raise ValueError('Insufficient early training')
    labels = data.target_up.to_numpy(int)
    early = Transform(spec, settings).fit(packs, data, first)
    early_x, valid_x = early.transform(packs, data, first), early.transform(packs, data, tail)
    epochs, curves = [], []
    for seed in settings['seeds']:
        _, epoch, curve = train(early_x, labels[first], early.layouts, t, seed, t['max_epochs'], spec['criterion'], (valid_x, labels[tail]))
        epochs.append(epoch); curves.append(curve)
    prep = Transform(spec, settings).fit(packs, data, indices)
    values = prep.transform(packs, data, indices)
    states = []
    for seed, epoch in zip(settings['seeds'], epochs):
        state, _, _ = train(values, labels[indices], prep.layouts, t, seed, epoch, spec['criterion'])
        states.append(state)
    evidence = dict(training_end=prep.fit_dates[-1], training_rows=len(indices), normalizer_dates=prep.fit_dates,
                    early_normalizer_dates=early.fit_dates, early_tail_start=str(data.trade_date.iloc[tail[0]].date()),
                    seeds=settings['seeds'], selected_epochs=epochs, early_curves=curves, criterion=spec['criterion'],
                    views=spec['views'], pretraining_dates=prep.fit_dates if spec['pretrain'] else [], early_pretraining_dates=early.fit_dates if spec['pretrain'] else [], parameters=sum(v.numel() for v in states[0].values()))
    model = Fitted(prep, states, evidence)
    evidence['train_resubstitution_NOT_FORECAST'] = diagnostics(labels[indices], model.predict(packs, data, indices))
    evidence['train_prior_probability'] = float(labels[indices].mean())
    return model
