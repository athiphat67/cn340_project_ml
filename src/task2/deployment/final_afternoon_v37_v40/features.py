"""Exact selected-version input calculations, with live point-in-time admission."""
import numpy as np
import pandas as pd

PEERS=['BBL','KKP','KTB','TISCO']
PEER_FIELDS=['open_to_last_log_return','high_low_log_range','close_position','realized_volatility',
    'observed_fraction','imputed_fraction','available']+[f'{v}_{t}' for t in ['1000','1030','1100','1130','1200'] for v in ['log_return','coverage']]
MARKET_FIELDS=[s+'_'+v for s in ['SP500','NASDAQCOM'] for v in ['return1','return5','return20','vol20','age_days','missing']]+['VIX_'+v for v in ['level','return1','return5','range','relative20','vol20','age_days','missing']]


def local_dates(values):
    return pd.DatetimeIndex(values).tz_localize(None).normalize()


def admit_bars(bars,date,symbols,cutoff):
    needed={'symbol','timestamp','bar_end','available_at','open','high','low','close','is_complete','is_imputed'}
    if not needed.issubset(bars):raise ValueError('Missing M1 columns: '+str(sorted(needed-set(bars))))
    if {'target_up','official_close','afternoon_open','candidate_open','target_daily_close'}&set(bars):raise ValueError('Target fields are not inference inputs')
    for field in ['timestamp','bar_end','available_at']:
        if not isinstance(bars[field].dtype,pd.DatetimeTZDtype):raise ValueError('Timezone-aware timestamps required: '+field)
    b=bars.loc[bars.symbol.isin(symbols)].copy()
    for field in ['timestamp','bar_end','available_at']:b[field]=b[field].dt.tz_convert('Asia/Bangkok')
    minute=b.timestamp.dt.hour*60+b.timestamp.dt.minute
    keep=(b.timestamp.dt.tz_localize(None).dt.normalize().eq(date)&minute.ge(600)&minute.lt(750)&b.bar_end.le(cutoff)&b.available_at.le(cutoff))
    b=b.loc[keep].copy()
    if b.duplicated(['symbol','timestamp']).any():raise ValueError('Duplicate M1 observations')
    for field in ['is_complete','is_imputed']:
        if not b[field].isin([True,False]).all():raise ValueError('Boolean flags required')
        b[field]=b[field].astype(bool)
    b=b.loc[b.is_complete&~b.is_imputed].copy()
    if not (b.bar_end-b.timestamp).eq(pd.Timedelta('1min')).all():raise ValueError('M1 duration required')
    if not (b.timestamp.dt.second.eq(0)&b.timestamp.dt.microsecond.eq(0)&b.timestamp.dt.nanosecond.eq(0)).all():raise ValueError('Whole-minute M1 clock required')
    if (b.available_at<b.bar_end).any():raise ValueError('Finalized bar availability cannot precede its end')
    price=b[['open','high','low','close']].astype(float)
    if not np.isfinite(price).all().all() or (price<=0).any().any():raise ValueError('Positive finite OHLC required')
    if (price.high<price[['open','low','close']].max(axis=1)).any() or (price.low>price[['open','high','close']].min(axis=1)).any():raise ValueError('OHLC bounds invalid')
    b[['open','high','low','close']]=price
    return b.sort_values(['symbol','timestamp'])


def partial_signals(observed):
    groups=observed.sort_values('timestamp').groupby(observed.sort_values('timestamp').timestamp.dt.floor('5min'))
    bars=groups.agg(high=('high','max'),low=('low','min'),close=('close','last'))
    x=np.zeros((2,31),np.float32);seen=np.zeros(31,bool);close=np.zeros(31)
    if bars.empty:return x,seen
    slots=((bars.index.hour*60+bars.index.minute-595)//5).to_numpy()
    close[slots]=bars.close;seen[slots]=True
    paired=seen&np.r_[False,seen[:-1]];at=np.flatnonzero(paired)
    x[0,at]=np.log(close[at]/close[at-1])*1e4;x[1,slots]=np.log(bars.high/bars.low)*1e4;x[:,~paired]=0
    return x,paired


def peer_features(observed):
    if observed.empty:return np.zeros(17)
    o,c=observed.open.iloc[0],observed.close.iloc[-1];h,l=observed.high.max(),observed.low.min()
    r=np.diff(np.log(observed.close.to_numpy()));n=len(observed)
    values=[np.log(c/o),np.log(h/l),(c-l)/max(h-l,1e-8),np.sqrt((r*r).sum()),n/150,(150-n)/150,1.]
    minute=observed.timestamp.dt.hour*60+observed.timestamp.dt.minute
    for start in [600,630,660,690,720]:
        block=observed.loc[(minute>=start)&(minute<start+30)]
        values.extend([float(np.log(block.close.iloc[-1]/block.open.iloc[0])) if len(block) else 0.,len(block)/30])
    return np.asarray(values,float)


def market_features(markets,date,clock,cutoff,include_vix):
    arrays=[];lineage=[]
    for name in ['SP500','NASDAQCOM']+(['VIX'] if include_vix else []):
        if name not in markets:raise ValueError('Missing public history: '+name)
        f=markets[name].copy()
        required={'observed_date','close','available_at'}|({'open','high','low'} if name=='VIX' else set())
        if not required.issubset(f):raise ValueError('Missing public-history fields: '+name)
        if not isinstance(f.available_at.dtype,pd.DatetimeTZDtype):raise ValueError('Public available_at must carry timezone')
        f=f.loc[f.available_at.le(cutoff)].copy();f['observed_date']=pd.to_datetime(f.observed_date)
        if f.observed_date.dt.tz is not None:raise ValueError('observed_date must be a local source date, not an instant')
        f=f.sort_values('observed_date').reset_index(drop=True)
        if f.observed_date.duplicated().any():raise ValueError('Duplicate market observation date')
        cols=['close']+(['open','high','low'] if name=='VIX' else [])
        for col in cols:f[col]=f[col].astype(float)
        if not np.isfinite(f[cols]).all().all() or (f[cols]<=0).any().any():raise ValueError('Invalid public prices')
        if name=='VIX' and ((f.high<f[['open','low','close']].max(axis=1)).any() or (f.low>f[['open','high','close']].min(axis=1)).any()):raise ValueError('VIX OHLC invalid')
        dates=pd.DatetimeIndex(f.observed_date)
        if clock=='conservative':assumed=(dates+pd.Timedelta('2d')).tz_localize('Asia/Bangkok')
        else:
            time=pd.Timedelta('16h15min' if name=='VIX' else '16h')
            assumed=(dates+time).tz_localize('America/New_York').tz_convert('Asia/Bangkok')+pd.Timedelta('60min')
        close=f.close;r=np.log(close/close.shift(1))
        if name!='VIX':fin=np.column_stack([r,np.log(close/close.shift(5)),np.log(close/close.shift(20)),r.rolling(20,min_periods=20).std(ddof=0)])
        else:
            fin=np.column_stack([close/100,r,np.log(close/close.shift(5)),np.log(f.high/f.low),np.log(close/close.rolling(20,min_periods=20).mean()),r.rolling(20,min_periods=20).std(ddof=0)])
            # Match V37's reuse of V34 financial features: all six are zero
            # together during financial warmup, then explicitly realigned.
            fin[~np.isfinite(fin).all(1)]=np.nan
        valid=np.flatnonzero(assumed<=cutoff)
        if len(valid):
            i=int(valid[-1]);age=int((date-f.observed_date.iloc[i]).days);values=fin[i].copy();missing=not np.isfinite(values).all() or age>10
            observation=str(f.observed_date.iloc[i].date())
        else:age=11;values=np.zeros(fin.shape[1]);missing=True;observation=None
        if missing:values[:]=0
        arrays.append(np.r_[values,11 if missing else age,float(missing)])
        lineage.append(dict(source=name,observed_date=observation,clock=clock,missing=missing))
    return np.concatenate(arrays),lineage
