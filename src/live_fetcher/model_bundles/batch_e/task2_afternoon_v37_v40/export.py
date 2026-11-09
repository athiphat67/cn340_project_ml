"""Build-time conversion to plain numeric NPZ arrays; no pickle classes at inference."""
import json
from pathlib import Path
import numpy as np
import torch


def scaler(s):return dict(mean=s.mean_,scale=s.scale_)


def prep(p):return dict(parameters=list(p.parameters),alignment=p.alignment,n_fft=8,hop=2,slots=31)


def reducer(p):
    if hasattr(p,'steps'):
        s,pca=p[0],p[1]
        return dict(scaler=scaler(s),pca=dict(components=pca.components_,mean=pca.mean_,variance=pca.explained_variance_,whiten=pca.whiten))
    return dict(scaler=scaler(p),pca=None)


def model_dict(model,symbol,threshold):
    if symbol=='ADVANC':
        inner=model.inner;base=inner.base
        result=dict(symbol=symbol,candidate='B_USdirection_closed_C10',base_prep=prep(base.prep),spectral_scaler=scaler(base.scaler),
            context_scaler=scaler(inner.context_scaler),centers=base.centers,gamma=base.gamma,coefficient=inner.head.coef_,intercept=inner.head.intercept_)
    else:
        result=dict(symbol=symbol,candidate='C_joint_rbf_C10',base_prep=prep(model.base.prep),transfer_prep=prep(model.transfer.prep),
            states=[{k:v.detach().cpu().numpy() for k,v in s.items()} for s in model.transfer.states],encoder_spec=model.transfer.config['network'],
            reducers=[reducer(p) for p in model.reducers],centers=model.centers,gamma=model.gamma,coefficient=model.head.coef_,intercept=model.head.intercept_)
    result.update(threshold=float(threshold),stage='FINAL_REFIT',train_end=model.evidence['train_end'],training_rows=model.evidence['train_rows'],format_version=1)
    return result


def write_numeric(model,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);arrays={}
    def encode(v):
        if isinstance(v,np.ndarray):
            key='a'+str(len(arrays));arrays[key]=v;return dict(array=key)
        if isinstance(v,np.generic):return v.item()
        if isinstance(v,dict):return {k:encode(x) for k,x in v.items()}
        if isinstance(v,(tuple,list)):return [encode(x) for x in v]
        return v
    spec=encode(model);stem=model['symbol']+'_afternoon'
    np.savez_compressed(folder/(stem+'.npz'),**arrays)
    (folder/(stem+'.json')).write_text(json.dumps(spec,indent=2,allow_nan=False)+'\n',encoding='utf-8')
