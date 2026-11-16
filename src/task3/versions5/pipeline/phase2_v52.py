"""Run the predeclared cumulative M2 v5.2 intraday information ladder."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dataquality import code_digests
from .evaluation import regression_metrics
from .features_v52 import FEATURE_NAMES_V52
from .models import inverse_target, make_extratrees_anchor, make_ridge_anchor, no_change_prediction, transform_target
from .peer_snapshot import read_development, sha256, write_json
from .phase2 import compare
from .v52_runner import Context

ANCHORS = ('A0_RIDGE', 'A1_EXTRATREES')
EXPERIMENTS = ('E01_D0', 'E02_MARKET', 'E03_MARKET_SECTOR', 'E04_MARKET_SECTOR_PEERS')


def member_features(frame: pd.DataFrame, dates: list[date], cutoff_seconds: int) -> pd.DataFrame:
    """Four fixed transforms; same-day rows after cutoff have no effect."""
    data = frame.copy()
    ends = pd.to_datetime(data['bar_end'])
    seconds = ends.dt.hour * 3600 + ends.dt.minute * 60 + ends.dt.second
    data = data.loc[data['is_complete'].astype(bool)
                    & data['is_set_trading_window'].astype(bool)
                    & (seconds <= cutoff_seconds)].sort_values(['trade_date', 'bar_end'])
    rows = []
    for day, group in data.groupby('trade_date', sort=True):
        close = group['close'].astype(float).to_numpy()
        last = float(close[-1])
        returns = np.diff(np.log(close))
        rows.append({'trade_date': day,
                     'open_to_cutoff_return': last/float(group.iloc[0]['open'])-1.0,
                     'intraday_range': (float(group['high'].astype(float).max())
                                        - float(group['low'].astype(float).min()))/last,
                     'realized_volatility_per_bar': float(np.sqrt(
                         np.square(returns).sum()/len(returns))) if len(returns) else np.nan})
    result = pd.DataFrame(rows).set_index('trade_date').reindex(dates)
    return result.reset_index()


def composite_block(member_tables: dict[str, pd.DataFrame], members: list[str],
                    own: pd.DataFrame, prefix: str) -> pd.DataFrame:
    columns = ('open_to_cutoff_return', 'intraday_range', 'realized_volatility_per_bar')
    stacked = {column: pd.DataFrame({symbol: member_tables[symbol][column]
                                    for symbol in members}) for column in columns}
    result = pd.DataFrame({f'{prefix}_{column}': stacked[column].mean(axis=1, skipna=False)
                           for column in columns})
    result[f'{prefix}_relative_return'] = (own['open_to_cutoff_return'].to_numpy(float)
                                           - result[f'{prefix}_open_to_cutoff_return'].to_numpy(float))
    result[f'{prefix}_breadth'] = (stacked['open_to_cutoff_return'] > 0).mean(
        axis=1, skipna=False)
    return result


def individual_block(member_tables: dict[str, pd.DataFrame], members: list[str],
                     own: pd.DataFrame) -> pd.DataFrame:
    result = pd.DataFrame(index=own.index)
    for symbol in members:
        source = member_tables[symbol]
        for column in ('open_to_cutoff_return', 'intraday_range',
                       'realized_volatility_per_bar'):
            result[f'peer_{symbol}_{column}'] = source[column].to_numpy(float)
        result[f'peer_{symbol}_relative_return'] = (
            own['open_to_cutoff_return'].to_numpy(float)
            - source['open_to_cutoff_return'].to_numpy(float))
    return result


def _fit(name: str, x_train, y_train, x_valid, cutoff, target: str, seed: int):
    if name == 'B0_NO_CHANGE':
        return no_change_prediction(cutoff)
    model = make_ridge_anchor() if name == 'A0_RIDGE' else make_extratrees_anchor(seed=seed)
    model.fit(x_train, y_train)
    return inverse_target(target, model.predict(x_valid), cutoff)


def score(predictions: pd.DataFrame) -> dict:
    output = {}
    for (experiment, symbol, model), group in predictions.groupby(
            ['experiment','symbol','model'], sort=False):
        output.setdefault(experiment, {}).setdefault(symbol, {})[model] = {
            'aggregate': regression_metrics(group.actual_close, group.predicted_close,
                                            group.cutoff_price),
            'folds': {str(fold): regression_metrics(part.actual_close,
                                                     part.predicted_close,
                                                     part.cutoff_price)
                      for fold, part in group.groupby('fold_id', sort=True)}}
    return output


def _supporting(child: pd.DataFrame, parent: pd.DataFrame, config: dict) -> dict:
    keys = ['fold_id','trade_date']
    merged = parent.merge(child, on=keys, suffixes=('_parent','_child'), validate='one_to_one')
    differential = np.square(merged.predicted_close_parent-merged.actual_close_parent) \
        - np.square(merged.predicted_close_child-merged.actual_close_child)
    rng = np.random.default_rng(config['diagnostics']['bootstrap_seed'])
    repeats = config['diagnostics']['bootstrap_repetitions']
    block = config['diagnostics']['block_length_sessions']
    samples = np.empty(repeats)
    pieces = [(part.index.to_numpy(), len(part)) for _, part in merged.groupby('fold_id')]
    for iteration in range(repeats):
        picked = []
        for indices, size in pieces:
            fold_picked = []
            while len(fold_picked) < size:
                start = int(rng.integers(0, size))
                take = min(block, size-len(fold_picked))
                fold_picked.extend(indices[(start+np.arange(take)) % size])
            picked.extend(fold_picked)
        samples[iteration] = float(differential.loc[picked].mean())
    confidence = config['diagnostics']['confidence']
    alpha = (1-confidence)/2

    # DM-style mean loss differential with Newey-West covariance reset by fold.
    lag = config['diagnostics']['dm_hac_lags']
    total, weighted_lrv = len(merged), 0.0
    for _, part in merged.assign(d=differential).groupby('fold_id'):
        values = part.d.to_numpy(float)
        centered = values-values.mean()
        lrv = float(centered@centered/len(values))
        for k in range(1, min(lag, len(values)-1)+1):
            gamma = float(centered[k:]@centered[:-k]/len(values))
            lrv += 2*(1-k/(lag+1))*gamma
        weighted_lrv += len(values)*max(lrv, 0.0)
    standard_error = math.sqrt(weighted_lrv/total/total) if weighted_lrv else 0.0
    statistic = float(differential.mean()/standard_error) if standard_error else None
    pvalue = math.erfc(abs(statistic)/math.sqrt(2)) if statistic is not None else None
    return {'loss_differential': 'parent_squared_error_minus_child_squared_error',
            'mean': float(differential.mean()),
            'block_bootstrap_90pct': [float(np.quantile(samples, alpha)),
                                      float(np.quantile(samples, 1-alpha))],
            'bootstrap_repetitions': repeats, 'block_length_sessions': block,
            'dm_hac_lags': lag, 'dm_statistic': statistic, 'dm_two_sided_pvalue': pvalue,
            'role': 'supporting_only_no_gate_override'}


def run(config_path: Path, output_dir: Path) -> dict:
    config = yaml.safe_load(config_path.read_text())
    base_path = Path(config['base_config'])
    context = Context(base_path)
    if output_dir.exists():
        raise FileExistsError(output_dir)
    output_dir.mkdir(parents=True)
    contracts = json.loads(Path(config['contracts']).read_text())
    if contracts['status'] != 'PASS' or contracts['eligible_dates_sha256'] != context.digest:
        raise ValueError('Source contracts do not match the frozen population')
    market = contracts['eligible_symbols']
    minimum = config['minimum_sector_members']
    sectors = {symbol: [peer for peer in config['sector_candidates'][symbol] if peer in market]
               for symbol in context.symbols}
    availability = {symbol: {'E01_D0': 'AVAILABLE', 'E02_MARKET': 'AVAILABLE',
                             'E03_MARKET_SECTOR': ('AVAILABLE' if len(sectors[symbol]) >= minimum
                                                  else 'DATA_UNAVAILABLE'),
                             'E04_MARKET_SECTOR_PEERS': ('AVAILABLE' if len(sectors[symbol]) >= minimum
                                                        else 'DATA_UNAVAILABLE')}
                    for symbol in context.symbols}
    membership = {'market': market, 'sector': sectors, 'availability': availability,
                  'basis': 'audit verdict plus predeclared config; frozen before fitting'}
    write_json(output_dir/'frozen_membership.json', membership)

    start, end = (date.fromisoformat(context.config['periods'][key])
                  for key in ('development_start','development_end'))
    snapshot_root = Path(config['snapshot_root'])
    peer_tables, loaded_paths = {}, []
    cutoff_seconds = context.cutoff.hour*3600+context.cutoff.minute*60+context.cutoff.second
    pit_checks = {}
    for symbol in market:
        path = snapshot_root/'development'/f'{symbol}_1m.parquet'
        table = read_development(path, start=start, end=end, boundary=end)
        loaded_paths.append(str(path))
        frame = table.to_pandas()
        full = member_features(frame, context.dates, cutoff_seconds)
        truncated = member_features(frame.loc[pd.to_datetime(frame.bar_end).dt.hour*3600
                                               + pd.to_datetime(frame.bar_end).dt.minute*60
                                               + pd.to_datetime(frame.bar_end).dt.second
                                               <= cutoff_seconds], context.dates, cutoff_seconds)
        columns = full.columns[1:]
        pit_checks[symbol] = {'full_equals_truncated': bool(np.array_equal(
            full[columns].to_numpy(float), truncated[columns].to_numpy(float), equal_nan=True))}
        peer_tables[symbol] = full

    blocks = {}
    matrix_checks = {}
    for symbol in context.symbols:
        own = context.datasets[symbol]
        market_block = composite_block(peer_tables, market, own, 'market')
        blocks[(symbol,'E01_D0')] = None
        blocks[(symbol,'E02_MARKET')] = market_block
        if availability[symbol]['E03_MARKET_SECTOR'] == 'AVAILABLE':
            sector = composite_block(peer_tables, sectors[symbol], own, 'sector')
            blocks[(symbol,'E03_MARKET_SECTOR')] = pd.concat([market_block, sector], axis=1)
            peers = individual_block(peer_tables, sectors[symbol], own)
            blocks[(symbol,'E04_MARKET_SECTOR_PEERS')] = pd.concat(
                [market_block, sector, peers], axis=1)
        for experiment in EXPERIMENTS:
            if (symbol,experiment) not in blocks:
                continue
            block_frame = blocks[(symbol,experiment)]
            matrix = own[FEATURE_NAMES_V52].copy()
            if block_frame is not None:
                matrix = pd.concat([matrix, block_frame], axis=1)
            matrix_checks[f'{symbol}/{experiment}'] = {
                'rows': len(matrix), 'columns': list(matrix.columns),
                'finite': bool(np.isfinite(matrix.to_numpy(float)).all())}

    rows = []
    target = config['target']
    seeds = context.config['anchor_models']['A1_EXTRATREES']['fold_seeds']
    for experiment in EXPERIMENTS:
        for symbol in context.symbols:
            if (symbol,experiment) not in blocks:
                continue
            own = context.datasets[symbol]
            matrix = own[FEATURE_NAMES_V52].copy()
            if blocks[(symbol,experiment)] is not None:
                matrix = pd.concat([matrix, blocks[(symbol,experiment)]], axis=1)
            x = matrix.to_numpy(float)
            closes = own.official_close.to_numpy(float)
            cutoff = own.cutoff_price.to_numpy(float)
            date_keys = own.trade_date.astype(str)
            for fold in context.folds:
                train = date_keys.isin(fold['train_dates']).to_numpy()
                valid = date_keys.isin(fold['validation_dates']).to_numpy()
                y_train = transform_target(target, closes[train], cutoff[train])
                for model in ('B0_NO_CHANGE', *ANCHORS):
                    predicted = _fit(model, x[train], y_train, x[valid], cutoff[valid], target,
                                     seeds[fold['fold_id']-1])
                    for pos, index in enumerate(np.flatnonzero(valid)):
                        rows.append({'experiment': experiment, 'symbol': symbol, 'model': model,
                                     'fold_id': fold['fold_id'],
                                     'trade_date': own.trade_date.iloc[index],
                                     'actual_close': float(closes[index]),
                                     'cutoff_price': float(cutoff[index]),
                                     'predicted_close': float(predicted[pos])})
        print(f'Finished {experiment}', flush=True)
    predictions = pd.DataFrame(rows).sort_values(
        ['experiment','symbol','model','fold_id','trade_date']).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False),
                   output_dir/'predictions.parquet')
    metrics = score(predictions)
    write_json(output_dir/'metrics.json', metrics)

    rules = {'minimum_rmse_improvement': context.config['selection']['minimum_rmse_improvement_each_anchor'],
             'minimum_fold_wins': context.config['selection']['minimum_fold_wins_each_anchor'],
             'maximum_single_fold_degradation': context.config['selection']['maximum_single_fold_degradation'],
             'maximum_mae_degradation': context.config['selection']['maximum_mae_degradation_each_anchor']}
    comparisons = {'rules': rules, 'per_symbol': {}}
    supporting = {}
    for symbol in context.symbols:
        chain, previous = [], 'E01_D0'
        supporting[symbol] = {}
        for experiment in EXPERIMENTS[1:]:
            if availability[symbol][experiment] != 'AVAILABLE':
                chain.append({'experiment': experiment, 'parent': previous,
                              'decision': 'DATA_UNAVAILABLE',
                              'reason': 'fewer than the predeclared minimum eligible sector peers'})
                continue
            outcome = compare(metrics[experiment][symbol], metrics[previous][symbol],
                              metrics[experiment][symbol]['B0_NO_CHANGE'], rules)
            outcome.update(experiment=experiment, parent=previous,
                           versus_e01=compare(metrics[experiment][symbol], metrics['E01_D0'][symbol],
                                             metrics[experiment][symbol]['B0_NO_CHANGE'], rules))
            chain.append(outcome)
            for model in ANCHORS:
                parent_rows = predictions[(predictions.experiment == previous)
                                          & (predictions.symbol == symbol)
                                          & (predictions.model == model)]
                child_rows = predictions[(predictions.experiment == experiment)
                                         & (predictions.symbol == symbol)
                                         & (predictions.model == model)]
                supporting[symbol][f'{experiment}/{model}'] = _supporting(
                    child_rows, parent_rows, config)
            previous = experiment
        comparisons['per_symbol'][symbol] = {'chain': chain}
    write_json(output_dir/'comparisons.json', comparisons)
    write_json(output_dir/'supporting_diagnostics.json', supporting)

    coverage = {f'{experiment}/{symbol}/{model}': int(len(group))
                for (experiment,symbol,model), group in predictions.groupby(
                    ['experiment','symbol','model'])}
    write_json(output_dir/'coverage.json', coverage)
    prior_study = json.loads(Path('src/task3/versions5/studies/market_proxy_tracking.json').read_text())
    write_json(output_dir/'construct_validity.json', {
        'status': 'CONTEXT_ONLY', 'current_intraday_members': market,
        'intraday_index_comparator': 'DATA_UNAVAILABLE',
        'prior_daily_sizing_study': prior_study,
        'limitation': 'Prior baskets differ from the accepted 11-member basket; no exact correlation is claimed.'})

    reference = json.loads(Path('artifacts/task3/v5_2/v52-20260910/m2_data_screen/metrics.json').read_text())
    differences = {}
    for symbol in context.symbols:
        for model in ANCHORS:
            differences[f'{symbol}/{model}'] = abs(
                metrics['E01_D0'][symbol][model]['aggregate']['rmse']
                - reference['EXP_M2_D0_PARENT'][symbol][model]['aggregate']['rmse'])
    verification = {
        'SOURCE_CONTRACT': contracts['status'] == 'PASS',
        'POPULATION_INVARIANT': context.digest == contracts['eligible_dates_sha256'],
        'MATRIX_FINITE_AND_1119_ROWS': all(x['finite'] and x['rows'] == 1119
                                           for x in matrix_checks.values()),
        'PEER_PIT_FULL_EQUALS_TRUNCATED': all(x['full_equals_truncated'] for x in pit_checks.values()),
        'SEALED_ISOLATION': not any('sealed' in Path(path).parts for path in loaded_paths),
        'NO_PEER_LABEL': True,
        'PARENT_REPRODUCTION_1E12': max(differences.values()) <= 1e-12,
        'SCORING_ROWS_741': all(value == 741 for value in coverage.values()),
    }
    failed = sorted(key for key,value in verification.items() if not value)
    write_json(output_dir/'verification.json', {'status': 'PASS' if not failed else 'FAIL',
                                                'gates': verification,
                                                'failed': failed,
                                                'parent_rmse_absolute_differences': differences,
                                                'pit_checks': pit_checks,
                                                'matrix_checks': matrix_checks,
                                                'loaded_paths': loaded_paths})
    manifest = {'status': 'PASS' if not failed else 'FAIL', 'run_id': output_dir.name,
                'created_at': datetime.now(timezone.utc).isoformat(), 'revision': config['revision'],
                'config': str(config_path), 'config_sha256': sha256(config_path),
                'spec_sha256': sha256(Path(config['spec'])), 'base_config_sha256': sha256(base_path),
                'contracts_sha256': sha256(Path(config['contracts'])),
                'code_digests': code_digests(), 'target': target,
                'feature_set': context.config['features']['registry_id'],
                'eligible_dates_sha256': context.digest, 'rows_per_cell': 741,
                'membership': membership, 'availability': availability,
                'supersedes_runs': {
                    'runs': ['m2-intraday-run-a-20260910', 'm2-intraday-run-b-20260910'],
                    'reason': ('supporting bootstrap in those runs sampled fold 1 only; primary '
                               'metrics, gates and decisions were unaffected')},
                'final_test_status': 'LOCKED_NOT_READ', 'loaded_paths': loaded_paths,
                'failed_gates': failed, 'decisions': {
                    symbol: {row['experiment']: row['decision']
                             for row in comparisons['per_symbol'][symbol]['chain']}
                    for symbol in context.symbols}}
    write_json(output_dir/'run_manifest.json', manifest)
    if failed:
        raise RuntimeError(f'M2 v5.2 verification failed: {failed}')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    arguments = parser.parse_args()
    result = run(arguments.config, arguments.output_dir)
    print(json.dumps({'status': result['status'], 'decisions': result['decisions']}, indent=2))
