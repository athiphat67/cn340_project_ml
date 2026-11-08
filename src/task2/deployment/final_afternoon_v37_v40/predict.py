"""Label-free afternoon inference CLI and Python API; no network access or refitting."""
import argparse,hashlib,json,re
from pathlib import Path
import numpy as np
import pandas as pd
import torch
if __package__:
    from .features import admit_bars,partial_signals,peer_features,market_features,PEERS
    from .models import load_numeric,probability,image
else:
    from features import admit_bars,partial_signals,peer_features,market_features,PEERS
    from models import load_numeric,probability,image


def digest(path):
    path=Path(path);data=path.read_bytes()
    if path.suffix.lower() in ['.py','.json','.csv','.md','.txt'] or path.name=='.gitattributes':data=data.replace(b'\r\n',b'\n')
    return hashlib.sha256(data).hexdigest()


def load_model(symbol,package=None):
    package=Path(package or Path(__file__).parent).resolve();manifest=json.loads((package/'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('input_contract_id')!='partial-M5-31-right-periodicHann8-hop2-v37-v40' or manifest.get('sessions')!=['afternoon']:
        raise ValueError('Wrong package session or feature representation')
    if symbol not in manifest['models']:raise ValueError('Expected ADVANC or KBANK')
    for name in manifest['models'][symbol]['files']:
        p=(package/name).resolve()
        if not p.is_relative_to(package) or digest(p)!=manifest['file_sha256'][name]:raise ValueError('Model integrity failed: '+name)
    model=load_numeric(package/'models',symbol)
    if model['symbol']!=symbol or model['stage']!='FINAL_REFIT' or model['candidate']!=manifest['models'][symbol]['candidate']:raise ValueError('Model/manifest mismatch')
    return model


def predict(symbol,bars,markets,trade_date,as_of,calendar,package=None):
    date=pd.Timestamp(trade_date)
    if date.tzinfo is not None or date!=date.normalize():raise ValueError('trade_date must be an ISO local date')
    now=pd.Timestamp(as_of)
    if now.tzinfo is None:raise ValueError('as_of must have an explicit timezone')
    now=now.tz_convert('Asia/Bangkok');cutoff=date.tz_localize('Asia/Bangkok')+pd.Timedelta('12h30min')
    if now.tz_localize(None).normalize()!=date:raise ValueError('as_of and trade_date disagree')
    if now<cutoff or now>=date.tz_localize('Asia/Bangkok')+pd.Timedelta('13h'):
        return dict(status='no_signal',symbol=symbol,trade_date=str(date.date()),reason='Run at or after12:30 and strictly before13:00 Bangkok; no backdated forecast')
    dates=pd.DatetimeIndex(pd.to_datetime(list(calendar)))
    if dates.tz is not None or dates.has_duplicates or not dates.is_monotonic_increasing:raise ValueError('Sorted unique local SET calendar required')
    if date not in dates:raise ValueError('Target date is not in supplied SET trading calendar')
    model=load_model(symbol,package)
    if date<=pd.Timestamp(model['train_end']):raise ValueError('Prediction date must be after final training')
    required=[symbol]+(PEERS if symbol=='KBANK' else [])
    admitted=admit_bars(bars,date,required,cutoff);own=admitted.loc[admitted.symbol.eq(symbol)]
    if own.empty:return dict(status='no_signal',symbol=symbol,trade_date=str(date.date()),reason='No admitted target-stock morning observations')
    x,mask=partial_signals(own)
    public,lineage=market_features(markets,date,'market_close' if symbol=='ADVANC' else 'conservative',cutoff,symbol=='KBANK')
    if symbol=='KBANK':
        peer=np.concatenate([peer_features(admitted.loc[admitted.symbol.eq(s)]) for s in PEERS]);context=np.r_[peer,public]
    else:context=public
    torch.set_num_threads(2)
    p=float(probability(model,x[None],mask[None],context[None])[0]);threshold=float(model['threshold'])
    frames=int(image(x[None],mask[None],model['base_prep'])[0,-1,0].sum())
    return dict(status='forecast',symbol=symbol,session='afternoon',trade_date=str(date.date()),score_up=p,
        probability_up=p,threshold=threshold,predicted_up=bool(p>=threshold),prediction='Up' if p>=threshold else 'NotUp',
        class_mapping={'0':'NotUp','1':'Up'},candidate=model['candidate'],model_stage=model['stage'],train_end=model['train_end'],
        cutoff=cutoff.isoformat(),as_of=now.isoformat(),observed_target_minutes=len(own),valid_spectral_frames=frames,public_lineage=lineage,
        target='official_raw_close_same_day > first_observed_afternoon_M1_Open; equality=NotUp')


def read_csv(path,instant_columns):
    f=pd.read_csv(path)
    for col in instant_columns:
        if col not in f:raise ValueError('Missing timestamp column: '+col)
        if not f[col].astype(str).str.contains(r'(?:Z|[+-]\d\d:\d\d)$',regex=True).all():raise ValueError('Explicit UTC offset required in '+col)
        f[col]=pd.to_datetime(f[col],utc=True).dt.tz_convert('Asia/Bangkok')
    return f


def main():
    p=argparse.ArgumentParser();p.add_argument('--symbol',choices=['ADVANC','KBANK'],required=True);p.add_argument('--date',required=True)
    p.add_argument('--as-of',required=True);p.add_argument('--bars',required=True);p.add_argument('--calendar',required=True)
    p.add_argument('--sp500',required=True);p.add_argument('--nasdaq',required=True);p.add_argument('--vix');p.add_argument('--package')
    a=p.parse_args();markets={'SP500':read_csv(a.sp500,['available_at']),'NASDAQCOM':read_csv(a.nasdaq,['available_at'])}
    if a.vix:markets['VIX']=read_csv(a.vix,['available_at'])
    result=predict(a.symbol,read_csv(a.bars,['timestamp','bar_end','available_at']),markets,a.date,a.as_of,pd.read_csv(a.calendar).trade_date,package=a.package)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=='__main__':main()
