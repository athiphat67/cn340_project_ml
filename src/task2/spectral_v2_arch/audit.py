"""Real-input provenance, identical-row and cutoff mutation gates."""
from __future__ import annotations

import time
import numpy as np
import pandas as pd
from cnn_arch.data import original_history, inner_partition, audit_target_prices
from v3_arch.config import config_hash
from .data import prepare_data
from .comparison import implementation_hash, _baseline
from .representations import wavelet_metadata, transform


def audit_inputs(cfg: dict) -> dict:
    started = time.perf_counter()
    combined,hashes = original_history(cfg)
    stocks = {}
    for symbol in cfg['data']['symbols']:
        print(f'{symbol}: checking all spectral rows and cutoff mutations',flush=True)
        data = prepare_data(combined,symbol,cfg)
        membership = data.membership
        _baseline(symbol,cfg,membership,hashes)
        for fold in membership.folds:
            inner_partition(membership,fold.train,cfg)
            if membership.outcome_date.iloc[fold.train].max()>=membership.prediction_date.iloc[fold.valid[0]]:
                raise ValueError('outer training outcomes are not available before validation cutoff')
        for kind in ('other_stock','label_bars'):
            changed = combined.copy()
            mask = changed.symbol.ne(symbol) if kind=='other_stock' else changed.timestamp.dt.strftime('%H:%M').eq('16:00')
            changed.loc[mask,['open','high','low','close']] *= 1.02
            other = prepare_data(changed,symbol,cfg,reference=membership.reference)
            for key in data.tensors:
                if not np.array_equal(data.tensors[key],other.tensors[key]):
                    raise ValueError(f'{kind} changed {symbol} {key}')
            del other
        row = len(membership.y)//2
        date = pd.Timestamp(membership.prediction_date.iloc[row])
        for kind in ('future','pre_cutoff'):
            changed = combined.copy()
            mask = (changed.symbol.eq(symbol)&changed.trade_date.gt(date) if kind=='future'
                    else changed.symbol.eq(symbol)&changed.trade_date.eq(date)&changed.timestamp.dt.strftime('%H:%M').eq('15:30'))
            changed.loc[mask,['open','high','low','close']] *= 1.01
            other = prepare_data(changed,symbol,cfg,reference=membership.reference)
            for key in data.tensors:
                equal = np.array_equal(data.tensors[key][row],other.tensors[key][row])
                if equal!=(kind=='future'):
                    raise ValueError(f'{kind} mutation gate failed for {symbol} {key}')
            del other
        # Independent direct/FFT backend comparison on a fixed signed signal.
        prices = np.exp(np.linspace(0,.1,201)+.01*np.sin(np.arange(201)))
        rep = cfg['representation']
        np.testing.assert_allclose(transform(prices,'signed_cwt',rep),
            transform(prices,'signed_cwt',{**rep,'cwt_method':'conv'}),rtol=1e-5,atol=1e-7)
        stocks[symbol] = {'pass':True,'target_contract':audit_target_prices(combined,symbol,cfg),
            'identity_hash':membership.identity_hash,
            'train_rows':int(membership.split.eq('train').sum()),'valid_rows':int(membership.split.eq('valid').sum()),
            'tensor_shapes':{f'{key[0]}_{key[1]}':list(value.shape) for key,value in data.tensors.items()},
            'fold_counts':[[len(fold.train),len(fold.valid)] for fold in membership.folds],
            'checks':['exact_reference_rows_targets_folds','all_20_60_session_inputs',
                      'inner_outer_label_availability','other_stock_invariance','all_label_bar_invariance',
                      'future_invariance','pre_cutoff_control','wavelet_fft_conv_agreement','baseline_provenance']}
    if original_history(cfg)[1]!=hashes:
        raise ValueError('original files changed during audit')
    return {'pass':True,'input_hashes':hashes,'stocks':stocks,'test_scored':False,
            'config_hash':config_hash(cfg),'implementation_hash':implementation_hash(),
            'wavelet':wavelet_metadata(cfg['representation']),'audit_seconds':time.perf_counter()-started}
