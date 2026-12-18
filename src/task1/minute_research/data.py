"""Immutable-input dataset construction and explicit availability guards."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from ..target import close_tick_parity, tick_index


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str), encoding='utf-8')


def read_development(path: Path, config: dict) -> pd.DataFrame:
    """Push date/symbol predicates into Arrow; do not materialize sealed rows."""
    predicate = ((ds.field('trade_date') >= pd.Timestamp(config['development_start']))
                 & (ds.field('trade_date') < pd.Timestamp(config['sealed_start']))
                 & ds.field('symbol').isin(config['symbols']))
    frame = ds.dataset(path, format='parquet').to_table(filter=predicate).to_pandas()
    frame['trade_date'] = pd.to_datetime(frame['trade_date']).dt.normalize()
    if frame.empty or (frame.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Empty development data or sealed boundary violation')
    return frame


def available(frame: pd.DataFrame, cutoff: str) -> pd.DataFrame:
    ends = pd.to_datetime(frame['bar_end'])
    deadline = pd.to_datetime(frame['trade_date']).dt.tz_localize('Asia/Bangkok') + pd.Timedelta(cutoff + ':00')
    return frame.loc[ends <= deadline].copy()


def validate_minutes(frame: pd.DataFrame) -> None:
    if frame.duplicated(['symbol', 'timestamp']).any():
        raise ValueError('Duplicate minute timestamps')
    if not ((frame.bar_end - frame.timestamp) == pd.Timedelta(minutes=1)).all():
        raise ValueError('Unexpected minute duration')
    if (frame.timestamp.dt.second != 0).any() or (frame.timestamp.dt.microsecond != 0).any():
        raise ValueError('Off-grid minute timestamps')
    if not (frame.timestamp.dt.tz_localize(None).dt.normalize() == frame.trade_date).all():
        raise ValueError('Local date mismatch')
    prices = frame[['open', 'high', 'low', 'close']]
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
        raise ValueError('Invalid OHLC')
    if ((frame.high < prices.max(axis=1)) | (frame.low > prices.min(axis=1))).any():
        raise ValueError('OHLC ordering violation')
    for price in pd.unique(prices.to_numpy().ravel()):
        tick_index(price)  # Decimal-based validation; never round bad source prices.
    activity = frame[['volume', 'tick_volume', 'spread']]
    if not np.isfinite(activity.to_numpy()).all() or (activity < 0).any().any():
        raise ValueError('Invalid broker activity fields')


def resample_minutes(frame: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Aggregate observed rows only; retain missing-minute counts, never fill gaps."""
    if minutes not in (1, 5, 10):
        raise ValueError('Only approved 1/5/10 minute resolutions')
    source = frame.sort_values(['symbol', 'timestamp']).copy()
    source['bucket'] = source.timestamp.dt.floor(f'{minutes}min')
    result = source.groupby(['symbol', 'trade_date', 'bucket'], observed=True).agg(
        open=('open', 'first'), high=('high', 'max'), low=('low', 'min'), close=('close', 'last'),
        volume=('volume', 'sum'), tick_volume=('tick_volume', 'sum'), spread=('spread', 'max'),
        observed_minutes=('timestamp', 'size'), first_source_end=('bar_end', 'min'),
        last_source_end=('bar_end', 'max'),
    ).reset_index().rename(columns={'bucket': 'timestamp'})
    result['bar_end'] = result.timestamp + pd.Timedelta(minutes=minutes)
    result['bar_minutes'] = minutes
    result['fully_observed'] = result.observed_minutes == minutes
    if (result.last_source_end > result.bar_end).any():
        raise ValueError('Resample source extends past bar end')
    return result


def build_dataset(config: dict, root: Path) -> tuple[dict[int, pd.DataFrame], pd.DataFrame, dict]:
    output = root / config['dataset_output']
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / 'config.json', config)
    source = read_development(root / config['source_1m'], config)
    validate_minutes(source)
    quality = {
        'development_rows_before_intraday_filter': len(source),
        'source_timezone_null_rows': int(source.source_timezone.isna().sum()),
        'inherited_timezone_verified_not_independent': True,
        'incomplete_source_rows': int((~source.is_complete).sum()),
        'warnings': ['Timestamp-start semantics and timezone remain provisional.',
                     'Missing minutes can be no activity or missing data; not distinguishable.',
                     'Broker volume/tick_volume/spread are not verified exchange trade/book data.'],
    }
    source = available(source, '15:45')
    bars = {minutes: resample_minutes(source, minutes) for minutes in (1, 5, 10)}
    supplied = available(read_development(root / config['source_5m'], config), '15:45')
    rebuilt = available(bars[5], '15:45')
    check = rebuilt.merge(supplied, on=['symbol', 'timestamp'], suffixes=('_new', '_supplied'), how='outer', indicator=True, validate='one_to_one')
    mismatches = {field: int((~np.isclose(check[field + '_new'], check[field + '_supplied'], rtol=0, atol=1e-9, equal_nan=False)).sum())
                  for field in ['open', 'high', 'low', 'close', 'volume', 'tick_volume', 'spread']}
    quality['provided_5m_comparison'] = {'rows': len(check), 'unmatched': int((check._merge != 'both').sum()), 'mismatches': mismatches}
    # Supplied 5m is an audit comparator only, never an input to controlled features.
    daily = read_development(root / config['daily'], config)
    daily = daily.loc[daily.source == config['target_source']].sort_values(['symbol', 'trade_date']).copy()
    if daily.duplicated(['symbol', 'trade_date']).any():
        raise ValueError('Ambiguous official daily labels')
    daily['target'] = [close_tick_parity(p, trade_date=d) for p, d in zip(daily.close, daily.trade_date)]
    daily['previous_close'] = daily.groupby('symbol').close.shift(1)
    daily['previous_parity'] = daily.groupby('symbol').target.shift(1)
    outputs = {}
    for minutes, frame in bars.items():
        name = f'bars_{minutes}m.parquet'
        frame.to_parquet(output / name, index=False)
        outputs[name] = {'rows': len(frame), 'partial_bars': int((~frame.fully_observed).sum()), 'sha256': sha256(output / name)}
    daily.to_parquet(output / 'daily_development.parquet', index=False)
    manifest = {'status': 'PROVISIONAL_RESEARCH_ONLY', 'sealed_test_materialized_or_scored': False,
                'development_start': config['development_start'], 'end_exclusive': config['sealed_start'],
                'inputs_sha256': {key: sha256(root / config[key]) for key in ['source_1m', 'source_5m', 'daily']},
                'hashing_note': 'Whole-file integrity hashes may read bytes from sealed-containing files; no sealed rows are materialized for analysis.',
                'outputs': outputs, 'quality': quality}
    write_json(output / 'manifest.json', manifest)
    return bars, daily, manifest
