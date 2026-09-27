"""Development-only readiness audit for Task 3 v5.2 intraday peers."""
from __future__ import annotations

import argparse
import json
from datetime import date, time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dayfacts import MORNING, _classify_pit, _largest_gap, _sec, _segments
from .peer_snapshot import read_development, sha256, write_json

REQUIRED = {'timestamp', 'bar_end', 'trade_date', 'symbol', 'source', 'market',
            'currency', 'interval', 'open', 'high', 'low', 'close', 'volume',
            'tick_volume', 'spread', 'session', 'is_set_trading_window', 'is_complete'}
PRICE = ['open', 'high', 'low', 'close']


def _scalar_values(table: pa.Table, column: str) -> list:
    return sorted(set(table[column].to_pylist()), key=str)


def _session_facts(frame: pd.DataFrame, dates: list[date], cutoff: time,
                   rules: dict) -> pd.DataFrame:
    wanted = set(dates)
    bar_end = pd.to_datetime(frame['bar_end'])
    frame = frame.copy()
    frame['sec'] = bar_end.dt.hour * 3600 + bar_end.dt.minute * 60 + bar_end.dt.second
    frame = frame.loc[frame['is_complete'].astype(bool)
                      & frame['is_set_trading_window'].astype(bool)].sort_values(
                          ['trade_date', 'sec'])
    cut, segments = _sec(cutoff), _segments(cutoff)
    expected = sum((hi - lo) // 60 + 1 for lo, hi in segments)
    groups = {day: group for day, group in frame.groupby('trade_date', sort=True)}
    rows = []
    empty = frame.iloc[:0]
    for day in dates:
        group = groups.get(day, empty)
        pre = group.loc[group['sec'] <= cut]
        grid = pre.loc[np.logical_or.reduce(
            [(pre['sec'] >= lo) & (pre['sec'] <= hi) for lo, hi in segments]
        )] if len(pre) else pre
        rows.append({'trade_date': day, 'bars_pre_cutoff': len(pre),
                     'origin_staleness_minutes': int((cut-pre['sec'].iloc[-1])//60)
                     if len(pre) else None,
                     'first_bar_lateness_minutes': int(max(
                         0, (pre['sec'].iloc[0]-_sec(MORNING[0]))//60)) if len(pre) else None,
                     'largest_internal_gap_minutes': _largest_gap(
                         pre['sec'].to_numpy(), segments) if len(pre) else expected,
                     'minute_fill_ratio': len(grid)/expected,
                     'cutoff_price': float(pre['close'].iloc[-1]) if len(pre) else np.nan})
    facts = pd.DataFrame(rows)
    facts['pit_class'] = facts.apply(_classify_pit, axis=1, rules=rules)
    assert set(facts['trade_date']) == wanted
    return facts


def _schema_invariants(table: pa.Table, symbol: str, interval: str) -> dict:
    missing = sorted(REQUIRED-set(table.column_names))
    if missing:
        return {'passed': False, 'missing_columns': missing}
    frame = table.to_pandas()
    numeric = frame[PRICE+['volume', 'tick_volume', 'spread']].astype(float)
    timestamps = pd.to_datetime(frame['timestamp'])
    bar_ends = pd.to_datetime(frame['bar_end'])
    checks = {
        'null_required': int(frame[list(REQUIRED)].isna().sum().sum()),
        'nonfinite_numeric': int((~np.isfinite(numeric.to_numpy())).sum()),
        'duplicate_timestamp': int(frame.duplicated(['symbol', 'timestamp']).sum()),
        'duplicate_bar_end': int(frame.duplicated(['symbol', 'bar_end']).sum()),
        'whole_row_duplicates': int(frame.duplicated().sum()),
        'ohlc_violations': int(((numeric['low'] > numeric[['open','close']].min(axis=1))
                                | (numeric['high'] < numeric[['open','close']].max(axis=1))
                                | (numeric['low'] > numeric['high'])).sum()),
        'nonpositive_prices': int((numeric[PRICE] <= 0).sum().sum()),
        'negative_volume_fields': int((numeric[['volume','tick_volume']] < 0).sum().sum()),
        'bar_duration_violations': int(((bar_ends-timestamps).dt.total_seconds()
                                        != (60 if interval == '1m' else 300)).sum()),
    }
    expected = {'symbol': [symbol], 'interval': [interval], 'market': ['SET'],
                'currency': ['THB'], 'source': ['metatrader5']}
    scalars = {column: _scalar_values(table, column) for column in expected}
    scalar_ok = scalars == expected
    timezone = str(table.schema.field('bar_end').type.tz)
    hard = all(value == 0 for value in checks.values()) and scalar_ok and timezone == 'Asia/Bangkok'
    return {'passed': hard, 'checks': checks, 'scalars': scalars,
            'timestamp_timezone': timezone,
            'timezone_evidence': 'normalized field metadata; source_timezone is unavailable'}


def _reconcile_5m(one: pd.DataFrame, five: pd.DataFrame) -> dict:
    one = one.copy()
    one['bucket'] = pd.to_datetime(one['timestamp']).dt.floor('5min')
    for col in PRICE+['volume','tick_volume','spread']:
        one[col] = one[col].astype(float)
        five[col] = five[col].astype(float)
    built = one.groupby(['trade_date','bucket'], as_index=False).agg(
        open=('open','first'), high=('high','max'), low=('low','min'), close=('close','last'),
        volume=('volume','sum'), tick_volume=('tick_volume','sum'), spread=('spread','max'))
    actual = five.rename(columns={'timestamp':'bucket'})[
        ['trade_date','bucket',*PRICE,'volume','tick_volume','spread']]
    merged = built.merge(actual, on=['trade_date','bucket'], how='outer', indicator=True,
                         suffixes=('_built','_actual'))
    missing = int((merged['_merge'] != 'both').sum())
    differences = {}
    both = merged['_merge'] == 'both'
    for column in PRICE+['volume','tick_volume','spread']:
        differences[column] = int((~np.isclose(
            merged.loc[both, f'{column}_built'], merged.loc[both, f'{column}_actual'],
            rtol=0, atol=1e-10)).sum())
    return {'passed': missing == 0 and sum(differences.values()) == 0,
            'groups_compared': int(both.sum()), 'unmatched_groups': missing,
            'value_differences': differences}


def _price_basis(one: pd.DataFrame, daily_panel: pd.DataFrame, symbol: str) -> dict:
    atc = one.loc[one['session'] == 'closing_label'].sort_values(
        ['trade_date','bar_end']).groupby('trade_date').tail(1)
    daily = daily_panel.loc[daily_panel['symbol'] == symbol, ['trade_date','close']]
    joined = atc[['trade_date','close']].merge(daily, on='trade_date', suffixes=('_atc','_daily'))
    matches = np.isclose(joined['close_atc'].astype(float), joined['close_daily'].astype(float),
                         rtol=0, atol=1e-10)
    return {'role': 'retrospective_report_only', 'overlap_sessions': len(joined),
            'exact_matches': int(matches.sum()), 'mismatches': int((~matches).sum()),
            'eligibility_effect': 'none'}


def run(config_path: Path) -> dict:
    config = yaml.safe_load(config_path.read_text())
    base = yaml.safe_load(Path(config['base_config']).read_text())
    snapshot_root = Path(config['snapshot_root'])
    snapshot = json.loads((snapshot_root/'snapshot_manifest.json').read_text())
    if snapshot['status'] != 'PASS':
        raise ValueError('Peer snapshot is not PASS')
    start = date.fromisoformat(base['periods']['development_start'])
    end = date.fromisoformat(base['periods']['development_end'])
    dates_table = pq.read_table('data/final_data/task3-v5-pit-snapshot/development/eligible_dates.parquet')
    dates = dates_table['trade_date'].to_pylist()
    digest = __import__('hashlib').sha256('\n'.join(map(str, dates)).encode()).hexdigest()
    expected_digest = json.loads(Path(base['data_quality']['scoring_manifest']).read_text())[
        'eligible_dates_sha256']
    if digest != expected_digest:
        raise ValueError('Frozen eligible-date digest differs')
    daily = pq.read_table(config['daily_development']).to_pandas()
    cutoff = time.fromisoformat(base['prediction']['information_cutoff'])
    rules = base['data_quality']
    output_dir = Path(config['audit_dir'])
    output_dir.mkdir(parents=True, exist_ok=False)
    contracts = {'status': 'PASS', 'revision': config['revision'],
                 'eligible_dates': len(dates), 'eligible_dates_sha256': digest,
                 'development_only': True, 'loaded_paths': [], 'candidates': {}}
    fact_tables = []
    for key, source in sorted(snapshot['sources'].items()):
        if not key.endswith('_1m'):
            continue
        symbol = key[:-3]
        one_path = snapshot_root/'development'/f'{symbol}_1m.parquet'
        five_path = snapshot_root/'development'/f'{symbol}_5m.parquet'
        one = read_development(one_path, start=start, end=end, boundary=end)
        five = read_development(five_path, start=start, end=end, boundary=end)
        contracts['loaded_paths'] += [str(one_path), str(five_path)]
        schema = _schema_invariants(one, symbol, '1m')
        schema5 = _schema_invariants(five, symbol, '5m')
        one_frame, five_frame = one.to_pandas(), five.to_pandas()
        facts = _session_facts(one_frame, dates, cutoff, rules)
        facts.insert(0, 'symbol', symbol)
        fact_tables.append(facts)
        counts = facts['pit_class'].value_counts().to_dict()
        passing = int((facts['pit_class'] == 'OK').sum())
        coverage = passing/len(dates)
        reconcile = _reconcile_5m(one_frame, five_frame)
        basis = _price_basis(one_frame, daily, symbol)
        final_ok = snapshot['sources'][key]['final_dates_complete']
        eligible = schema['passed'] and schema5['passed'] and reconcile['passed'] \
            and passing == len(dates) and final_ok
        contracts['candidates'][symbol] = {
            'verdict': 'ELIGIBLE' if eligible else 'REJECT_GATES',
            'source_1m_sha256': snapshot['sources'][key]['source_sha256'],
            'development_1m_sha256': sha256(one_path),
            'development_5m_sha256': sha256(five_path),
            'schema_1m': schema, 'schema_5m': schema5,
            'pit_sessions': {'required': len(dates), 'passing': passing,
                             'coverage_ratio': round(coverage, 6),
                             'class_counts': counts,
                             'failed_dates': [str(d) for d in facts.loc[
                                 facts['pit_class'] != 'OK', 'trade_date'].head(20)]},
            'five_minute_reconciliation': reconcile,
            'price_basis_diagnostic': basis,
            'final_test_computable_date_attestation': final_ok,
            'field_diagnostics': {
                'zero_real_volume_sessions': int((one_frame.groupby('trade_date')['volume']
                                                   .sum().astype(float) <= 0).sum()),
                'zero_tick_volume_sessions': int((one_frame.groupby('trade_date')['tick_volume']
                                                   .sum().astype(float) <= 0).sum()),
                'spread_distinct_values': int(one_frame['spread'].nunique()),
            },
        }
        print(f'Audited {symbol}: {contracts["candidates"][symbol]["verdict"]} '
              f'({passing}/{len(dates)})', flush=True)
    facts_all = pd.concat(fact_tables, ignore_index=True)
    pq.write_table(pa.Table.from_pandas(facts_all, preserve_index=False),
                   output_dir/'session_facts.parquet')
    contracts['eligible_symbols'] = sorted(
        symbol for symbol, value in contracts['candidates'].items()
        if value['verdict'] == 'ELIGIBLE')
    contracts['rejected_symbols'] = sorted(set(contracts['candidates'])-
                                           set(contracts['eligible_symbols']))
    contracts['status'] = 'PASS' if contracts['eligible_symbols'] else 'FAIL'
    write_json(output_dir/'data_quality_report.json', contracts)
    write_json(Path(config['contracts']), contracts)
    return contracts


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    result = run(parser.parse_args().config)
    raise SystemExit(0 if result['status'] == 'PASS' else 1)
