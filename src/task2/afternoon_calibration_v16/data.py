"""Load only registered cached predictions; preserve every historical date."""
from pathlib import Path
import numpy as np
import pandas as pd
from src.task2.afternoon.audit import sha256


def checked(root, settings, source, filename):
    path = Path(root)/settings['sources'][source]['run']/filename
    expected = settings['input_sha256'][source][filename]
    if sha256(path) != expected:
        raise ValueError(f'Input hash mismatch: {path}')
    return path


def load_scores(root, settings, symbol, key, outer=False):
    frames = []
    for name, spec in settings['backbones'].items():
        filename = 'fixed_predictions.csv' if outer else f'{symbol}_{key}_inner_predictions.csv'
        x = pd.read_csv(checked(root, settings, spec['source'], filename), parse_dates=['trade_date'])
        x = x[x.candidate.eq(spec['candidate'])].copy()
        if outer:
            x = x[x.symbol.eq(symbol) & x.fold.eq(int(key.removeprefix('fold')))]
        x = x.sort_values('trade_date').reset_index(drop=True)
        if len(x) != (len(x.trade_date.unique())) or not len(x):
            raise ValueError('Missing/duplicate cached dates')
        if (x.trade_date >= pd.Timestamp(settings['protected_start'])).any():
            raise ValueError('Protected date in score cache')
        keep = ['trade_date', 'target_up'] + ([] if outer else ['inner_fold'])
        if frames:
            pd.testing.assert_frame_equal(frames[0][keep], x[keep])
        frames.append(x[keep + ['probability_up', 'train_prior']].rename(
            columns={'probability_up': name+'_p', 'train_prior': name+'_prior'}))
    result = frames[0]
    for x in frames[1:]:
        result = result.merge(x.drop(columns=['target_up']+([] if outer else ['inner_fold'])),
                              on='trade_date', validate='one_to_one')
    if not outer:
        if result.groupby('inner_fold').size().to_dict() != {1:60, 2:60}:
            raise ValueError('Expected two existing historical 60-session windows')
        if result[result.inner_fold.eq(1)].trade_date.max() >= result[result.inner_fold.eq(2)].trade_date.min():
            raise ValueError('Calibration must precede selection')
    return result


def arrays(rows, members):
    return (rows[[n+'_p' for n in members]].to_numpy(float),
            rows[[n+'_prior' for n in members]].to_numpy(float))
