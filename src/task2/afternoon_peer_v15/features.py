"""Independent Train-only moments for each target or peer view."""
from types import SimpleNamespace
import numpy as np
import pandas as pd
from src.task1.preopen_spectrogram_v8.features import MinuteTransform


class Transform:
    def __init__(self,spec,settings):self.spec,self.settings,self.columns=spec,settings,[]

    def adapt(self,pack,data):
        return SimpleNamespace(minute={'5m':(pack['values'],pack['mask'])},target_dates=pd.DatetimeIndex(data.trade_date),minute_source_dates=pack['source_dates'])

    def fit(self,packs,data,indices):
        self.fit_dates=data.trade_date.iloc[indices].dt.strftime('%Y-%m-%d').tolist()
        self.layouts=[];self.transforms=[]
        for view in self.spec['views']:
            scale={**self.settings['scales'][0],'interval':'5m','minutes':5,'slots':packs[view]['values'].shape[-1]}
            layout={**self.settings['network'],'minute_scales':[scale]}
            prep=MinuteTransform(layout,dict(spectral_std_floor=self.settings['std_floor'],minute_signals=self.settings['signals']))
            prep.fit(self.adapt(packs[view],data),indices)
            self.layouts.append(layout);self.transforms.append(prep)
        return self

    def transform(self,packs,data,indices):
        return [p.transform(self.adapt(packs[v],data),indices) for v,p in zip(self.spec['views'],self.transforms)],np.zeros((len(indices),0),np.float32)
