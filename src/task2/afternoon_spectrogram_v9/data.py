"""Read only allowed dates, keep complete observed 5-minute clock slots."""
import json
import numpy as np
import pandas as pd
from src.task2.afternoon.audit import BAR_COLUMNS, sha256
from src.task2.afternoon.data import read_development, validate_bars


def clock(bars, day, start, end, timezone):
    lo = pd.Timestamp(str(pd.Timestamp(day).date())+' '+start, tz=timezone)
    hi = pd.Timestamp(str(pd.Timestamp(day).date())+' '+end, tz=timezone)
    slots = int((hi-lo).total_seconds()/300)
    values, observed = np.zeros((2, slots), np.float32), np.zeros(slots, bool)
    closes, ranges = np.zeros(slots), np.zeros(slots)
    for r in bars.itertuples():
        offset = (r.timestamp-lo).total_seconds()
        if not r.is_complete or offset < 0 or offset % 300 or r.bar_end > hi or r.bar_end-r.timestamp != pd.Timedelta(minutes=5):
            continue
        i = int(offset/300)
        if i >= slots: continue
        if observed[i]: raise ValueError('Duplicate clock slot')
        observed[i], closes[i], ranges[i] = True, r.close, np.log(r.high/r.low)*10000
    mask = observed & np.r_[False, observed[:-1]]
    for i in np.flatnonzero(mask):
        values[:, i] = [np.log(closes[i]/closes[i-1])*10000, ranges[i]]
    return values, mask


def load_five(data, contract, settings):
    path = contract.root/settings['minute5_path']
    checks = json.loads((path.parent/'checksums.json').read_text())
    if sha256(path) != settings['minute5_sha256'] or checks['outputs'][path.name] != settings['minute5_sha256']:
        raise ValueError('M5 checksum changed')
    bars = read_development(path, contract, BAR_COLUMNS)
    validate_bars(bars, contract)
    groups = {(s, pd.Timestamp(d)): g for (s, d), g in bars.groupby(['symbol', 'trade_date'])}
    values, masks = [], []
    for r in data.itertuples():
        x, m = clock(groups.get((r.symbol, pd.Timestamp(r.trade_date)), bars.iloc[:0]), r.trade_date,
                     settings['morning_start'], settings['morning_end'], contract.settings['timezone'])
        values.append(x); masks.append(m)
    return dict(values=np.stack(values), mask=np.stack(masks), source_dates=pd.DatetimeIndex(data.trade_date))
