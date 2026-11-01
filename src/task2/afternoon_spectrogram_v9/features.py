"""Same signed STFT normalization with explicitly typed M1/M5 cadence."""
from types import SimpleNamespace
import numpy as np
import pandas as pd
from src.task1.preopen_spectrogram_v8.features import MinuteTransform


def candidates(settings):
    return [dict(id=name, views=['am' if name == 'A_m1' else 'am5'], criterion='bce',
                 pretrain=name == 'C_m5_pretrain', interval='1m' if name == 'A_m1' else '5m')
            for name in settings['candidate_ids']]


class Transform:
    def __init__(self, spec, settings):
        self.spec, self.settings, self.columns = spec, settings, []

    def adapt(self, packs, data):
        pack = packs[self.spec['views'][0]]
        return SimpleNamespace(minute={self.spec['interval']: (pack['values'], pack['mask'])},
                               target_dates=pd.DatetimeIndex(data.trade_date), minute_source_dates=pack['source_dates'])

    def fit(self, packs, data, indices):
        pack = packs[self.spec['views'][0]]
        scale = {**self.settings['scales'][0], 'interval': self.spec['interval'],
                 'minutes': 1 if self.spec['interval'] == '1m' else 5, 'slots': pack['values'].shape[-1]}
        self.layouts = [{**self.settings['network'], 'minute_scales': [scale]}]
        self.fit_dates = data.trade_date.iloc[indices].dt.strftime('%Y-%m-%d').tolist()
        self.prep = MinuteTransform(self.layouts[0], dict(spectral_std_floor=self.settings['std_floor'], minute_signals=self.settings['signals']))
        self.prep.fit(self.adapt(packs, data), indices)
        return self

    def transform(self, packs, data, indices):
        return [self.prep.transform(self.adapt(packs, data), indices)], np.zeros((len(indices), 0), np.float32)
