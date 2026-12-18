"""Nested chronological selection for pooled parity-flip candidates."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..minute_research.validation import fixed_folds
from ..v2.statistics import classification_metrics
from .features import profile_columns
from .models import final_odd_probability, fit


def _inner_boundaries(primary: pd.DataFrame, config: dict) -> list[tuple[pd.Timestamp, pd.DatetimeIndex]]:
    splitter = TimeSeriesSplit(n_splits=config['inner_splits'], gap=config['gap_rows'])
    return [(primary.trade_date.iloc[train[-1]], pd.DatetimeIndex(primary.trade_date.iloc[valid]))
            for train, valid in splitter.split(primary)]


def _scenario_train(frame: pd.DataFrame, scenario: dict, symbol: str, end: pd.Timestamp, config: dict) -> pd.DataFrame:
    start = pd.Timestamp(config['history_starts'][scenario['history']])
    result = frame.loc[(frame.trade_date >= start) & (frame.trade_date <= end)]
    if scenario['scope'] == 'self':
        result = result.loc[result.symbol == symbol]
    elif scenario['scope'] != 'pooled':
        raise ValueError(f"Unknown training scope {scenario['scope']}")
    return result


def _candidate_score(frame: pd.DataFrame, scenario: dict, symbol: str, boundaries: list,
                     spec: dict, config: dict) -> tuple[dict, list[dict]]:
    features = profile_columns(scenario['profile'])
    target_column = 'flip_target' if scenario['target'] == 'flip' else 'target'
    scores, details, converged = [], [], True
    for inner_fold, (end, dates) in enumerate(boundaries):
        train = _scenario_train(frame, scenario, symbol, end, config)
        valid = frame.loc[(frame.symbol == symbol) & frame.trade_date.isin(dates)].sort_values('trade_date')
        if train.trade_date.max() >= valid.trade_date.min() or len(valid) != len(dates):
            raise ValueError('Inner chronology or validation-cohort violation')
        model, okay = fit(spec, config['seed'], train, features, target_column)
        probability = final_odd_probability(model, valid, features, scenario['target'])
        metric = classification_metrics(valid.target, probability, threshold=config['threshold'])
        scores.append(metric); converged &= okay
        details.append({'inner_fold': inner_fold, 'inner_train_rows': len(train),
                        'inner_train_symbols': train.symbol.nunique(), 'inner_train_start': train.trade_date.min(),
                        'inner_train_end': train.trade_date.max(), 'inner_valid_start': valid.trade_date.min(),
                        'inner_valid_end': valid.trade_date.max(), 'inner_valid_rows': len(valid),
                        'converged': okay, **metric})
    return {'inner_balanced_accuracy': float(np.mean([x['balanced_accuracy'] for x in scores])),
            'inner_accuracy': float(np.mean([x['accuracy'] for x in scores])),
            'inner_auc': float(np.mean([x['roc_auc'] for x in scores])),
            'inner_brier': float(np.mean([x['brier_score'] for x in scores])), 'converged': converged}, details


def select(rows: list[dict]) -> dict:
    candidates = [row for row in rows if row['converged'] and np.isfinite(row['inner_balanced_accuracy'])]
    if not candidates:
        raise ValueError('No valid inner candidate')
    return max(candidates, key=lambda row: (row['inner_balanced_accuracy'], row['inner_accuracy'],
        row['inner_auc'], -row['inner_brier'], -row['feature_count'], -row['order']))


def run(frame: pd.DataFrame, config: dict, root: Path, output: Path) -> None:
    cohort, ledger = fixed_folds(root, config)
    cohort.to_csv(output / 'locked_evaluation_dates.csv', index=False)
    ledger.to_csv(output / 'locked_outer_folds.csv', index=False)
    specs = {item['name']: item for item in config['models']}
    searches, inner_rows, selections, predictions = [], [], [], []

    def emit(symbol: str, fold: int, scenario: str, test: pd.DataFrame, probability: np.ndarray):
        for row, p in zip(test.itertuples(), probability):
            predictions.append({'symbol': symbol, 'fold': fold, 'scenario': scenario,
                'trade_date': row.trade_date, 'target': int(row.target), 'cutoff_parity': int(row.cutoff_parity),
                'probability_odd': float(p), 'threshold': config['threshold']})

    with threadpool_limits(limits=1):
        for symbol in config['primary_symbols']:
            symbol_rows = frame.loc[frame.symbol == symbol].sort_values('trade_date')
            expected = pd.DatetimeIndex(cohort.loc[cohort.symbol == symbol, 'trade_date'])
            if not expected.isin(symbol_rows.trade_date).all():
                raise ValueError(f'Missing locked evaluation dates for {symbol}')
            fold_plan = [(int(row.fold), row.train_end) for row in ledger.loc[ledger.symbol == symbol].itertuples()]
            fold_plan.append((-1, frame.trade_date.max()))
            for fold, outer_end in fold_plan:
                final = fold == -1
                inner_primary = symbol_rows.loc[(symbol_rows.trade_date >= pd.Timestamp(config['history_starts']['short']))
                                                & (symbol_rows.trade_date <= outer_end)]
                boundaries = _inner_boundaries(inner_primary, config)
                scenario_winners, fitted = [], {}
                print(f'{symbol} fold={fold}: pooled V3 inner selection', flush=True)
                for scenario_index, scenario in enumerate(config['scenarios']):
                    candidate_rows = []
                    for model_index, spec in enumerate(config['models']):
                        score, detail = _candidate_score(frame, scenario, symbol, boundaries, spec, config)
                        row = {'symbol': symbol, 'fold': fold, 'scenario': scenario['name'],
                            'scope': scenario['scope'], 'target_type': scenario['target'],
                            'profile': scenario['profile'], 'history': scenario['history'], 'model': spec['name'],
                            'feature_count': len(profile_columns(scenario['profile'])),
                            'order': scenario_index * len(config['models']) + model_index, **score}
                        candidate_rows.append(row); searches.append(row)
                        inner_rows.extend([{**row, **item} for item in detail])
                    while True:
                        winner = select(candidate_rows)
                        train = _scenario_train(frame, scenario, symbol, outer_end, config)
                        target_column = 'flip_target' if scenario['target'] == 'flip' else 'target'
                        model, converged = fit(specs[winner['model']], config['seed'], train,
                                               profile_columns(scenario['profile']), target_column)
                        if converged:
                            break
                        winner['converged'] = False
                        winner['outer_refit_rejected'] = True
                    winner = {**winner, 'train_rows': len(train), 'train_symbols': train.symbol.nunique(),
                              'train_start': train.trade_date.min(), 'train_end': train.trade_date.max(),
                              'selection': 'scenario'}
                    scenario_winners.append(winner); selections.append(winner)
                    fitted[scenario['name']] = (model, scenario, train)
                    if not final:
                        dates = pd.DatetimeIndex(cohort.loc[(cohort.symbol == symbol) & (cohort.fold == fold), 'trade_date'])
                        test = symbol_rows.set_index('trade_date', drop=False).loc[dates]
                        probability = final_odd_probability(model, test, profile_columns(scenario['profile']), scenario['target'])
                        emit(symbol, fold, scenario['name'], test, probability)
                    print(f"  {scenario['name']}: {winner['model']} inner_BA={winner['inner_balanced_accuracy']:.4f} train={len(train)}", flush=True)
                    pd.DataFrame(searches).to_csv(output / 'inner_search.csv', index=False)
                    pd.DataFrame(inner_rows).to_csv(output / 'inner_fold_ledger.csv', index=False)
                joint = select(scenario_winners)
                selections.append({**joint, 'selection': 'nested_joint'})
                model, scenario, train = fitted[joint['scenario']]
                if final:
                    joblib.dump({'model': model, 'features': profile_columns(scenario['profile']),
                        'scenario': scenario, 'selection': joint, 'config': config,
                        'status': 'RESEARCH_ONLY_NOT_PROMOTED', 'train_end': str(outer_end.date())},
                        output / f'{symbol}_research_model.joblib')
                else:
                    dates = pd.DatetimeIndex(cohort.loc[(cohort.symbol == symbol) & (cohort.fold == fold), 'trade_date'])
                    test = symbol_rows.set_index('trade_date', drop=False).loc[dates]
                    emit(symbol, fold, 'nested_joint', test,
                         final_odd_probability(model, test, profile_columns(scenario['profile']), scenario['target']))
                    emit(symbol, fold, 'baseline_cutoff', test, test.cutoff_parity.to_numpy(dtype=float))
                pd.DataFrame(selections).to_csv(output / 'selections.csv', index=False)
                pd.DataFrame(predictions).to_csv(output / 'oof_predictions.csv', index=False)
    write_json(output / 'training_complete.json', {'sealed_test_scored': False,
        'primary_workflow': 'nested_joint', 'threshold': config['threshold'], 'models_promoted': False,
        'oof_sha256': sha256(output / 'oof_predictions.csv'),
        'selection_rule': 'inner BA, accuracy, AUC, Brier, feature count, config order'})
