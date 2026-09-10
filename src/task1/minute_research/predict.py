"""Research replay without access to the prediction day's official close."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..target import close_tick_parity
from ..v2.features import global_tick_coordinate
from .data import available, resample_minutes, validate_minutes
from .features import intraday_row


def predict_research(bundle: dict, minute_rows: pd.DataFrame, previous_daily: pd.DataFrame,
                     *, symbol: str, trade_date: str) -> tuple[dict, pd.DataFrame]:
    """No production/holdout path. In-sample replay is explicitly labeled a smoke test."""
    config = bundle['config']
    date = pd.Timestamp(trade_date).normalize()
    if date >= pd.Timestamp(config['sealed_start']):
        raise ValueError('Research replay refuses the sealed Test period')
    if symbol != bundle['selection']['symbol']:
        raise ValueError('Model/symbol mismatch')
    if (previous_daily.trade_date >= date).any():
        raise ValueError('Prediction must receive only prior-day official closes')
    settings = config['arms'][bundle['selection']['arm']]
    minute_rows = minute_rows.loc[(minute_rows.symbol == symbol) & (minute_rows.trade_date == date)]
    minute_rows = available(minute_rows, settings['cutoff'])
    if minute_rows.empty:
        raise ValueError('No minute data available for prediction')
    validate_minutes(minute_rows)
    bars = resample_minutes(minute_rows, settings['minutes'])
    cutoff = date.tz_localize(config['timezone']) + pd.Timedelta(settings['cutoff'] + ':00')
    row = intraday_row(bars, cutoff, settings['minutes'] == 1)
    history = previous_daily.loc[(previous_daily.symbol == symbol) & (previous_daily.source == config['target_source'])].sort_values('trade_date')
    if history.duplicated('trade_date').any():
        raise ValueError('Ambiguous previous daily prices')
    previous_close = history.close.iloc[-1] if len(history) else np.nan
    row['previous_parity'] = close_tick_parity(previous_close) if pd.notna(previous_close) else np.nan
    row['since_previous_ticks'] = global_tick_coordinate(row['cutoff_price']) - global_tick_coordinate(previous_close) if pd.notna(previous_close) else np.nan
    frame = pd.DataFrame([row])
    probability = float(bundle['model'].predict_proba(frame[bundle['features']])[0, 1])
    result = {'symbol': symbol, 'trade_date': trade_date, 'probability_odd': probability,
              'predicted_parity': int(probability >= config['threshold']), 'status': 'RESEARCH_ONLY_NOT_PROMOTED',
              'in_sample_smoke_only': bool(date <= pd.Timestamp(bundle['train_end'])),
              'target_day_official_close_used': False}
    return result, frame
