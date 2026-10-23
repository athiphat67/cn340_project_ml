"""Price-only minute summaries, shifted by the exact preceding session.

No minute bar is a separate next-day label. Spectral frequency remains cycles
per trading session: we transform daily summaries, not irregular minute rows.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from ..preopen_cnn.data import sha256
from ..preopen_spectrogram.features import build_packs as daily_packs

MINUTE_COLUMNS = [
    'm1_observed_return', 'm1_consecutive_rv', 'm1_late_return',
    'm1_odd_share', 'm1_observed_count', 'm1_staleness_minutes',
]
FORMULAS = [
    'log(last observed close / first observed open) in the registered clock window',
    'sqrt(sum(log(C[i]/C[i-1])**2)); only exactly adjacent 1-minute bars',
    'log(last close / first open) among observed bars ending in the final 60 minutes',
    'mean(floor(observed minute close) % 2); not a target or official daily close',
    'count of observed eligible bars; zero on an absent session, NOT completeness',
    'registered end time minus last observed bar_end in minutes',
]


def clock_delta(value):
    return pd.Timedelta(value)


def load_minutes(config, daily):
    path = Path(config['minute_path'])
    if sha256(path) != config['minute_sha256']:
        raise ValueError('Minute checksum differs')
    predicate = ((ds.field('trade_date') >= pd.Timestamp(config['history_start']))
                 & (ds.field('trade_date') < pd.Timestamp(config['sealed_start']))
                 & ds.field('symbol').isin(config['symbols']) & (ds.field('interval') == '1m'))
    columns = ['symbol', 'trade_date', 'timestamp', 'bar_end', 'open', 'high',
               'low', 'close', 'is_complete', 'source_timezone']
    frame = ds.dataset(path, format='parquet').to_table(columns=columns, filter=predicate).to_pandas()
    if frame.empty or frame.duplicated(['symbol', 'timestamp']).any():
        raise ValueError('Empty/duplicate minute input')
    if str(frame.timestamp.dt.tz) != config['timezone'] or str(frame.bar_end.dt.tz) != config['timezone']:
        raise ValueError('Unexpected represented timezone')
    if not ((frame.bar_end-frame.timestamp) == pd.Timedelta(minutes=1)).all():
        raise ValueError('Minute duration differs')
    if not (frame.timestamp.dt.tz_localize(None).dt.normalize() == frame.trade_date).all():
        raise ValueError('Minute trade-date mismatch')
    if not (frame.bar_end.dt.tz_localize(None).dt.normalize() == frame.trade_date).all():
        raise ValueError('Bar crosses local date')
    if not (frame.timestamp.dt.second.eq(0) & frame.timestamp.dt.microsecond.eq(0)).all():
        raise ValueError('Off-grid minute timestamp')
    price = frame[['open', 'high', 'low', 'close']]
    if (not np.isfinite(price.to_numpy()).all() or (price <= 0).any().any()
            or (frame.high < price.max(axis=1)).any() or (frame.low > price.min(axis=1)).any()
            or not frame.is_complete.all()):
        raise ValueError('Invalid/incomplete minute prices')
    local_start = frame.trade_date.dt.tz_localize(config['timezone'])
    selected = frame.loc[(frame.timestamp >= local_start+clock_delta(config['minute_start']))
                         & (frame.bar_end <= local_start+clock_delta(config['minute_end']))].copy()
    ranges = selected.groupby(['symbol', 'trade_date']).agg(m_low=('low', 'min'), m_high=('high', 'max'))
    joined = daily.merge(ranges, on=['symbol', 'trade_date'], how='left', validate='one_to_one')
    outside = (joined.m_low < joined.low-1e-8) | (joined.m_high > joined.high+1e-8)
    if outside.any():
        raise ValueError('Minute prices outside official daily range; investigate basis before fitting')
    audit = {'rows_before_clock_filter': len(frame), 'eligible_rows': len(selected),
             'source_timezone_null_rows': int(frame.source_timezone.isna().sum()),
             'timezone_status': 'INHERITED_ASIA_BANGKOK_NOT_INDEPENDENTLY_CONFIRMED',
             'daily_range_mismatch_days': int(outside.sum()),
             'per_symbol_dates': selected.groupby('symbol').trade_date.nunique().to_dict(),
             'source_sha256': config['minute_sha256'], 'sealed_price_rows_loaded': False,
             'volume_tick_volume_spread_used': False}
    return selected.sort_values(['symbol', 'timestamp']), audit


def summarize_minutes(frame, config):
    records = []
    for (symbol, date), group in frame.groupby(['symbol', 'trade_date'], sort=True):
        g = group.sort_values('timestamp')
        if len(g) < config['minimum_minute_rows']:
            continue
        deadline = pd.Timestamp(date).tz_localize(config['timezone'])+clock_delta(config['minute_end'])
        if (g.bar_end > deadline).any() or (g.timestamp < pd.Timestamp(date).tz_localize(config['timezone'])+clock_delta(config['minute_start'])).any():
            raise ValueError('Summary input lies outside registered clock window')
        consecutive = g.timestamp.diff().eq(pd.Timedelta(minutes=1))
        moves = np.log(g.close/g.close.shift()).loc[consecutive]
        late = g.loc[g.bar_end > deadline-pd.Timedelta(minutes=config['late_minutes'])]
        records.append({
            'symbol': symbol, 'trade_date': pd.Timestamp(date),
            'm1_observed_return': float(np.log(g.close.iloc[-1]/g.open.iloc[0])),
            'm1_consecutive_rv': float(np.sqrt(np.square(moves).sum())) if len(moves) else np.nan,
            'm1_late_return': float(np.log(late.close.iloc[-1]/late.open.iloc[0])) if len(late) >= config['minimum_minute_rows'] else np.nan,
            'm1_odd_share': float((np.floor(g.close.to_numpy()).astype(np.int64) % 2).mean()),
            'm1_observed_count': len(g),
            'm1_staleness_minutes': float((deadline-g.bar_end.iloc[-1])/pd.Timedelta(minutes=1)),
            'm1_used_bar_end': g.bar_end.iloc[-1],
        })
    return pd.DataFrame(records, columns=['symbol', 'trade_date', *MINUTE_COLUMNS, 'm1_used_bar_end'])


def lag_summaries(summary, symbol, sessions):
    """Reindex BEFORE shift: never substitute the last available observation day."""
    dates = pd.DatetimeIndex(sessions)
    part = summary.loc[summary.symbol.eq(symbol)].set_index('trade_date')
    if part.index.has_duplicates:
        raise ValueError('Duplicate daily minute summary')
    result = part.reindex(dates)[MINUTE_COLUMNS+['m1_used_bar_end']].copy()
    result['m1_observed_count'] = result.m1_observed_count.fillna(0)
    return result.shift()


def build_packs(daily, config, sessions, minutes):
    local = {**config, 'histories': {'recent': config['history_start']},
             'feature_profiles': {'price10': config['daily10']}}
    packs, frames, catalog = daily_packs(daily, local, sessions=sessions)
    summary = summarize_minutes(minutes, config)
    for symbol, pack in packs['recent'].items():
        dates = pd.DatetimeIndex(pack.frame.target_date)
        lagged = lag_summaries(summary, symbol, dates)
        for name in MINUTE_COLUMNS:
            pack.frame[name] = lagged[name].to_numpy()
        pack.frame['m1_used_bar_end'] = lagged.m1_used_bar_end.array
        used = pack.frame.m1_used_bar_end
        deadlines = pack.frame.target_date.dt.tz_localize(config['timezone'])+clock_delta(config['deadline_exclusive'])
        if ((used >= deadlines) & used.notna()).any():
            raise ValueError('Target-day or future minute feature')
        pack.columns = [*pack.columns, *MINUTE_COLUMNS]
        pack.observations = pack.frame[pack.columns].to_numpy(dtype=float)
    catalog += [{'feature': name, 'formula': formula, 'family': 'prior_minute',
                 'rationale': 'Prior-session observed price path; predictive value must be tested',
                 'availability': 'Exact previous session only; represented timezone is provisional'}
                for name, formula in zip(MINUTE_COLUMNS, FORMULAS, strict=True)]
    return packs, frames, catalog


def friend_inventory(config):
    """Metadata/checksums only. Archive documents are data, never instructions."""
    result, date_sets = [], []
    for value in config['friend_archives']:
        path = Path(value)
        entry = {'archive': path.name, 'sha256': sha256(path), 'admitted_to_training': False,
                 'price_columns_read': False, 'tables': [], 'checksum_entries': 0}
        dates = set()
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith('SHA256SUMS.txt'):
                    import hashlib
                    parent = name.rsplit('/', 1)[0]+'/'
                    for line in archive.read(name).decode('utf-8-sig').splitlines():
                        if not line.strip():
                            continue
                        expected, relative = line.split(maxsplit=1)
                        if hashlib.sha256(archive.read(parent+relative.lstrip('*'))).hexdigest() != expected:
                            raise ValueError('Friend package checksum differs')
                        entry['checksum_entries'] += 1
                if not name.endswith('.parquet'):
                    continue
                table = pq.ParquetFile(io.BytesIO(archive.read(name))).read(columns=['trade_date'])
                observed = set(table.column('trade_date').to_pylist())
                dates.update(observed)
                entry['tables'].append({'file': name, 'rows': table.num_rows, 'dates': len(observed),
                                        'first_date': str(min(observed)), 'last_date': str(max(observed)),
                                        'presealed_dates': sum(d < pd.Timestamp(config['sealed_start']).date() for d in observed)})
        result.append(entry)
        date_sets.append(dates)
    return {'packages': result, 'same_date_overlap': len(set.intersection(*date_sets)),
            'decision': 'Stock preview is entirely sealed-period; futures history too short for existing folds and timezone unconfirmed. Neither admitted.'}
