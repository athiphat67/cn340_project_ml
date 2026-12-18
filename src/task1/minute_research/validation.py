"""Model/profile/history selection INSIDE chronological outer training folds."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits

from ..v2.statistics import classification_metrics
from .data import sha256, write_json
from .features import columns
from .models import baseline_probability, fit_model


def fixed_folds(root: Path, config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    reference = root / config['reference_run']
    # Read only dates/fold assignment: legacy OOF outcomes/predictions do not guide this search.
    cohort = pd.read_csv(reference / 'oof_predictions.csv', usecols=['symbol', 'trade_date', 'fold']).drop_duplicates()
    ledger = pd.read_csv(reference / 'fold_search.csv', usecols=['symbol', 'fold', 'train_start', 'train_end', 'test_start', 'test_end']).drop_duplicates()
    for frame, fields in [(cohort, ['trade_date']), (ledger, ['train_start', 'train_end', 'test_start', 'test_end'])]:
        for field in fields:
            frame[field] = pd.to_datetime(frame[field])
    if cohort.duplicated(['symbol', 'trade_date']).any() or ledger.duplicated(['symbol', 'fold']).any():
        raise ValueError('Ambiguous canonical folds')
    if (cohort.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Reference cohort opens sealed Test')
    for row in ledger.itertuples():
        dates = cohort.loc[(cohort.symbol == row.symbol) & (cohort.fold == row.fold), 'trade_date']
        if len(dates) != 60 or dates.min() != row.test_start or dates.max() != row.test_end or row.train_end >= row.test_start:
            raise ValueError('Unexpected canonical chronological fold')
    return cohort.sort_values(['symbol', 'trade_date']), ledger.sort_values(['symbol', 'fold'])


def inner_dates(short_train: pd.DataFrame, config: dict) -> list[tuple[pd.Timestamp, pd.DatetimeIndex]]:
    """Identical inner validation dates for short/medium/long-history candidates."""
    splitter = TimeSeriesSplit(n_splits=config['inner_splits'], gap=config['gap_rows'])
    return [(short_train.trade_date.iloc[tr[-1]], pd.DatetimeIndex(short_train.trade_date.iloc[va]))
            for tr, va in splitter.split(short_train)]


def select_candidate(scores: list[dict]) -> dict:
    valid = [row for row in scores if row['converged'] and np.isfinite(row['inner_balanced_accuracy'])]
    if not valid:
        raise ValueError('No converged candidate in inner validation')
    # Fixed tie-breaking: BA, Brier, smaller feature set, declared candidate order.
    return max(valid, key=lambda r: (r['inner_balanced_accuracy'], -r['inner_brier'], -r['feature_count'], -r['order']))


def evaluate_candidate(train: pd.DataFrame, splits: list, spec: dict, feature_names: list[str], config: dict) -> tuple[dict, list[dict]]:
    metrics, split_rows, converged = [], [], True
    for inner_fold, (end, dates) in enumerate(splits):
        fit = train.loc[train.trade_date <= end]
        valid = train.set_index('trade_date', drop=False).loc[dates]
        if fit.trade_date.max() >= valid.trade_date.min():
            raise ValueError('Inner time leakage')
        model, okay = fit_model(spec, config['seed'], fit, feature_names)
        probability = model.predict_proba(valid[feature_names])[:, 1]
        score = classification_metrics(valid.target, probability, threshold=config['threshold'])
        converged &= okay
        metrics.append(score)
        split_rows.append({'inner_fold': inner_fold, 'inner_train_rows': len(fit), 'inner_train_start': fit.trade_date.min(),
                           'inner_train_end': fit.trade_date.max(), 'inner_valid_start': valid.trade_date.min(),
                           'inner_valid_end': valid.trade_date.max(), 'inner_valid_rows': len(valid), 'converged': okay, **score})
    return {'inner_balanced_accuracy': float(np.mean([m['balanced_accuracy'] for m in metrics])),
            'inner_brier': float(np.mean([m['brier_score'] for m in metrics])), 'converged': converged}, split_rows


def run_validation(features: dict[str, pd.DataFrame], root: Path, output: Path, config: dict) -> None:
    cohort, ledger = fixed_folds(root, config)
    cohort.to_csv(output / 'locked_evaluation_dates.csv', index=False)
    ledger.to_csv(output / 'locked_outer_folds.csv', index=False)
    outputs, searches, inner_ledger, selections = [], [], [], []
    specs = {spec['name']: spec for spec in config['models']}
    baseline_names = ['majority', 'cutoff', 'transition60']

    def emit(symbol, fold, name, frame, probability):
        for date, target, p in zip(frame.trade_date, frame.target, probability):
            outputs.append({'symbol': symbol, 'fold': fold, 'scenario': name, 'trade_date': date,
                            'target': int(target), 'probability_odd': float(p), 'threshold': config['threshold']})

    with threadpool_limits(limits=1):
        for symbol in config['symbols']:
            frames = {arm: frame.loc[frame.symbol == symbol].sort_values('trade_date').reset_index(drop=True) for arm, frame in features.items()}
            expected = pd.DatetimeIndex(cohort.loc[cohort.symbol == symbol, 'trade_date'])
            for arm, frame in frames.items():
                if not expected.isin(frame.trade_date).all():
                    raise ValueError(f'Missing fixed evaluation dates for {symbol}/{arm}')
            folds = [(int(row.fold), row.train_end) for row in ledger.loc[ledger.symbol == symbol].itertuples()]
            # Final research artifact uses the identical INNER selection rule, never the best outer score.
            folds.append((-1, frames['D1'].trade_date.max()))
            for fold, end in folds:
                final = fold == -1
                test_dates = pd.DatetimeIndex(cohort.loc[(cohort.symbol == symbol) & (cohort.fold == fold), 'trade_date'])
                common = frames['D1'].loc[(frames['D1'].trade_date >= pd.Timestamp(config['history_starts']['short'])) & (frames['D1'].trade_date <= end)]
                splits = inner_dates(common, config)
                all_scores, best_by_scenario, cache = [], {}, {}
                print(f'{symbol} fold={fold} train_end={end.date()} inner search starting', flush=True)
                for scenario_index, scenario in enumerate(config['scenarios']):
                    frame = frames[scenario['arm']]
                    train = frame.loc[(frame.trade_date >= pd.Timestamp(config['history_starts'][scenario['history']])) & (frame.trade_date <= end)]
                    feature_names = columns(scenario['profile'])
                    scores = []
                    for model_index, spec in enumerate(config['models']):
                        score, details = evaluate_candidate(train, splits, spec, feature_names, config)
                        row = {'symbol': symbol, 'fold': fold, 'scenario': scenario['name'], 'arm': scenario['arm'],
                               'profile': scenario['profile'], 'history': scenario['history'], 'model': spec['name'],
                               'feature_count': len(feature_names), 'order': scenario_index * len(specs) + model_index, **score}
                        scores.append(row)
                        searches.append(row)
                        inner_ledger.extend([{**row, **detail} for detail in details])
                    # Reject a winner failing to converge on outer training; fallback uses ONLY inner rankings.
                    while True:
                        winner = select_candidate(scores)
                        fitted, converged = fit_model(specs[winner['model']], config['seed'], train, feature_names)
                        if converged:
                            break
                        winner['converged'] = False
                        winner['outer_refit_rejected'] = True
                    all_scores.append(winner)
                    best_by_scenario[scenario['name']] = winner
                    cache[scenario['name']] = (fitted, feature_names, train)
                    selected = {**winner, 'train_rows': len(train), 'train_start': train.trade_date.min(),
                                'train_end': train.trade_date.max(), 'train_odd_rate': float(train.target.mean()), 'selection': 'scenario'}
                    selections.append(selected)
                    if not final:
                        test = frame.set_index('trade_date', drop=False).loc[test_dates]
                        emit(symbol, fold, scenario['name'], test, fitted.predict_proba(test[feature_names])[:, 1])
                    print(f"  {scenario['name']}: {winner['model']} inner_BA={winner['inner_balanced_accuracy']:.4f} n={len(train)}", flush=True)
                    pd.DataFrame(searches).to_csv(output / 'inner_search.csv', index=False)
                    pd.DataFrame(inner_ledger).to_csv(output / 'inner_fold_ledger.csv', index=False)
                joint = select_candidate(all_scores)
                selections.append({**joint, 'selection': 'nested_joint'})
                model, feature_names, train = cache[joint['scenario']]
                if final:
                    joblib.dump({'model': model, 'features': feature_names, 'selection': joint, 'config': config,
                                 'status': 'RESEARCH_ONLY_NOT_PROMOTED', 'train_end': str(end.date())}, output / f'{symbol}_research_model.joblib')
                else:
                    test = frames[joint['arm']].set_index('trade_date', drop=False).loc[test_dates]
                    emit(symbol, fold, 'nested_joint', test, model.predict_proba(test[feature_names])[:, 1])
                # Training-only baseline selection, always D1 cutoff and same short training history.
                baseline_scores = []
                for name in baseline_names:
                    values = []
                    for inner_end, dates in splits:
                        fit = common.loc[common.trade_date <= inner_end]
                        valid = common.set_index('trade_date', drop=False).loc[dates]
                        values.append(classification_metrics(valid.target, baseline_probability(name, fit, valid), threshold=config['threshold']))
                    baseline_scores.append((float(np.mean([v['balanced_accuracy'] for v in values])),
                                            -float(np.mean([v['brier_score'] for v in values])), name))
                baseline = max(baseline_scores)[2]
                selections.append({'symbol': symbol, 'fold': fold, 'selection': 'baseline_selected', 'model': baseline,
                                   'inner_scores': json.dumps(baseline_scores)})
                if not final:
                    test = frames['D1'].set_index('trade_date', drop=False).loc[test_dates]
                    for name in baseline_names:
                        emit(symbol, fold, 'baseline_' + name, test, baseline_probability(name, common, test))
                    emit(symbol, fold, 'baseline_selected', test, baseline_probability(baseline, common, test))
                pd.DataFrame(outputs).to_csv(output / 'oof_predictions.csv', index=False)
                pd.DataFrame(selections).to_csv(output / 'selections.csv', index=False)
    write_json(output / 'training_complete.json', {'sealed_test_scored': False, 'primary_workflow': 'nested_joint',
               'selection_rule': 'inner mean balanced accuracy, then Brier, then fewer features, then config order',
               'fixed_threshold': config['threshold'], 'models_promoted': False,
               'oof_sha256': sha256(output / 'oof_predictions.csv'),
               'note': 'Repeatedly inspected Development is exploratory, not a fresh holdout. Prior-day official close can update features during outer evaluation; model and transition baseline stay fixed per fold.'})
