"""Verify V3 artifacts and deterministically replay the primary nested OOF predictions."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from .features import profile_columns
from .models import final_odd_probability, fit
from .validation import _scenario_train, select


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    output = root / 'result/task1/task1-pooled-flip-v3'
    dataset = root / 'data/processed/task1-pooled-flip-v3'
    config = json.loads((output / 'frozen_config.json').read_text(encoding='utf-8'))
    run_manifest = json.loads((output / 'run_manifest.json').read_text(encoding='utf-8'))
    data_manifest = json.loads((dataset / 'manifest.json').read_text(encoding='utf-8'))
    checks: list[str] = []

    def check(condition: bool, name: str) -> None:
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    for name, expected in run_manifest['source_sha256'].items():
        check(sha256(Path(__file__).parent / name) == expected, f'frozen training source {name}')
    check(sha256(dataset / 'manifest.json') == run_manifest['dataset_manifest_sha256'], 'frozen dataset manifest')
    for name, expected in data_manifest['outputs'].items():
        check(sha256(dataset / name) == expected, f'dataset checksum {name}')
    check(data_manifest['label_audit']['primary_exact_price_fraction'] == 1.0, 'primary daily source exact match')
    check(min(x['parity_agreement_fraction'] for x in data_manifest['label_audit']['minute_close_comparison']) >= .99,
          'all auxiliary daily/minute parity agreement at least 99 percent')

    frame = pd.read_parquet(dataset / 'features.parquet')
    check((frame.trade_date < pd.Timestamp(config['sealed_start'])).all(), 'sealed rows excluded')
    check((frame.max_used_end <= frame.cutoff).all(), 'all model features available by cutoff')
    check(np.array_equal(frame.flip_target.to_numpy(dtype=int),
                         frame.target.to_numpy(dtype=int) ^ frame.cutoff_parity.to_numpy(dtype=int)), 'flip target identity')
    for symbol, part in frame.groupby('symbol'):
        expected = part.flip_target.shift(1).rolling(20, min_periods=5).mean()
        check(np.allclose(part.prior_flip_20, expected, equal_nan=True), f'{symbol} history shifted before rolling')

    oof = pd.read_csv(output / 'oof_predictions.csv', parse_dates=['trade_date'])
    locked = pd.read_csv(output / 'locked_evaluation_dates.csv', parse_dates=['trade_date'])
    outer = pd.read_csv(output / 'locked_outer_folds.csv', parse_dates=['train_end'])
    selections = pd.read_csv(output / 'selections.csv')
    search = pd.read_csv(output / 'inner_search.csv')
    inner = pd.read_csv(output / 'inner_fold_ledger.csv', parse_dates=['inner_train_end', 'inner_valid_start'])
    check(len(inner) == 2016, 'all 2016 inner fits recorded')
    check((inner.inner_train_end < inner.inner_valid_start).all(), 'all inner fits chronological')
    for (symbol, fold, inner_fold), part in inner.groupby(['symbol', 'fold', 'inner_fold']):
        check(part[['inner_valid_start', 'inner_valid_end', 'inner_valid_rows']].drop_duplicates().shape[0] == 1,
              f'{symbol}/{fold}/{inner_fold} common validation dates')
    for symbol in config['primary_symbols']:
        dates = locked.loc[locked.symbol == symbol, 'trade_date']
        check(len(dates) == 300 and dates.nunique() == 300, f'{symbol} 300 unique locked dates')
        for scenario, part in oof.loc[oof.symbol == symbol].groupby('scenario'):
            check(part.trade_date.sort_values().reset_index(drop=True).equals(dates.sort_values().reset_index(drop=True)),
                  f'{symbol}/{scenario} exact locked OOF cohort')

    specs = {item['name']: item for item in config['models']}
    scenarios = {item['name']: item for item in config['scenarios']}
    replay_errors = []
    with threadpool_limits(limits=1):
        for chosen in selections.loc[(selections.selection == 'nested_joint') & (selections.fold >= 0)].itertuples():
            candidates = search.loc[(search.symbol == chosen.symbol) & (search.fold == chosen.fold)].to_dict('records')
            expected = select(candidates)
            check((chosen.scenario, chosen.model) == (expected['scenario'], expected['model']),
                  f'{chosen.symbol}/{chosen.fold} inner-only joint choice')
            scenario = scenarios[chosen.scenario]
            end = outer.loc[(outer.symbol == chosen.symbol) & (outer.fold == chosen.fold), 'train_end'].item()
            train = _scenario_train(frame, scenario, chosen.symbol, end, config)
            target_column = 'flip_target' if scenario['target'] == 'flip' else 'target'
            model, converged = fit(specs[chosen.model], config['seed'], train,
                                   profile_columns(scenario['profile']), target_column)
            observed = oof.loc[(oof.symbol == chosen.symbol) & (oof.fold == chosen.fold)
                               & (oof.scenario == 'nested_joint')].sort_values('trade_date')
            test = frame.loc[(frame.symbol == chosen.symbol) & frame.trade_date.isin(observed.trade_date)].sort_values('trade_date')
            check(train.trade_date.max() < test.trade_date.min(), f'{chosen.symbol}/{chosen.fold} outer chronology')
            check(converged, f'{chosen.symbol}/{chosen.fold} replay converged')
            probability = final_odd_probability(model, test, profile_columns(scenario['profile']), scenario['target'])
            error = float(np.max(np.abs(probability - observed.probability_odd.to_numpy())))
            check(error < 1e-12, f'{chosen.symbol}/{chosen.fold} deterministic OOF replay')
            check(np.array_equal(test.target.to_numpy(), observed.target.to_numpy()), f'{chosen.symbol}/{chosen.fold} target match')
            replay_errors.append(error)
    sample_audit = json.loads((dataset / 'set_tick_sample_audit.json').read_text(encoding='utf-8'))
    check(sample_audit['status'] == 'PARSER_SAMPLE_PASS', 'official sample parser pass')
    check(sample_audit['json_parse_errors'] == 0 and sample_audit['invalid_book_updates'] == 0,
          'official sample parsing and book updates valid')
    write_json(output / 'verification.json', {'passed': True, 'check_count': len(checks), 'checks': checks,
        'maximum_oof_probability_replay_error': max(replay_errors), 'sealed_test_scored': False,
        'audit_source_sha256': sha256(Path(__file__)),
        'note': 'verify.py and set_tick_sample.py are post-training audit tools and are not model-selection sources.'})
    print(f'{len(checks)} V3 checks passed; max probability replay error={max(replay_errors):.3g}')


if __name__ == '__main__':
    main()
