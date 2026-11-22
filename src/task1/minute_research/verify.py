"""Independent artifact audit and deterministic OOF replay; no sealed reads."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from .data import read_development, sha256, write_json
from .features import columns
from .models import fit_model
from .predict import predict_research
from .validation import select_candidate


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    output = root / 'result/task1/task1-minute-controlled-v1'
    config = json.loads((output / 'frozen_config.json').read_text(encoding='utf-8'))
    manifest = json.loads((root / config['dataset_output'] / 'manifest.json').read_text(encoding='utf-8'))
    run_manifest = json.loads((output / 'run_manifest.json').read_text(encoding='utf-8'))
    dataset = root / config['dataset_output']
    checks = []

    def check(condition, name):
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    for name, digest in run_manifest['source_sha256'].items():
        check(sha256(Path(__file__).parent / name) == digest, f'frozen training source: {name}')
    for name, metadata in {**manifest['outputs'], **manifest['feature_outputs']}.items():
        check(sha256(dataset / name) == metadata['sha256'], f'dataset checksum: {name}')
    check(sha256(dataset / 'manifest.json') == run_manifest['dataset_manifest_sha256'], 'frozen dataset manifest')
    features = {arm: pd.read_parquet(dataset / f'features_{arm}.parquet') for arm in config['arms']}
    daily = pd.read_parquet(dataset / 'daily_development.parquet')
    check(daily.previous_close.equals(daily.groupby('symbol').close.shift(1)), 'daily context is exactly one-day lag')
    check(daily.previous_parity.equals(daily.groupby('symbol').target.shift(1)), 'daily parity is exactly one-day lag')
    for arm, frame in features.items():
        check((frame.trade_date < pd.Timestamp(config['sealed_start'])).all(), f'{arm} sealed exclusion')
        check((frame.max_used_end <= frame.cutoff).all(), f'{arm} cutoff availability')
        joined = frame.merge(daily[['symbol', 'trade_date', 'target', 'previous_close', 'previous_parity']], on=['symbol', 'trade_date'], suffixes=('', '_daily'), validate='one_to_one')
        for field in ('target', 'previous_close', 'previous_parity'):
            check(np.allclose(joined[field], joined[field+'_daily'], equal_nan=True), f'{arm} official {field}')
    oof = pd.read_csv(output / 'oof_predictions.csv', parse_dates=['trade_date'])
    ledger = pd.read_csv(output / 'locked_outer_folds.csv', parse_dates=['train_end'])
    selections = pd.read_csv(output / 'selections.csv')
    search = pd.read_csv(output / 'inner_search.csv')
    inner = pd.read_csv(output / 'inner_fold_ledger.csv', parse_dates=['inner_train_end', 'inner_valid_start', 'inner_valid_end'])
    check(len(inner) == 1620, 'all 1620 planned inner fits recorded')
    check((inner.inner_train_end < inner.inner_valid_start).all(), 'all inner folds chronological')
    for (_, fold), group in inner.groupby(['symbol', 'fold']):
        for _, sub in group.groupby('inner_fold'):
            check(sub[['inner_valid_start', 'inner_valid_end', 'inner_valid_rows']].drop_duplicates().shape[0] == 1, f'fold {fold} identical inner evaluation across candidates')
    specs = {s['name']: s for s in config['models']}
    replay_errors = []
    with threadpool_limits(limits=1):
        for selected in selections.loc[(selections.selection == 'nested_joint') & (selections.fold >= 0)].itertuples():
            expected = select_candidate(search.loc[(search.symbol == selected.symbol) & (search.fold == selected.fold)].to_dict('records'))
            check((selected.scenario, selected.model) == (expected['scenario'], expected['model']), f'{selected.symbol}/{selected.fold} inner-only selection replay')
            end = ledger.loc[(ledger.symbol == selected.symbol) & (ledger.fold == selected.fold), 'train_end'].item()
            frame = features[selected.arm].loc[features[selected.arm].symbol == selected.symbol].sort_values('trade_date')
            train = frame.loc[(frame.trade_date >= pd.Timestamp(config['history_starts'][selected.history])) & (frame.trade_date <= end)]
            observed = oof.loc[(oof.symbol == selected.symbol) & (oof.fold == selected.fold) & (oof.scenario == 'nested_joint')].sort_values('trade_date')
            test = frame.set_index('trade_date', drop=False).loc[observed.trade_date]
            check(train.trade_date.max() < test.trade_date.min(), f'{selected.symbol}/{selected.fold} outer chronology')
            model, converged = fit_model(specs[selected.model], config['seed'], train, columns(selected.profile))
            check(converged, f'{selected.symbol}/{selected.fold} replay convergence')
            error = float(np.max(np.abs(model.predict_proba(test[columns(selected.profile)])[:,1] - observed.probability_odd.to_numpy())))
            check(error < 1e-12, f'{selected.symbol}/{selected.fold} deterministic probability replay')
            check(np.array_equal(test.target.to_numpy(), observed.target.to_numpy()), f'{selected.symbol}/{selected.fold} OOF official targets')
            replay_errors.append(error)
    raw = read_development(root / config['source_1m'], config)
    smoke = []
    for symbol in config['symbols']:
        bundle = joblib.load(output / f'{symbol}_research_model.joblib')
        date = pd.Timestamp('2026-06-11')
        past = daily.loc[daily.trade_date < date, ['symbol', 'trade_date', 'source', 'close']]
        result, replay = predict_research(bundle, raw, past, symbol=symbol, trade_date='2026-06-11')
        cached = features[bundle['selection']['arm']].loc[(features[bundle['selection']['arm']].symbol == symbol) & (features[bundle['selection']['arm']].trade_date == date)]
        check(np.allclose(replay[bundle['features']], cached[bundle['features']], equal_nan=True), f'{symbol} target-free inference feature parity')
        poisoned = raw.loc[(raw.symbol == symbol) & (raw.trade_date == date)].copy()
        after = poisoned.bar_end > date.tz_localize('Asia/Bangkok') + pd.Timedelta('15:45:00')
        poisoned.loc[after, ['open', 'high', 'low', 'close']] = -999
        second, _ = predict_research(bundle, poisoned, past, symbol=symbol, trade_date='2026-06-11')
        check(result['probability_odd'] == second['probability_odd'], f'{symbol} post-cutoff poisoned inference invariant')
        smoke.append(result)
    pd.DataFrame(smoke).to_csv(output / 'prediction_smoke.csv', index=False)
    write_json(output / 'verification.json', {'passed': True, 'check_count': len(checks), 'checks': checks,
               'max_probability_replay_error': max(replay_errors), 'sealed_test_scored': False,
               'prediction_smoke_note': 'In-sample schema/availability verification only; NOT an accuracy evaluation.',
               'post_training_audit_sources': {name: sha256(Path(__file__).parent / name) for name in ['verify.py', 'predict.py']}})
    print(f'{len(checks)} artifact checks passed; max OOF replay error={max(replay_errors):.3g}')


if __name__ == '__main__':
    main()
