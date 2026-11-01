"""Reject wrong peer stock/day before using the shared M5/deadline gate."""
import pandas as pd
from src.task2.afternoon_spectrogram_v9.predict import predict_bundle as base_predict
from .data import PEER


def predict_bundle(bundle,packs,data,index,created_at):
    name=bundle['selection']['selected']['id']
    if 'peer5' in bundle['models'][name].prep.spec['views']:
        pack=packs['peer5'];row=data.iloc[index]
        if pd.Timestamp(pack['source_dates'][index])!=pd.Timestamp(row.trade_date) or pack['source_symbols'][index]!=PEER[row.symbol]:
            raise ValueError('Peer stock/day mismatch')
    return base_predict(bundle,packs,data,index,created_at)
