"""Build peer morning views from raw bars, never peer label availability."""
import numpy as np
from src.task2.afternoon_context_v13.data import load_inputs as load_base
from src.task2.afternoon_spectrogram_v9.data import load_five

PEER={'ADVANC':'KBANK','KBANK':'ADVANC'}


def load_inputs(settings,contract,out):
    data,packs=load_base(settings,contract,out)
    rows=data[['symbol','trade_date']].copy();rows['symbol']=rows.symbol.map(PEER)
    packs['peer5']=load_five(rows,contract,settings)
    packs['peer5']['source_symbols']=rows.symbol.to_numpy(str)
    np.savez_compressed(out/'peer_signals.npz',**{k:(v.to_numpy() if k=='source_dates' else v) for k,v in packs['peer5'].items()})
    return data,packs
