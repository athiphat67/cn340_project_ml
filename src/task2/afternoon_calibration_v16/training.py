"""Fit first inner block, choose on second, refit head on both before outer."""
import numpy as np
from src.task2.afternoon_v2.selection import choose_threshold, candidate_rank
from .data import arrays
from .model import evidence, fit_head


def predict_scores(rows, spec, head):
    p, prior = arrays(rows, spec['members'])
    return p[:, 0] if head is None else head.predict_proba(evidence(p, prior))[:, 1]


def select(rows, settings):
    first, later = rows[rows.inner_fold.eq(1)], rows[rows.inner_fold.eq(2)]
    if first.trade_date.max() >= later.trade_date.min():
        raise ValueError('Invalid meta chronology')
    choices, traces, heads = [], [], {}
    for spec in settings['candidates']:
        name = spec['id']
        if spec['C'] is None:
            early = full = None
        else:
            p, prior = arrays(first, spec['members'])
            early = fit_head(evidence(p, prior), first.target_up, spec['C'])
            p, prior = arrays(rows, spec['members'])
            full = fit_head(evidence(p, prior), rows.target_up, spec['C'])
        probability = predict_scores(later, spec, early)
        choice = choose_threshold(later.target_up.to_numpy(), probability, settings['thresholds'], [len(later)], 0)
        choice['id'] = name
        choices.append(choice); heads[name] = full
        def state(h):
            return None if h is None else dict(mean=h[0].mean_.tolist(), scale=h[0].scale_.tolist(),
                        coefficients=h[-1].coef_.tolist(), intercept=h[-1].intercept_.tolist())
        traces.append(dict(id=name, meta_train_dates=first.trade_date.dt.strftime('%Y-%m-%d').tolist(),
                           selection_dates=later.trade_date.dt.strftime('%Y-%m-%d').tolist(),
                           refit_dates=rows.trade_date.dt.strftime('%Y-%m-%d').tolist(),
                           early_head=state(early), refit_head=state(full),
                           selection_probabilities=probability.tolist()))
    winner = max(choices, key=candidate_rank)
    return dict(selected=winner, candidates=choices,
                selected_policy=winner['id'] if winner['inner_metrics']['delta_accuracy'] > 0 else 'always_not_up',
                selection_max_date=str(rows.trade_date.max().date()), traces=traces), heads
