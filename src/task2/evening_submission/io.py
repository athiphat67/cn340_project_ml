"""Explicit paths, checksums and label-free signal interchange."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd


def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def read_json(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def text_sha256(path):
    """Keep text provenance stable across Git LF/CRLF checkout conversion."""
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def checked_source(root,run,name):
    folder=Path(root)/run;path=folder/name
    if sha256(path)!=read_json(folder/'checksums.json')[name]:raise ValueError('Source checksum mismatch: '+name)
    return path


def load_signal_input(metadata,signals):
    row=read_json(metadata)
    if any(k in row for k in ['target_up','candidate_open','target_daily_close']):raise ValueError('Input must be label-free')
    data=pd.DataFrame([row]);data['trade_date']=pd.to_datetime(data.trade_date)
    packs={}
    with np.load(signals,allow_pickle=False) as arrays:
        for view in ['am','pm','am5','peer5']:
            prefix=view+'__'
            if prefix+'source_dates' not in arrays:continue
            pack={k.removeprefix(prefix):arrays[k] for k in arrays.files if k.startswith(prefix)}
            pack['source_dates']=pd.DatetimeIndex(pack['source_dates'])
            if pack['values'].ndim!=3 or pack['values'].shape[:2]!=(1,2) or pack['mask'].shape!=(1,pack['values'].shape[-1]):raise ValueError('Invalid signal dimensions')
            if pack['mask'].dtype!=np.bool_ or not np.isfinite(pack['values']).all():raise ValueError('Invalid signal values/mask')
            packs[view]=pack
    return data,packs


def save_signal_input(folder,symbol,data,packs,index):
    # These are historical, label-free diagnostic examples, never fake future days.
    row=data.iloc[index]
    keys=['symbol','trade_date','feature_max_bar_end','daily_history_date','morning_observed_bars']
    metadata={k:str(row[k]) if isinstance(row[k],(pd.Timestamp,np.datetime64)) else row[k].item() if isinstance(row[k],np.generic) else row[k] for k in keys}
    write_json(folder/f'{symbol}_example.json',metadata);arrays={}
    for view,pack in packs.items():
        for key,value in pack.items():
            arrays[view+'__'+key]=np.asarray(value)[[index]]
    np.savez_compressed(folder/f'{symbol}_example.npz',**arrays)
