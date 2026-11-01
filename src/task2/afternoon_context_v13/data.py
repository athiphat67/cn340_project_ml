"""Consume only hash-pinned admission artifacts, not V12 model outcomes."""
from pathlib import Path
import shutil
import numpy as np
import pandas as pd
from src.task2.afternoon.audit import sha256


def load_inputs(settings,contract,out):
    source=contract.root/settings['history_input_run']
    for name,digest in settings['history_input_sha256'].items():
        if sha256(source/name)!=digest:raise ValueError('Changed historical input '+name)
        shutil.copy2(source/name,out/name)
    data=pd.read_parquet(out/'dataset_combined.parquet')
    if data.trade_date.max()>=contract.date('protected_start'):raise ValueError('Protected rows')
    if not data.trade_date.is_monotonic_increasing or data.duplicated(['symbol','trade_date']).any():raise ValueError('Invalid population')
    original=pd.read_parquet(contract.root/settings['input_run']/'dataset.parquet')
    pd.testing.assert_frame_equal(data.loc[~data.weak_label,original.columns].reset_index(drop=True),original,check_dtype=False)
    packs={}
    for view in ['am','pm','am5']:
        with np.load(out/f'combined_{view}.npz') as x:
            packs[view]=dict(values=x['values'],mask=x['mask'],source_dates=pd.DatetimeIndex(x['source_dates']))
    if not np.array_equal(packs['am5']['source_dates'].to_numpy(),data.trade_date.to_numpy()):raise ValueError('M5 day alignment')
    return data,packs
