"""Immutable Arrow-filtered intake, aggregation checks and causal clock grids."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from ..preopen_cnn.data import sha256
from ..preopen_spectrogram.features import build_packs as daily_packs

PRICE = ['open', 'high', 'low', 'close']


def load_minutes(config, daily):
    """The date predicate is applied before any price rows become pandas objects."""
    frames, evidence = {}, {}
    for item in config['minute_inputs']:
        if sha256(item['path']) != item['sha256']:
            raise ValueError('Minute input checksum mismatch')
        dataset = ds.dataset(item['path'], format='parquet')
        dtype = dataset.schema.field('trade_date').type
        def scalar(value):
            value = pd.Timestamp(value)
            return pa.scalar(value.date() if pa.types.is_date(dtype) else value.to_pydatetime(), type=dtype)
        predicate = ((ds.field('trade_date') >= scalar(config['histories']['recent']))
                     & (ds.field('trade_date') < scalar(config['sealed_start'])))
        columns = ['timestamp', 'bar_end', 'trade_date', 'symbol', 'interval', *PRICE,
                   'source_timezone', 'timezone_verified', 'session_verified', 'is_complete']
        table = dataset.to_table(columns=columns, filter=predicate)
        for name in PRICE:
            table = table.set_column(table.schema.get_field_index(name), name, table[name].cast(pa.float64()))
        frame = table.to_pandas().sort_values('timestamp').reset_index(drop=True)
        if frame.empty or frame.timestamp.duplicated().any():
            raise ValueError('Empty or duplicate minute data')
        if str(frame.timestamp.dt.tz) != config['timezone'] or str(frame.bar_end.dt.tz) != config['timezone']:
            raise ValueError('Timestamp is not labelled Asia/Bangkok')
        frame['trade_date'] = pd.to_datetime(frame.trade_date)
        if (not frame.symbol.eq(item['symbol']).all() or not frame.interval.eq(item['interval']).all()
                or not frame.trade_date.eq(frame.timestamp.dt.tz_localize(None).dt.normalize()).all()):
            raise ValueError('Minute symbol/interval/local-date mismatch')
        minutes = next(s['minutes'] for s in config['minute_scales'] if s['interval'] == item['interval'])
        if not (frame.bar_end-frame.timestamp).eq(pd.Timedelta(minutes=minutes)).all():
            raise ValueError('Invalid bar duration')
        prices = frame[PRICE].to_numpy(float)
        if (not np.isfinite(prices).all() or (prices <= 0).any()
                or (frame.high < frame[['open', 'close', 'low']].max(axis=1)).any()
                or (frame.low > frame[['open', 'close', 'high']].min(axis=1)).any()):
            raise ValueError('Invalid minute OHLC')
        if not frame.is_complete.all():
            raise ValueError('Unclosed historical bucket')
        # Provenance flags are inventory, NOT independent timezone/session proof.
        name = f'{item["symbol"]}/{item["interval"]}'
        evidence[name] = {'rows': len(frame), 'dates': int(frame.trade_date.nunique()),
                          'sha256': item['sha256'], 'source_timezone_null_rows': int(frame.source_timezone.isna().sum()),
                          'provider_timezone_verified_rows': int(frame.timezone_verified.sum()),
                          'provider_session_verified_rows': int(frame.session_verified.sum()),
                          'last_price_date_loaded': str(frame.trade_date.max().date())}
        frames[(item['symbol'], item['interval'])] = frame
    reconciliation = {}
    for symbol in config['symbols']:
        one, five = frames[(symbol, '1m')], frames[(symbol, '5m')]
        groups = one.groupby(one.timestamp.dt.floor('5min'), sort=True)
        derived = groups.agg(open=('open', 'first'), high=('high', 'max'), low=('low', 'min'), close=('close', 'last'))
        supplied = five.set_index('timestamp')
        if not derived.index.equals(supplied.index) or not np.array_equal(derived[PRICE].to_numpy(), supplied[PRICE].to_numpy()):
            raise ValueError('M5 is not the registered M1 OHLC aggregation')
        five['observed_m1_count'] = groups.size().reindex(five.timestamp).to_numpy()
        official = daily.loc[daily.symbol.eq(symbol)].set_index('trade_date')
        day = one.groupby('trade_date').agg(high=('high', 'max'), low=('low', 'min'), last=('close', 'last'))
        if not day.index.equals(official.index):
            raise ValueError('Daily and minute calendars differ; do not bridge missing sessions')
        if ((day.high > official.high+1e-8) | (day.low < official.low-1e-8)).any():
            raise ValueError('Minute price outside official daily bounds')
        reconciliation[symbol] = {'m5_is_derived_not_independent': True,
            'partial_m5_buckets_retained_in_input': int((five.observed_m1_count < 5).sum()),
            'm5_buckets': len(five), 'official_close_vs_last_minute_mismatches': int((abs(day['last']-official.close) > 1e-8).sum()),
            'target_source': 'official_daily_unchanged'}
    return frames, {'inputs': evidence, 'reconciliation': reconciliation,
                    'timezone_status': config['timezone_status'], 'sealed_price_rows_loaded': False,
                    'csv_parquet_value_equivalence': 'NOT_AUDITED_CSV_NOT_USED',
                    'pre2021_rows_admitted': False}


def clock_slots(config, scale):
    start = int(pd.Timedelta(config['clock_start']).total_seconds()//60)
    end = int(pd.Timedelta(config['clock_end']).total_seconds()//60)
    return np.arange(start, end+1, scale['minutes'])


def day_signals(day, config, scale):
    """No interpolation. Returns require an observed immediately preceding bucket.

    Partial M5 OHLC remains valid input data; spectral support is conservatively
    restricted to buckets with all five M1 records. This is a support rule, not
    a claim that a no-trade minute is an erroneous price.
    """
    slots = clock_slots(config, scale)
    x = np.zeros((len(config['minute_signals']), len(slots)), dtype=np.float64)
    observed = np.zeros(len(slots), dtype=bool)
    if day is None or day.empty:
        return x.astype(np.float32), observed
    minute = (day.timestamp.dt.hour*60+day.timestamp.dt.minute).to_numpy()
    pos = np.searchsorted(slots, minute)
    if (pos >= len(slots)).any() or not np.array_equal(slots[pos], minute):
        raise ValueError('Bar outside the prespecified clock grid')
    valid = np.ones(len(day), dtype=bool)
    if scale['interval'] == '5m':
        valid &= day.observed_m1_count.to_numpy() == config['complete_m1_per_m5_required_for_spectral_support']
    observed[pos] = valid
    close = np.zeros(len(slots), dtype=float)
    close[pos] = day.close
    paired = observed & np.r_[False, observed[:-1]]
    at = np.flatnonzero(paired)
    x[0, at] = np.log(close[at]/close[at-1])*1e4
    x[1, pos] = np.log(day.high.to_numpy()/day.low.to_numpy())*1e4
    # Period two baht preserves the position relative to integer parity boundaries.
    x[2, pos] = np.sin(np.pi*np.remainder(day.close.to_numpy(), 2.))
    x[3, pos] = np.cos(np.pi*np.remainder(day.close.to_numpy(), 2.))
    x[:, ~paired] = 0.
    return x.astype(np.float32), paired


def attach_minutes(packs, frames, config):
    evidence = {}
    for symbol, pack in packs['recent'].items():
        source_dates = pd.DatetimeIndex(pack.frame.feature_date.iloc[pack.ends])
        if not (source_dates < pack.target_dates).all():
            raise ValueError('Same-day/future minute feature requested')
        pack.minute_source_dates = source_dates
        pack.minute = {}
        evidence[symbol] = {'examples': len(pack), 'first_target': str(pack.target_dates[0].date()),
                            'last_target': str(pack.target_dates[-1].date()), 'coverage': {}}
        for scale in config['minute_scales']:
            interval = scale['interval']
            groups = dict(tuple(frames[(symbol, interval)].groupby('trade_date')))
            values, masks = [], []
            for target, date in zip(pack.target_dates, source_dates, strict=True):
                day = groups.get(date)
                if day is not None and day.bar_end.max() >= target.tz_localize(config['timezone'])+pd.Timedelta(config['deadline_exclusive']):
                    raise ValueError('Minute bar unavailable at prediction cutoff')
                x, mask = day_signals(day, config, scale)
                values.append(x); masks.append(mask)
            pack.minute[interval] = (np.stack(values), np.stack(masks))
            mask = pack.minute[interval][1]
            windows = np.lib.stride_tricks.sliding_window_view(mask, scale['n_fft'], axis=-1)[:, ::scale['hop']].all(-1)
            evidence[symbol]['coverage'][interval] = {'clock_slots': mask.shape[1],
                'spectral_frames': windows.shape[1], 'examples_without_any_valid_window': int((~windows.any(1)).sum()),
                'valid_window_fraction': float(windows.mean())}
    return packs, evidence


def build_packs(daily, config, sessions, frames):
    packs, _, catalog = daily_packs(daily, config, sessions=sessions)
    packs, coverage = attach_minutes(packs, frames, config)
    items = [{'feature': name, 'representation': 'previous_session_intraday_signal',
              'source': 'M1_or_derived_M5', 'availability': 'strictly_previous_official_session'}
             for name in config['minute_signals']]
    return packs, catalog+items, coverage
