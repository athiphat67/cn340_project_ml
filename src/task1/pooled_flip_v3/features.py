"""Cutoff-safe pooled parity-flip and cross-sectional features."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..minute_research.features import CATALOG as MINUTE_CATALOG
from ..minute_research.features import columns as minute_columns
from ..minute_research.features import intraday_row

SYMBOLS = ['ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB']
SECTOR = {'ADVANC': 'ICT', 'TRUE': 'ICT', 'KBANK': 'BANK', 'BBL': 'BANK', 'KTB': 'BANK', 'SCB': 'BANK', 'TTB': 'BANK'}
HISTORY = ['prior_flip_20', 'prior_flip_60', 'prior_flip_250', 'prior_conditional_flip_60']
CROSS = ['cutoff_log_return', 'market_return_mean', 'market_return_dispersion', 'market_odd_share',
         'peer_return_mean', 'peer_odd_share', 'peer_variation_mean', 'peer_flip_mean', 'return_rank']
CALENDAR = ['dow_sin', 'dow_cos', 'month_sin', 'month_cos']
SYMBOL_DUMMIES = [f'symbol_{symbol}' for symbol in SYMBOLS]


def profile_columns(profile: str) -> list[str]:
    if profile == 'core':
        return minute_columns('core') + HISTORY + SYMBOL_DUMMIES
    if profile == 'full':
        return minute_columns('full') + HISTORY + SYMBOL_DUMMIES
    if profile == 'pooled':
        return minute_columns('full') + HISTORY + CROSS + CALENDAR + SYMBOL_DUMMIES
    raise ValueError(f'Unknown profile {profile}')


def _conditional_prior(frame: pd.DataFrame, window: int = 60) -> pd.Series:
    values = []
    history: list[tuple[int, int]] = []
    for row in frame.itertuples():
        matching = [flip for parity, flip in history[-window:] if parity == int(row.cutoff_parity)]
        values.append((sum(matching) + 1) / (len(matching) + 2))
        history.append((int(row.cutoff_parity), int(row.flip_target)))
    return pd.Series(values, index=frame.index, dtype=float)


def build(bars: pd.DataFrame, daily: pd.DataFrame, config: dict) -> pd.DataFrame:
    rows = []
    for (symbol, date), day in bars.groupby(['symbol', 'trade_date'], sort=True):
        cutoff = pd.Timestamp(date).tz_localize(config['timezone']) + pd.Timedelta(config['cutoff'] + ':00')
        row = intraday_row(day, cutoff, True)
        row.update(symbol=symbol, trade_date=pd.Timestamp(date), cutoff=cutoff)
        rows.append(row)
    frame = pd.DataFrame(rows).merge(daily[['symbol', 'trade_date', 'target', 'previous_close', 'previous_parity']],
                                     on=['symbol', 'trade_date'], how='inner', validate='one_to_one', suffixes=('', '_daily'))
    frame['previous_parity'] = frame.pop('previous_parity_daily')
    from ..v2.features import global_tick_coordinate
    frame['since_previous_ticks'] = [global_tick_coordinate(p) - global_tick_coordinate(previous)
                                     if pd.notna(p) and pd.notna(previous) else np.nan
                                     for p, previous in zip(frame.cutoff_price, frame.previous_close)]
    frame['flip_target'] = frame.target.astype(int) ^ frame.cutoff_parity.astype(int)
    frame['cutoff_log_return'] = np.log(frame.cutoff_price.astype(float) / frame.previous_close.astype(float))
    frame = frame.sort_values(['symbol', 'trade_date']).reset_index(drop=True)
    for window in (20, 60, 250):
        frame[f'prior_flip_{window}'] = frame.groupby('symbol').flip_target.transform(
            lambda series: series.shift(1).rolling(window, min_periods=5).mean())
    frame['prior_conditional_flip_60'] = frame.groupby('symbol', group_keys=False).apply(
        _conditional_prior, include_groups=False).reset_index(level=0, drop=True).sort_index()
    grouped = frame.groupby('trade_date')
    frame['market_return_mean'] = grouped.cutoff_log_return.transform('mean')
    frame['market_return_dispersion'] = grouped.cutoff_log_return.transform('std')
    frame['market_odd_share'] = grouped.cutoff_parity.transform('mean')
    frame['return_rank'] = grouped.cutoff_log_return.rank(pct=True)
    frame['sector'] = frame.symbol.map(SECTOR)
    frame['peer_return_mean'] = frame.groupby(['trade_date', 'sector']).cutoff_log_return.transform('mean')
    frame['peer_odd_share'] = frame.groupby(['trade_date', 'sector']).cutoff_parity.transform('mean')
    frame['peer_variation_mean'] = frame.groupby(['trade_date', 'sector']).variation_30.transform('mean')
    frame['peer_flip_mean'] = frame.groupby(['trade_date', 'sector']).flip_rate_30.transform('mean')
    day = frame.trade_date.dt.dayofweek
    month = frame.trade_date.dt.month
    frame['dow_sin'], frame['dow_cos'] = np.sin(2*np.pi*day/5), np.cos(2*np.pi*day/5)
    frame['month_sin'], frame['month_cos'] = np.sin(2*np.pi*(month-1)/12), np.cos(2*np.pi*(month-1)/12)
    for symbol in SYMBOLS:
        frame[f'symbol_{symbol}'] = (frame.symbol == symbol).astype(float)
    if (frame.max_used_end > frame.cutoff).any() or (frame.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Availability or sealed-boundary violation')
    expected = set(profile_columns('pooled'))
    if not expected.issubset(frame.columns):
        raise ValueError(f'Missing pooled features: {expected - set(frame.columns)}')
    return frame.drop(columns='sector').sort_values(['trade_date', 'symbol']).reset_index(drop=True)


def catalog() -> pd.DataFrame:
    rows = [{'feature': name, 'family': family, 'formula': formula, 'rationale': rationale,
             'availability': 'same symbol, source bar completed by 15:45'}
            for name, (family, formula, rationale) in MINUTE_CATALOG.items()]
    rows += [
        {'feature': 'prior_flip_W', 'family': 'history', 'formula': 'mean(final_parity XOR cutoff_parity) over prior W symbol days', 'rationale': 'Lagged empirical flip propensity', 'availability': 'shifted by one trading day'},
        {'feature': 'prior_conditional_flip_60', 'family': 'history', 'formula': '(1+flips)/(2+observations) among prior 60 days with current cutoff parity', 'rationale': 'Smoothed state-conditional flip propensity', 'availability': 'prior completed days only'},
        {'feature': 'cross-sectional aggregates', 'family': 'cross', 'formula': 'mean/std/rank/share over same-day seven-symbol values at 15:45', 'rationale': 'Market and sector state at cutoff', 'availability': 'all constituent bars completed by 15:45'},
        {'feature': 'calendar cycles', 'family': 'calendar', 'formula': 'sin/cos of weekday and month', 'rationale': 'Low-dimensional deterministic seasonality', 'availability': 'known before day starts'},
        {'feature': 'symbol one-hot', 'family': 'identity', 'formula': '1[current symbol=s]', 'rationale': 'Allows pooled model symbol intercepts', 'availability': 'static'},
    ]
    return pd.DataFrame(rows)
