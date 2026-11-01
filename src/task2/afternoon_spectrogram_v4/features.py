"""Reuse the train-only Task 1 STFT transform without parity signals or weights."""
from types import SimpleNamespace
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from src.task1.preopen_spectrogram_v8.features import MinuteTransform


def candidates(settings):
    return [{'id':name,'views':['am','pm'] if name=='S4_prior_pm' else ['am'],
             'scales':settings['scales'] if name=='S3_multiscale' else settings['scales'][:1],
             'power_only':name=='S1_power','tabular':name=='S5_tabular_fusion'} for name in settings['candidate_ids'][:-1]]


def adapt(pack,dates):
    return SimpleNamespace(minute={'1m':(pack['values'],pack['mask'])},target_dates=pd.DatetimeIndex(dates),
                           minute_source_dates=pack['source_dates'])


class Transform:
    def __init__(self,spec,settings,columns):
        self.spec=spec; self.settings=settings; self.columns=columns if spec['tabular'] else []

    def fit(self,packs,data,indices):
        self.transforms=[]; self.layouts=[]
        self.fit_dates=data.trade_date.iloc[indices].dt.strftime('%Y-%m-%d').tolist()
        for view in self.spec['views']:
            scales=[{**s,'slots':packs[view]['values'].shape[-1]} for s in self.spec['scales']]
            layout={**self.settings['network'],'minute_scales':scales}
            transform=MinuteTransform(layout,{'spectral_std_floor':self.settings['std_floor'],'minute_signals':self.settings['signals']})
            transform.fit(adapt(packs[view],data.trade_date),indices)
            self.transforms.append(transform); self.layouts.append(layout)
        if self.columns:
            self.imputer=SimpleImputer(strategy='median',keep_empty_features=True)
            x=self.imputer.fit_transform(data.iloc[indices][self.columns])
            self.scaler=StandardScaler().fit(x)
        return self

    def transform(self,packs,data,indices):
        images=[]
        for view,prep in zip(self.spec['views'],self.transforms):
            image=prep.transform(adapt(packs[view],data.trade_date),indices)
            if self.spec['power_only']: image=image[:,[0,1,image.shape[1]-1]]
            images.append(image)
        tab=(self.scaler.transform(self.imputer.transform(data.iloc[indices][self.columns])).astype(np.float32)
             if self.columns else np.zeros((len(indices),0),dtype=np.float32))
        return images,tab
