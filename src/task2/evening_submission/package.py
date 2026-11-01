"""Freeze the requested candidates; preserve their original final thresholds."""
from copy import deepcopy
from pathlib import Path
from importlib.metadata import version
import json
import shutil
import zipfile
import joblib
import numpy as np
import pandas as pd
import torch
import yaml
from .io import sha256,text_sha256,read_json,write_json,checked_source,save_signal_input,load_signal_input


def metrics(frame):
    if len(frame)!=363 or frame.trade_date.nunique()!=363:raise ValueError('Expected original363 dates per stock')
    if pd.to_datetime(frame.trade_date).max()>=pd.Timestamp('2025-02-26'):raise ValueError('Protected dates')
    truth=frame.target_up.to_numpy(int);pred=frame.predicted_up.to_numpy(int)
    if not np.isin(truth,[0,1]).all() or not np.isin(pred,[0,1]).all():raise ValueError('Invalid binary values')
    return dict(n=len(frame),correct=int((pred==truth).sum()),accuracy=float((pred==truth).mean()),
                baseline_correct=int((truth==0).sum()),baseline_accuracy=float((truth==0).mean()),
                up_true=int(((pred==1)&(truth==1)).sum()),up_false=int(((pred==1)&(truth==0)).sum()))


def freeze(bundle,candidate):
    choice=deepcopy(next(c for c in bundle['selection']['candidates'] if c['id']==candidate))
    result={**bundle,'models':{candidate:bundle['models'][candidate]},
            'settings':{**bundle['settings'],'candidate_ids':[candidate]},
            'selection':{'selected':choice,'selected_policy':candidate,'candidates':[choice]},
            'submission_selection':'USER_FROZEN_AFTER_DEVELOPMENT_COMPARISON',
            'original_selected_candidate':bundle['selection']['selected']['id']}
    # No estimator fitting, probability adjustment or threshold replacement.
    return result


def load_cached_inputs(root,settings):
    source=settings['signal_cache'];files=settings['signal_files']
    data=pd.read_parquet(checked_source(root,source,'dataset_combined.parquet'))
    if data.trade_date.max()>=pd.Timestamp('2025-02-26'):raise ValueError('Protected signal cache')
    packs={}
    for view,name in files.items():
        with np.load(checked_source(root,source,name),allow_pickle=False) as raw:
            packs[view]={k:raw[k] for k in raw.files}
            packs[view]['source_dates']=pd.DatetimeIndex(packs[view]['source_dates'])
    return data,packs


def prepare(config,archive_root,output):
    config=Path(config).resolve();root=config.parent.parent;s=yaml.safe_load(config.read_text(encoding='utf-8'))
    source=Path(archive_root).resolve();out=Path(output).resolve()
    if out.exists():raise ValueError('Output already exists; choose a new folder')
    torch.set_num_threads(s['cpu_threads']);data,packs=load_cached_inputs(source,s)
    out.mkdir(parents=True,exist_ok=False);records=[];all_predictions=[]
    versions={p:version(p) for p in s['runtime_packages']}
    provenance=read_json(root/'src/task2/evening_submission/SOURCE_IMPORTS.json')['sha256']
    for name,digest in provenance.items():
        if text_sha256(root/name)!=digest:raise ValueError('Imported source changed: '+name)
    for symbol,selection in s['selected'].items():
        run=selection['run'];name=selection['candidate'];filename=f'{symbol}_spectrogram_research.joblib'
        bundle_path=checked_source(source,run,filename);original=joblib.load(bundle_path)
        if original['symbol']!=symbol:raise ValueError('Wrong stock bundle')
        bundle=freeze(original,name);chosen=bundle['models'][name]
        predictions=pd.read_csv(checked_source(source,run,'fixed_predictions.csv'))
        frame=predictions[predictions.symbol.eq(symbol)&predictions.candidate.eq(name)].sort_values('trade_date').copy()
        score=metrics(frame)
        if score['correct']!=selection['expected_correct'] or score['baseline_correct']!=250:raise ValueError('Historical score changed')
        all_predictions.append(frame)
        indices=np.flatnonzero(data.symbol.eq(symbol)&~data.weak_label)
        samples=indices[-s['replay_rows']:]
        clean=data.drop(columns=[c for c in ['target_up','candidate_open','target_daily_close'] if c in data])
        before=original['models'][name].predict(packs,clean,samples);after=chosen.predict(packs,clean,samples)
        np.testing.assert_allclose(before,after,rtol=0,atol=1e-12)
        model_path=out/f'{symbol}_submission.joblib';joblib.dump(bundle,model_path,compress=3)
        reread=joblib.load(model_path);np.testing.assert_allclose(before,reread['models'][name].predict(packs,clean,samples),rtol=0,atol=1e-12)
        index=int(indices[-1]);save_signal_input(out,symbol,clean,packs,index)
        q,mini=load_signal_input(out/f'{symbol}_example.json',out/f'{symbol}_example.npz')
        expected=float(chosen.predict(packs,clean,[index])[0]);actual=float(reread['models'][name].predict(mini,q,[0])[0])
        if abs(actual-expected)>s['probability_tolerance']:raise ValueError('Single-row interchange changed probability')
        records.append(dict(symbol=symbol,candidate=name,version=selection['version'],source_run=run,
              source_bundle_sha256=sha256(bundle_path),bundle_file=model_path.name,final_threshold=bundle['selection']['selected']['threshold'],
              training_max_date=bundle['training_max_date'],selection_max_date=bundle['selection_max_date'],
              historical_fixed_policy=score,example_probability_up=expected,
              example_status='HISTORICAL_TRAINING_ROW_REPLAY_NOT_FORECAST_OR_ACCURACY',replayed_source_rows=len(samples),
              original_selected_candidate=original['selection']['selected']['id']))
    pd.concat(all_predictions,ignore_index=True).to_csv(out/'historical_fixed_predictions.csv',index=False)
    manifest=dict(status='COURSEWORK_PROVISIONAL_RESEARCH_ONLY',selected_by='USER_AFTER_REPEATED_DEVELOPMENT_COMPARISON',
             config_sha256=text_sha256(config),config_file=str(config.relative_to(root)).replace('\\','/'),runtime=versions,models=records,
             target='same-day official raw close > provisional first-M1 afternoon open; equal/down = Not Up',
             evaluation_period=['2023-09-01','2025-02-25'],independent_test=False,test_accessed=False,
             actual_auction_open_verified=False,live_ready=False,probability_tolerance=s['probability_tolerance'],
             cpu_threads=s['cpu_threads'],source_sha256=provenance,text_hash_format='SHA256 after CRLF-to-LF normalization; binary artifact hashes remain byte-exact',
             submission_source_sha256={str(p.relative_to(root)).replace('\\','/'):text_sha256(p) for p in Path(__file__).parent.glob('*.py')})
    write_json(out/'manifest.json',manifest)
    write_json(out/'checksums.json',{p.name:sha256(p) for p in out.iterdir() if p.is_file()})
    verify(out,root)
    archive=out.with_suffix('.zip')
    if archive.exists():raise ValueError('Archive already exists')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):z.write(p,str(Path(out.name)/p.name))
    return dict(package=str(out),archive=str(archive),archive_sha256=sha256(archive),models=records)


def verify(package,root):
    package=Path(package).resolve();root=Path(root).resolve();manifest=read_json(package/'manifest.json');torch.set_num_threads(manifest['cpu_threads'])
    for name,digest in read_json(package/'checksums.json').items():
        if sha256(package/name)!=digest:raise ValueError('Package checksum mismatch: '+name)
    for name,digest in manifest['source_sha256'].items():
        if text_sha256(root/name)!=digest:raise ValueError('Model implementation mismatch: '+name)
    for name,digest in manifest['submission_source_sha256'].items():
        if text_sha256(root/name)!=digest:raise ValueError('Submission implementation mismatch: '+name)
    if text_sha256(root/manifest['config_file'])!=manifest['config_sha256']:raise ValueError('Selection config changed')
    for name,expected in manifest['runtime'].items():
        if version(name)!=expected:raise ValueError('Runtime version mismatch: '+name)
    frame=pd.read_csv(package/'historical_fixed_predictions.csv');records=[]
    for record in manifest['models']:
        symbol,name=record['symbol'],record['candidate'];g=frame[frame.symbol.eq(symbol)&frame.candidate.eq(name)]
        if metrics(g)!=record['historical_fixed_policy']:raise ValueError('Historical metrics mismatch')
        bundle=joblib.load(package/record['bundle_file']);assert set(bundle['models'])=={name}
        if bundle['selection']['selected']['id']!=name or bundle['selection']['selected']['threshold']!=record['final_threshold']:raise ValueError('Frozen choice changed')
        q,mini=load_signal_input(package/f'{symbol}_example.json',package/f'{symbol}_example.npz')
        p=float(bundle['models'][name].predict(mini,q,[0])[0])
        if abs(p-record['example_probability_up'])>manifest['probability_tolerance']:raise ValueError('Probability replay failed')
        records.append(dict(symbol=symbol,candidate=name,accuracy=record['historical_fixed_policy']['accuracy'],
              final_threshold=record['final_threshold'],historical_example_probability=p,example_is_forecast=False))
    return dict(status='PASS',models=records,independent_test=False,live_ready=False)
