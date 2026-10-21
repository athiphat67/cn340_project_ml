"""New inputs attached to the unchanged reference memberships and targets."""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from cnn_arch.data import SpectralDataset, prepare_data as reference_data
from v3_arch.features import FEATURE_BAR_TIMES
from .representations import transform


@dataclass
class SpectralInputs:
    membership: SpectralDataset
    tensors: dict[tuple[str,int],np.ndarray]


def prepare_data(combined: pd.DataFrame, symbol: str, cfg: dict,
                 reference: pd.DataFrame | None = None) -> SpectralInputs:
    membership = reference_data(combined,symbol,cfg,reference=reference)
    own = combined.loc[combined.symbol.eq(symbol)].sort_values('timestamp',kind='stable')
    times = {value.strftime('%H:%M') for value in FEATURE_BAR_TIMES}
    visible = own.loc[own.timestamp.dt.strftime('%H:%M').isin(times)]
    sessions = list(visible.groupby('trade_date',sort=True))
    positions = {pd.Timestamp(date):index for index,(date,_) in enumerate(sessions)}
    tensors = {(name,lookback):[] for name in cfg['representation']['candidates']
               for lookback in cfg['representation']['lookbacks']}
    for date in membership.prediction_date:
        endpoint = positions[pd.Timestamp(date)]
        for lookback in cfg['representation']['lookbacks']:
            start = endpoint-lookback+1
            if start<1:
                raise ValueError('missing history for original row; dates cannot be dropped')
            chunks = [frame.close.to_numpy(dtype=float) for _,frame in sessions[start:endpoint+1]]
            if any(len(chunk)!=10 for chunk in chunks):
                raise ValueError('history must contain ten cutoff-visible bars per session')
            previous = sessions[start-1][1].close.iloc[-1]
            prices = np.r_[previous,np.concatenate(chunks)]
            for name in cfg['representation']['candidates']:
                tensors[(name,lookback)].append(transform(prices,name,cfg['representation']))
    arrays = {key:np.stack(value) for key,value in tensors.items()}
    arrays.update({('return_power',lookback):value for lookback,value in membership.tensors.items()})
    return SpectralInputs(membership,arrays)
