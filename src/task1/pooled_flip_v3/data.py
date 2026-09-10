"""Build a pre-sealed seven-symbol minute/daily research dataset from user archives."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from ..minute_research.data import resample_minutes, sha256, validate_minutes, write_json
from ..target import close_tick_parity


def _member(archive: zipfile.ZipFile, fragment: str) -> str:
    matches = [name for name in archive.namelist() if fragment in name and name.endswith('.parquet')]
    if len(matches) != 1:
        raise ValueError(f'Expected one archive member for {fragment}, found {matches}')
    return matches[0]


def _filtered_member(archive: zipfile.ZipFile, member: str, *, start: str, end: str,
                     columns: list[str]) -> pd.DataFrame:
    """Extract to private temp, then let Arrow filter before pandas materialization."""
    with tempfile.TemporaryDirectory(prefix='task1-v3-') as directory:
        path = Path(directory) / 'source.parquet'
        path.write_bytes(archive.read(member))
        predicate = ((ds.field('trade_date') >= pd.Timestamp(start))
                     & (ds.field('trade_date') < pd.Timestamp(end)))
        return ds.dataset(path, format='parquet').to_table(filter=predicate, columns=columns).to_pandas()


def _load_archives(config: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    minute_path, daily_path = Path(config['minute_archive']), Path(config['daily_archive'])
    if sha256(minute_path) != config['minute_archive_sha256']:
        raise ValueError('Minute archive SHA-256 mismatch')
    if sha256(daily_path) != config['daily_archive_sha256']:
        raise ValueError('Daily archive SHA-256 mismatch')
    symbols = config['primary_symbols'] + config['auxiliary_symbols']
    minute_frames, daily_frames, members = [], [], {}
    minute_columns = ['timestamp', 'bar_end', 'trade_date', 'symbol', 'source', 'open', 'high', 'low',
                      'close', 'volume', 'tick_volume', 'spread', 'is_complete', 'timezone_verified',
                      'session_verified', 'source_timezone', 'raw_file', 'raw_sha256']
    daily_columns = ['timestamp', 'trade_date', 'symbol', 'source', 'open', 'high', 'low', 'close',
                     'prior', 'volume', 'price_basis', 'trading_method', 'benefit_sign', 'raw_file', 'raw_sha256']
    with zipfile.ZipFile(minute_path) as minute_zip, zipfile.ZipFile(daily_path) as daily_zip:
        if minute_zip.testzip() is not None or daily_zip.testzip() is not None:
            raise ValueError('Archive CRC validation failed')
        for symbol in symbols:
            minute_member = _member(minute_zip, f'/1m/{symbol}_1M_')
            daily_member = _member(daily_zip, f'/{symbol}_1D_')
            members[symbol] = {'minute': minute_member, 'daily': daily_member,
                               'minute_member_sha256': hashlib.sha256(minute_zip.read(minute_member)).hexdigest(),
                               'daily_member_sha256': hashlib.sha256(daily_zip.read(daily_member)).hexdigest()}
            minute_frames.append(_filtered_member(minute_zip, minute_member, start=config['development_start'],
                                                  end=config['sealed_start'], columns=minute_columns))
            daily_frames.append(_filtered_member(daily_zip, daily_member, start=config['development_start'],
                                                 end=config['sealed_start'], columns=daily_columns))
    minute = pd.concat(minute_frames, ignore_index=True)
    daily = pd.concat(daily_frames, ignore_index=True)
    minute['trade_date'] = pd.to_datetime(minute.trade_date).dt.normalize()
    daily['trade_date'] = pd.to_datetime(daily.trade_date).dt.normalize()
    return minute, daily, members


def _label_audit(daily: pd.DataFrame, minute: pd.DataFrame, config: dict, root: Path) -> dict:
    official = pd.read_parquet(root / config['official_primary_daily'])
    official['trade_date'] = pd.to_datetime(official.trade_date).dt.normalize()
    official = official.loc[(official.source == 'setsmart_eod')
                            & (official.trade_date >= pd.Timestamp(config['development_start']))
                            & (official.trade_date < pd.Timestamp(config['sealed_start']))
                            & official.symbol.isin(config['primary_symbols']), ['symbol', 'trade_date', 'close']]
    joined = official.merge(daily[['symbol', 'trade_date', 'close']], on=['symbol', 'trade_date'],
                            suffixes=('_official', '_reference'), validate='one_to_one')
    exact_price = np.isclose(joined.close_official.astype(float), joined.close_reference.astype(float), rtol=0, atol=1e-12)
    official_parity = np.array([close_tick_parity(p, trade_date=d) for p, d in zip(joined.close_official, joined.trade_date)])
    reference_parity = np.array([close_tick_parity(p, trade_date=d) for p, d in zip(joined.close_reference, joined.trade_date)])
    if not exact_price.all() or not np.array_equal(official_parity, reference_parity):
        raise ValueError('Reference daily labels do not exactly match official primary labels')
    deadline = minute.trade_date.dt.tz_localize(config['timezone']) + pd.Timedelta('16:40:00')
    last = minute.loc[minute.bar_end <= deadline].sort_values(['symbol', 'trade_date', 'bar_end']).groupby(
        ['symbol', 'trade_date'], as_index=False).tail(1)[['symbol', 'trade_date', 'close']]
    comparison = daily[['symbol', 'trade_date', 'close']].merge(last, on=['symbol', 'trade_date'],
                                                                 suffixes=('_daily', '_minute'), validate='one_to_one')
    comparison['daily_parity'] = [close_tick_parity(p, trade_date=d) for p, d in zip(comparison.close_daily, comparison.trade_date)]
    comparison['minute_parity'] = [close_tick_parity(p, trade_date=d) for p, d in zip(comparison.close_minute, comparison.trade_date)]
    by_symbol = []
    for symbol, frame in comparison.groupby('symbol'):
        by_symbol.append({'symbol': symbol, 'overlap_rows': len(frame),
                          'exact_close_fraction': float(np.isclose(frame.close_daily.astype(float), frame.close_minute.astype(float), rtol=0, atol=1e-12).mean()),
                          'parity_agreement_fraction': float((frame.daily_parity == frame.minute_parity).mean())})
    if min(row['parity_agreement_fraction'] for row in by_symbol) < .99:
        raise ValueError('Auxiliary daily/minute closing parity agreement below 99%')
    return {'primary_exact_reference_rows': len(joined), 'primary_exact_price_fraction': float(exact_price.mean()),
            'primary_exact_parity_fraction': float((official_parity == reference_parity).mean()),
            'daily_reference_declared_price_basis': sorted(daily.price_basis.dropna().astype(str).unique()),
            'auxiliary_status': 'PROVISIONAL: adjusted-labeled SETSMART reference; validated by primary exact match and >=99% minute-close parity agreement',
            'minute_close_comparison': by_symbol}


def _horizon_predictions(minute: pd.DataFrame, daily: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Development-only feasibility audit; never an input to 15:45 model selection."""
    labels = daily.loc[daily.symbol.isin(config['primary_symbols']), ['symbol', 'trade_date', 'target']]
    rows = []
    for cutoff in ['15:40:00', '15:45:00', '16:00:00', '16:15:00', '16:30:00',
                   '16:34:59', '16:36:00', '16:40:00']:
        deadline = minute.trade_date.dt.tz_localize(config['timezone']) + pd.Timedelta(cutoff)
        last = minute.loc[(minute.bar_end <= deadline) & minute.symbol.isin(config['primary_symbols'])].sort_values(
            ['symbol', 'trade_date', 'bar_end']).groupby(['symbol', 'trade_date'], as_index=False).tail(1)
        last['deadline'] = deadline.loc[last.index].to_numpy()
        last = last.merge(labels, on=['symbol', 'trade_date'], validate='one_to_one')
        last['cutoff'] = cutoff
        last['cutoff_parity'] = [close_tick_parity(p, trade_date=d) for p, d in zip(last.close, last.trade_date)]
        last['staleness_minutes'] = (last.deadline - last.bar_end).dt.total_seconds() / 60
        rows.append(last[['symbol', 'trade_date', 'cutoff', 'target', 'cutoff_parity', 'bar_end', 'staleness_minutes']])
    return pd.concat(rows, ignore_index=True)


def prepare(config: dict, root: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    output = root / config['dataset_output']
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite {output}')
    minute, daily, members = _load_archives(config)
    # Archive schemas mix Decimal and float across symbols. Prices remain
    # source-exact in the immutable ZIP; numeric feature calculations use a
    # common float representation after the Decimal-aware tick audit below.
    from ..target import tick_index
    for price in pd.unique(minute[['open', 'high', 'low', 'close']].to_numpy().ravel()):
        tick_index(price)
    for column in ['open', 'high', 'low', 'close', 'volume', 'tick_volume', 'spread']:
        minute[column] = pd.to_numeric(minute[column], errors='raise').astype(float)
    validate_minutes(minute)
    label_audit = _label_audit(daily, minute, config, root)
    deadline = minute.trade_date.dt.tz_localize(config['timezone']) + pd.Timedelta(config['cutoff'] + ':00')
    minute_cutoff = minute.loc[minute.bar_end <= deadline].copy()
    bars = resample_minutes(minute_cutoff, 1)
    daily = daily.sort_values(['symbol', 'trade_date']).copy()
    daily['target'] = [close_tick_parity(p, trade_date=d) for p, d in zip(daily.close, daily.trade_date)]
    daily['previous_close'] = daily.groupby('symbol').close.shift(1)
    daily['previous_parity'] = daily.groupby('symbol').target.shift(1)
    horizon = _horizon_predictions(minute, daily, config)
    if (daily.trade_date >= pd.Timestamp(config['sealed_start'])).any() or (bars.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Sealed boundary violation')
    output.mkdir(parents=True)
    bars.to_parquet(output / 'bars_1m.parquet', index=False)
    daily.to_parquet(output / 'daily_reference.parquet', index=False)
    horizon.to_parquet(output / 'horizon_predictions.parquet', index=False)
    manifest = {'status': 'PROVISIONAL_AUXILIARY_LABELS', 'sealed_test_materialized_or_scored': False,
                'development_start': config['development_start'], 'end_exclusive': config['sealed_start'],
                'archives': {'minute': {'path': config['minute_archive'], 'sha256': config['minute_archive_sha256']},
                             'daily': {'path': config['daily_archive'], 'sha256': config['daily_archive_sha256']}},
                'members': members, 'rows': {'source_minute_presealed': len(minute), 'minute_through_cutoff': len(bars),
                                             'daily': len(daily)}, 'label_audit': label_audit,
                'outputs': {'bars_1m.parquet': sha256(output / 'bars_1m.parquet'),
                            'daily_reference.parquet': sha256(output / 'daily_reference.parquet'),
                            'horizon_predictions.parquet': sha256(output / 'horizon_predictions.parquet')},
                'limitations': ['source_timezone is unpopulated; inherited flags are not independent proof',
                                'missing minutes cannot be separated from no-trade intervals',
                                'auxiliary SETSMART files declare adjusted price basis']}
    write_json(output / 'manifest.json', manifest)
    return bars, daily, manifest
