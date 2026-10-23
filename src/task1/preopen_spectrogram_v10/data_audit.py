"""Read-only old-history QA; no old rows are ever admitted into model packs."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from ..preopen_cnn.data import sha256


def scalar(dataset, value):
    dtype = dataset.schema.field('trade_date').type
    value = pd.Timestamp(value)
    return pa.scalar(value.date() if pa.types.is_date(dtype) else value.to_pydatetime(), type=dtype)


def older_predicate(dataset, settings):
    return ((ds.field('trade_date') >= scalar(dataset, settings['start']))
            & (ds.field('trade_date') < scalar(dataset, settings['end_exclusive'])))


def compare_old_frames(minute, official):
    if minute.empty:
        return {'rows': 0, 'dates': 0, 'price_range_conflict_dates': [], 'unmatched_minute_dates': [],
                'source_timezone_non_null': 0, 'provider_timezone_verified_flags': 0}
    minute = minute.copy(); official = official.copy()
    minute['trade_date'] = pd.to_datetime(minute.trade_date); official['trade_date'] = pd.to_datetime(official.trade_date)
    for frame in [minute, official]:
        for column in ['high', 'low']:
            frame[column] = frame[column].astype(float)
        if not np.isfinite(frame[['high', 'low']].to_numpy()).all():
            raise ValueError('Nonfinite historical audit price')
    if official.trade_date.duplicated().any():
        raise ValueError('Ambiguous official daily date in history audit')
    agg = minute.groupby('trade_date').agg(minute_high=('high', 'max'), minute_low=('low', 'min'))
    daily = official.set_index('trade_date'); joined = agg.join(daily[['high', 'low']], how='inner')
    bad = (joined.minute_high > joined.high+1e-8) | (joined.minute_low < joined.low-1e-8)
    return {'rows': len(minute), 'dates': len(agg), 'matched_daily_dates': len(joined),
        'price_range_conflict_dates': list(joined.index[bad].strftime('%Y-%m-%d')),
        'unmatched_minute_dates': list(agg.index.difference(daily.index).strftime('%Y-%m-%d')),
        'source_timezone_non_null': int(minute.source_timezone.notna().sum()),
        'provider_timezone_verified_flags': int(minute.timezone_verified.sum())}


def audit_inputs(config):
    settings = config['data_audit']
    if pd.Timestamp(settings['end_exclusive']) > pd.Timestamp(config['histories']['recent']):
        raise ValueError('Old-history QA cannot reach Development labels')
    daily_path = Path(config['daily_path'])
    if sha256(daily_path) != config['daily_sha256']:
        raise ValueError('Historical daily input changed')
    dataset = ds.dataset(daily_path, format='parquet')
    predicate = older_predicate(dataset, settings) & ds.field('symbol').isin(config['symbols']) & (ds.field('interval') == '1d')
    official = dataset.to_table(columns=['symbol', 'trade_date', 'high', 'low'], filter=predicate).to_pandas()
    rows = {}
    for item in config['minute_inputs']:
        if sha256(item['path']) != item['sha256']:
            raise ValueError('Historical minute input changed')
        if item['interval'] != '1m':
            continue
        dataset = ds.dataset(item['path'], format='parquet')
        frame = dataset.to_table(columns=['trade_date', 'timestamp', 'high', 'low', 'source_timezone', 'timezone_verified'],
            filter=older_predicate(dataset, settings)).to_pandas()
        if len(frame) and (pd.to_datetime(frame.trade_date) >= pd.Timestamp(settings['end_exclusive'])).any():
            raise ValueError('Old-history predicate failed')
        rows[item['symbol']] = {**compare_old_frames(frame, official.loc[official.symbol.eq(item['symbol'])]),
            'input_sha256': item['sha256'], 'timestamp_dtype': str(frame.timestamp.dtype)}
    readme = Path(settings['source_readme'])
    return {'status': 'AUDITED_NOT_ADMITTED', 'settings': settings, 'symbols': rows,
        'source_readme_sha256': sha256(readme), 'source_readme_timezone_evidence': 'RAW_TIMEZONE_ABSENT_NORMALIZED_BANGKOK_NOT_PROOF',
        'pre2021_rows_admitted': False, 'sealed_price_rows_loaded': False,
        'timezone_status': config['timezone_status'], 'publication_availability': 'PREVIOUS_EOD_18:00_ASSUMPTION_NOT_PROOF',
        'limitations': ['Range agreement alone does not prove timezone, full calendar, corporate actions or source identity.',
            'No raw corrections, exclusions or history extension are authorized by this report.']}
