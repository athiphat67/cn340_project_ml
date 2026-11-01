"""Chronological early stopping, train-only class weights and independent refit."""
from dataclasses import dataclass
import random
import numpy as np
import torch
from torch.nn import functional as F
from sklearn.metrics import roc_auc_score, average_precision_score, log_loss, brier_score_loss
from .features import Transform
from .model import Network


def diagnostics(y, p):
    y, p = np.asarray(y, int), np.asarray(p, float)
    return dict(n=len(y), up_rate=float(y.mean()),
                roc_auc=float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
                average_precision=float(average_precision_score(y, p)) if y.any() else None,
                brier=float(brier_score_loss(y, p)),
                log_loss=float(log_loss(y, p, labels=[0, 1])),
                probability_quantiles=np.quantile(p, [0, .1, .5, .9, 1]).tolist())


def tensors(values):
    images, sequence = values
    return [torch.as_tensor(x) for x in images], torch.as_tensor(sequence)


def positive_weight(labels, spec, settings):
    y = np.asarray(labels)
    if not 0 < y.sum() < len(y):
        raise ValueError('Both classes required in training')
    return float(np.clip(((y == 0).sum()/y.sum())**settings['training']['weight_exponent'],
                         1., settings['training']['maximum_positive_weight'])) if spec['weighted'] else 1.


def probabilities(net, values):
    net.eval()
    with torch.inference_mode():
        images, seq = tensors(values)
        return torch.sigmoid(net(images, seq)).numpy().astype(float)


def train(prep, values, labels, settings, seed, epochs, validation=None):
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.set_num_threads(settings['cpu_threads']); torch.use_deterministic_algorithms(True)
    images, sequence = tensors(values)
    net = Network(prep, [x.shape[1] for x in images])
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings['learning_rate'], weight_decay=settings['weight_decay'])
    y = torch.tensor(np.asarray(labels, np.float32))
    weight = positive_weight(labels, prep.spec, prep.settings)
    history, best, best_epoch, stale = [], float('inf'), 1, 0
    for epoch in range(1, epochs+1):
        net.train(); losses = []
        for batch in torch.randperm(len(y)).split(settings['batch_size']):
            optimizer.zero_grad(set_to_none=True)
            loss = F.binary_cross_entropy_with_logits(net([x[batch] for x in images], sequence[batch]),
                                                      y[batch], pos_weight=torch.tensor(weight))
            if not torch.isfinite(loss): raise ValueError('Nonfinite loss')
            loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), settings['gradient_clip'], error_if_nonfinite=True)
            optimizer.step(); losses.append(float(loss.detach())*len(batch))
        entry = dict(epoch=epoch, train_weighted_bce=sum(losses)/len(y))
        if validation is not None:
            p = probabilities(net, validation[0])
            # Natural-prevalence BCE is common to all arms; do not reward a prior shift.
            valid = float(log_loss(validation[1], p, labels=[0, 1]))
            entry['early_tail_unweighted_bce'] = valid
            if valid < best-settings['min_delta']:
                best, best_epoch, stale = valid, epoch, 0
            else: stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings['min_epochs'] and stale >= settings['patience']: break
    state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
    return state, best_epoch if validation is not None else epochs, history, weight


@dataclass
class Fitted:
    prep: object
    states: list
    evidence: dict

    def predict(self, packs, data, indices):
        values = self.prep.transform(packs, data, indices)
        result = []
        for state in self.states:
            net = Network(self.prep, [x.shape[1] for x in values[0]])
            net.load_state_dict(state)
            result.append(probabilities(net, values))
        return np.mean(result, axis=0)


def fit(packs, data, indices, spec, settings):
    indices = np.asarray(indices, int)
    if not len(indices) or not data.trade_date.iloc[indices].is_monotonic_increasing:
        raise ValueError('Unordered training')
    t = settings['training']
    n = max(t['early_tail_minimum'], int(np.ceil(len(indices)*t['early_tail_fraction'])))
    first, tail = indices[:-(n+t['gap'])], indices[-n:]
    if len(first) < 20: raise ValueError('Insufficient early training')
    labels = data.target_up.to_numpy(int)
    early = Transform(spec, settings).fit(packs, data, first)
    early_x, valid_x = early.transform(packs, data, first), early.transform(packs, data, tail)
    epochs, curves, early_weights = [], [], []
    for seed in settings['seeds']:
        _, epoch, curve, weight = train(early, early_x, labels[first], t, seed, t['max_epochs'], (valid_x, labels[tail]))
        epochs.append(epoch); curves.append(curve); early_weights.append(weight)
    prep = Transform(spec, settings).fit(packs, data, indices)
    values = prep.transform(packs, data, indices)
    states, weights = [], []
    for seed, epoch in zip(settings['seeds'], epochs):
        state, _, _, weight = train(prep, values, labels[indices], t, seed, epoch)
        states.append(state); weights.append(weight)
    evidence = dict(training_end=prep.fit_dates[-1], training_rows=len(indices), normalizer_dates=prep.fit_dates,
                    early_normalizer_dates=early.fit_dates, early_tail_start=str(data.trade_date.iloc[tail[0]].date()),
                    seeds=settings['seeds'], selected_epochs=epochs, early_curves=curves,
                    early_positive_weights=early_weights, refit_positive_weights=weights,
                    parameters=sum(v.numel() for v in states[0].values()))
    model = Fitted(prep, states, evidence)
    evidence['train_resubstitution_NOT_FORECAST'] = diagnostics(labels[indices], model.predict(packs, data, indices))
    evidence['train_prior_probability'] = float(labels[indices].mean())
    return model
