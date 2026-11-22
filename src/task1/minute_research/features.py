"""Small, mathematically specified price-path feature families (not trade flow)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..target import tick_index
from ..v2.features import global_tick_coordinate
from .data import available

# name -> (family, formula, reason). No empirical benefit is presumed.
CATALOG = {
    'cutoff_parity': ('core', '(P_last / official_tick(P_last)) mod 2', 'Direct state of the approved target at cutoff'),
    'mod4_sin': ('core', 'sin(2*pi*tick_index(P_last)/4)', 'Cyclic local lattice position'),
    'mod4_cos': ('core', 'cos(2*pi*tick_index(P_last)/4)', 'Cyclic local lattice position'),
    'previous_parity': ('core', 'official close parity on previous trading day', 'Lagged target state without current close'),
    'since_previous_ticks': ('core', 'G(P_last)-G(previous official close)', 'Movement from prior known daily state'),
    'return_30_ticks': ('core', 'G(P_last)-G(last close with bar_end <= cutoff-30m)', 'Clock-based late price displacement'),
    'last_move_ticks': ('core', 'G(P_last)-G(P_penultimate)', 'Most recent observed bar-close displacement'),
    'staleness_minutes': ('core', '(cutoff-last observed source minute end)/1m', 'Age of latest available observation'),
    'flip_rate_5': ('parity', 'mean(q_i != q_(i-1)) over contiguous 1m pairs in trailing 5m', 'Observed endpoint parity instability'),
    'flip_rate_15': ('parity', 'same in trailing 15m', 'Shorter-window state instability'),
    'flip_rate_30': ('parity', 'same in trailing 30m', 'Longer-window state instability'),
    'odd_share_30': ('parity', 'mean(q_i) over observed 1m closes in trailing 30m', 'Observed state occupancy, not wall-clock dwell'),
    'terminal_dwell_observed': ('parity', 'number of consecutive equal-price 1m closes ending at latest observation, capped at trailing 30m', 'Observed terminal price persistence; gaps break run'),
    'variation_30': ('path', 'sum(abs(delta G)) over contiguous pairs in trailing 30m', 'Observed variation in exchange tick coordinates'),
    'reversal_30': ('path', 'mean(deltaG_i * deltaG_(i-1) < 0) over adjacent nonzero contiguous moves', 'Immediate reversal tendency, excluding gap jumps'),
    'efficiency_30': ('path', 'abs(sum(delta G))/max(sum(abs(delta G)),1) over contiguous pairs', 'Directional efficiency of observed movements'),
    'revisit_30': ('path', '1-number of unique close levels / number of observed closes', 'Observed recurrence to price levels'),
    'range_30_ticks': ('path', 'G(max(high))-G(min(low)) in trailing 30m', 'Within-bar excursions missing from close-only features'),
    'variation_ratio_15': ('path', '(1+sum(abs(delta G)) last15m)/(1+sum(abs(delta G)) previous15m)', 'Late change in observed activity'),
    'coverage_5': ('quality', 'observed 1m rows in (cutoff-5m,cutoff]/5', 'Distinguishes sparse observations from stable prices'),
    'coverage_15': ('quality', 'observed 1m rows in (cutoff-15m,cutoff]/15', 'Short-window measurement completeness'),
    'coverage_30': ('quality', 'observed 1m rows in (cutoff-30m,cutoff]/30', 'Longer-window measurement completeness'),
    'max_gap_30': ('quality', 'max differences in minutes between cutoff-30m, observed ends, cutoff', 'Largest unobserved interval in feature window'),
}


def columns(profile: str) -> list[str]:
    groups = {'core': {'core'}, 'parity': {'core', 'parity'}, 'path': {'core', 'path'},
              'full': {'core', 'parity', 'path', 'quality'}}[profile]
    return [name for name, (family, _, _) in CATALOG.items() if family in groups]


def intraday_row(day: pd.DataFrame, cutoff: pd.Timestamp, micro: bool) -> dict:
    """Pure function: ignores all rows ending after cutoff before price access."""
    day = day.loc[day.bar_end <= cutoff].sort_values('bar_end')
    row = {name: np.nan for name in CATALOG}
    row['max_used_end'] = pd.NaT
    if day.empty:
        return row
    close = day.close.to_numpy()
    grid = np.array([global_tick_coordinate(p) for p in close])
    tick = tick_index(close[-1])
    row.update(cutoff_parity=tick % 2, mod4_sin=np.sin(np.pi * tick / 2), mod4_cos=np.cos(np.pi * tick / 2),
               last_move_ticks=float(grid[-1] - grid[-2]) if len(grid) > 1 else np.nan,
               staleness_minutes=(cutoff - day.last_source_end.iloc[-1]).total_seconds() / 60,
               max_used_end=day.last_source_end.max(), cutoff_price=float(close[-1]))
    anchor = day.loc[day.bar_end <= cutoff - pd.Timedelta(minutes=30)]
    row['return_30_ticks'] = grid[-1] - global_tick_coordinate(anchor.close.iloc[-1]) if len(anchor) else np.nan
    if not micro:
        return row
    if not (day.bar_minutes == 1).all():
        raise ValueError('Minute path features require true 1m observations')
    windows = {w: day.loc[day.bar_end > cutoff - pd.Timedelta(minutes=w)] for w in (5, 15, 30)}
    for width, window in windows.items():
        parity = np.array([tick_index(p) % 2 for p in window.close])
        contiguous = window.bar_end.diff().iloc[1:].eq(pd.Timedelta(minutes=1)).to_numpy()
        row[f'flip_rate_{width}'] = float(np.mean(np.diff(parity)[contiguous] != 0)) if contiguous.any() else np.nan
        row[f'coverage_{width}'] = len(window) / width
    window = windows[30]
    if window.empty:
        row['max_gap_30'] = 30.0
        return row
    levels = np.array([global_tick_coordinate(p) for p in window.close])
    moves = np.diff(levels).astype(float)
    contiguous = window.bar_end.diff().iloc[1:].eq(pd.Timedelta(minutes=1)).to_numpy()
    valid_moves = moves[contiguous]
    signs_valid = contiguous[1:] & contiguous[:-1] & (moves[1:] != 0) & (moves[:-1] != 0)
    row['odd_share_30'] = float(np.mean([tick_index(p) % 2 for p in window.close]))
    dwell = 1
    for index in range(len(levels) - 1, 0, -1):
        if not contiguous[index - 1] or levels[index] != levels[index - 1]:
            break
        dwell += 1
    row['terminal_dwell_observed'] = dwell
    row['variation_30'] = float(np.abs(valid_moves).sum())
    row['efficiency_30'] = float(abs(valid_moves.sum()) / max(np.abs(valid_moves).sum(), 1))
    row['reversal_30'] = float(np.mean((moves[1:] * moves[:-1])[signs_valid] < 0)) if signs_valid.any() else np.nan
    row['revisit_30'] = 1 - len(np.unique(levels)) / len(levels)
    row['range_30_ticks'] = global_tick_coordinate(window.high.max()) - global_tick_coordinate(window.low.min())
    late = (window.bar_end.iloc[1:] > cutoff - pd.Timedelta(minutes=15)).to_numpy()
    row['variation_ratio_15'] = (1 + np.abs(moves[contiguous & late]).sum()) / (1 + np.abs(moves[contiguous & ~late]).sum())
    ends = [cutoff - pd.Timedelta(minutes=30), *window.bar_end, cutoff]
    row['max_gap_30'] = max((b-a).total_seconds()/60 for a, b in zip(ends[:-1], ends[1:]))
    return row


def build_features(bars: dict[int, pd.DataFrame], daily: pd.DataFrame, config: dict) -> dict[str, pd.DataFrame]:
    output = {}
    for arm, settings in config['arms'].items():
        rows = []
        for (symbol, date), day in bars[settings['minutes']].groupby(['symbol', 'trade_date'], sort=True):
            cutoff = pd.Timestamp(date).tz_localize(config['timezone']) + pd.Timedelta(settings['cutoff'] + ':00')
            row = intraday_row(day, cutoff, settings['minutes'] == 1)
            row.update(symbol=symbol, trade_date=date, cutoff=cutoff)
            rows.append(row)
        frame = pd.DataFrame(rows).merge(daily[['symbol', 'trade_date', 'target', 'previous_close', 'previous_parity']],
                                         on=['symbol', 'trade_date'], how='inner', validate='one_to_one', suffixes=('', '_daily'))
        frame['previous_parity'] = frame.pop('previous_parity_daily')
        frame['since_previous_ticks'] = [global_tick_coordinate(p) - global_tick_coordinate(prev)
                                         if pd.notna(p) and pd.notna(prev) else np.nan
                                         for p, prev in zip(frame.cutoff_price, frame.previous_close)]
        if (frame.max_used_end > frame.cutoff).any() or (frame.trade_date >= pd.Timestamp(config['sealed_start'])).any():
            raise ValueError('Feature availability violation')
        output[arm] = frame.sort_values(['symbol', 'trade_date']).reset_index(drop=True)
    keys = ['symbol', 'trade_date', 'target']
    reference = output['A10'][keys]
    for frame in output.values():
        if not reference.equals(frame[keys]):
            raise ValueError('Resolution arms must share all labeled dates exactly')
    return output


def feature_catalog() -> pd.DataFrame:
    return pd.DataFrame([{'feature': name, 'family': family, 'formula': formula, 'rationale': rationale,
                          'availability': 'Completed source bars at/before arm cutoff; previous official close only for daily fields',
                          'evidence_status': 'Hypothesis; retain only based on inner validation. Formula does not prove predictive value.'}
                         for name, (family, formula, rationale) in CATALOG.items()])
