"""Pinned research inference from actual spectrogram tensors and as-of metadata."""
import numpy as np
import pandas as pd
from src.task2.afternoon.predict import predict_row
from src.task2.afternoon_v2.policy import NotUpPredictor


def predict_bundle(bundle,packs,data,index,created_at):
    row=data.iloc[index]; day=pd.Timestamp(row.trade_date)
    if day<=pd.Timestamp(bundle['selection_max_date']): raise ValueError('Selection already saw this date')
    for view in ['am','pm']:
        source=packs[view]['source_dates'][index]
        if pd.isna(source) or (view=='am' and source!=day) or (view=='pm' and source>=day):
            raise ValueError('Invalid spectral source date')
    gate={**bundle,'threshold':bundle['selection']['selected']['threshold'],
          'feature_columns':[],'components':[{'columns':[],'models':[NotUpPredictor()]}]}
    if not np.isfinite(float(row.morning_observed_bars)): raise ValueError('Invalid observation count')
    record=predict_row(gate,row,created_at)
    name=bundle['selection']['selected']['id']; model_name='S2_direction' if name=='S6_late_mean' else name
    columns=bundle['models'][model_name].prep.columns
    if any(c.startswith('pm_') for c in columns):
        history=pd.Timestamp(row.get('pm_history_date'))
        if pd.isna(history) or history>=day: raise ValueError('Numeric PM history must precede target day')
    # No target labels, actual opening, or actual daily close are consumed here.
    p=float(bundle['models'][model_name].predict(packs,data,np.array([index]))[0])
    if name=='S6_late_mean':
        model=bundle['models']['tabular_control']; weight=bundle['settings']['ensemble_weight']
        tab=float(model.predict_proba(data.iloc[[index]][model.columns].to_numpy())[:,1][0])
        p=weight*p+(1-weight)*tab
    threshold=bundle['selection']['selected']['threshold']
    if not np.isfinite(p) or not 0<=p<=1: raise ValueError('Invalid probability')
    record.update(probability_up=p,threshold=threshold,prediction='UP' if p>=threshold else 'Not Up',
                  candidate=name,live_ready=False,selection_max_date=bundle['selection_max_date'])
    return record
