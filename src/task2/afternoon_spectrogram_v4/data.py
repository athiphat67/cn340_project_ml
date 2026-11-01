"""Fixed-clock M1 signals; no interpolation or session-gap compression."""
from datetime import datetime
import numpy as np
import pandas as pd

from src.task2.afternoon.audit import BAR_COLUMNS
from src.task2.afternoon.data import read_development,validate_bars


def clock_signal(bars,day,start,end,timezone):
    lo=pd.Timestamp(datetime.combine(pd.Timestamp(day).date(),pd.Timestamp(start).time()),tz=timezone)
    hi=pd.Timestamp(datetime.combine(pd.Timestamp(day).date(),pd.Timestamp(end).time()),tz=timezone)
    slots=int((hi-lo).total_seconds()/60)
    values=np.zeros((2,slots),dtype=np.float32); mask=np.zeros(slots,dtype=bool)
    group=bars.loc[bars.is_complete.eq(True)&(bars.timestamp>=lo)&(bars.bar_end<=hi)].sort_values('timestamp')
    previous=None
    for row in group.itertuples():
        index=int((row.timestamp-lo).total_seconds()/60)
        aligned=(row.timestamp-lo).total_seconds()%60==0 and row.bar_end-row.timestamp==pd.Timedelta(minutes=1)
        if not aligned or not 0<=index<slots: continue
        if previous is not None and row.timestamp-previous.timestamp==pd.Timedelta(minutes=1):
            values[:,index]=[10000*np.log(row.close/previous.close),10000*np.log(row.high/row.low)]
            mask[index]=True
        previous=row
    return values,mask


def build_packs(data,minute,contract,settings):
    validate_bars(minute,contract)
    grouped={(s,pd.Timestamp(d)):g for (s,d),g in minute.groupby(['symbol','trade_date'],sort=False)}
    empty=minute.iloc[:0]
    packs={}
    for view,start,end in [('am',settings['morning_start'],settings['morning_end']),
                           ('pm',settings['prior_pm_start'],settings['prior_pm_end'])]:
        values=[]; masks=[]; dates=[]
        for row in data.itertuples():
            day=pd.Timestamp(row.trade_date if view=='am' else row.daily_history_date)
            if view=='pm' and day>=row.trade_date: raise ValueError('Prior PM must precede target day')
            bars=grouped.get((row.symbol,day),empty)
            x,m=clock_signal(bars,day,start,end,contract.settings['timezone'])
            values.append(x); masks.append(m); dates.append(day)
        packs[view]={'values':np.stack(values),'mask':np.stack(masks),'source_dates':pd.DatetimeIndex(dates)}
    return packs


def load_packs(data,contract,settings):
    minute=read_development(contract.input_path('minute'),contract,BAR_COLUMNS)
    return build_packs(data,minute,contract,settings)


def support_report(packs,settings):
    result={}
    for view,pack in packs.items():
        result[view]={}
        for scale in settings['scales']:
            n,hop=scale['n_fft'],scale['hop']
            support=np.lib.stride_tricks.sliding_window_view(pack['mask'],n,axis=-1)[:,::hop].all(-1)
            counts=support.sum(1)
            result[view][str(n)]={'days':len(counts),'no_support':int((counts==0).sum()),
                'valid_windows_quantiles':np.quantile(counts,[0,.25,.5,.75,1]).tolist()}
    return result
