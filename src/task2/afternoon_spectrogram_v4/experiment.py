"""Six registered real-image candidates; selection uses historical inner folds."""
import argparse
from datetime import datetime,timezone
from pathlib import Path
import json
from importlib.metadata import version
import platform
import sys
import joblib
import numpy as np
import pandas as pd
import torch
import yaml
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits

from src.task2.afternoon.audit import sha256
from src.task2.afternoon.contract import ContractError
from src.task2.afternoon_v2.protocol import load_protocol
from src.task2.afternoon_v2.selection import choose_threshold,candidate_rank,score_predictions
from src.task2.afternoon_v2.experiment import summarize
from src.task2.afternoon_v3.research import fit as fit_tabular,registry
from .data import load_packs,support_report
from .features import candidates
from .training import fit


def save(path,value): path.write_text(json.dumps(value,indent=2),encoding='utf-8')


def prefix(data,symbol,cutoff):
    indices=np.flatnonzero(data.symbol.eq(symbol)&(data.trade_date<pd.Timestamp(cutoff)))
    return indices[:-1]  # registered one-eligible-session embargo


def fit_all(packs,data,indices,specs,settings,columns,groups,base,tab_settings,symbol,cutoff):
    models={}
    for spec in specs:
        print(f"FIT {symbol} {pd.Timestamp(cutoff).date()} {spec['id']}",flush=True)
        models[spec['id']]=fit(packs,data,indices,spec,settings,columns)
    policy=next(p for p in registry(tab_settings) if p['id']=='regime_F0')
    models['tabular_control'],info=fit_tabular(data,symbol,cutoff,policy,groups,base,tab_settings)
    evidence={name:model.evidence for name,model in models.items() if name!='tabular_control'}
    evidence['tabular_control']=info
    return models,evidence


def predict_all(models,packs,data,indices,settings):
    probabilities={name:model.predict(packs,data,indices) for name,model in models.items() if name!='tabular_control'}
    tab=models['tabular_control']; p=tab.predict_proba(data.iloc[indices][tab.columns].to_numpy())[:,1]
    weight=settings['ensemble_weight']
    probabilities['S6_late_mean']=weight*probabilities['S2_direction']+(1-weight)*p
    for value in probabilities.values():
        if not np.isfinite(value).all() or ((value<0)|(value>1)).any(): raise ContractError('Invalid CNN probabilities')
    return probabilities,p


def select(packs,data,symbol,specs,settings,columns,groups,base,tab_settings,cutoff,out,key):
    past=prefix(data,symbol,cutoff)
    # TimeSeriesSplit gap and prefix() embargo describe the same one-session gap.
    folds=list(TimeSeriesSplit(n_splits=settings['inner_splits'],test_size=settings['inner_sessions'],gap=1).split(past))
    probabilities={name:[] for name in settings['candidate_ids']}; truths=[]; records=[]
    for number,(_,v) in enumerate(folds,1):
        query=past[v]; start=data.trade_date.iloc[query[0]]
        training=prefix(data,symbol,start)
        models,evidence=fit_all(packs,data,training,specs,settings,columns,groups,base,tab_settings,symbol,start)
        probs,_=predict_all(models,packs,data,query,settings)
        save(out/f'{key}_inner{number}_fits.json',evidence)
        truths.extend(data.target_up.iloc[query].to_numpy())
        for name,p in probs.items():
            probabilities[name].extend(p)
            for index,value in zip(query,p):
                records.append(dict(candidate=name,inner_fold=number,trade_date=str(data.trade_date.iloc[index].date()),
                    target_up=int(data.target_up.iloc[index]),probability_up=float(value)))
    choices=[]
    for name in settings['candidate_ids']:
        choice=choose_threshold(np.asarray(truths),np.asarray(probabilities[name]),settings['thresholds'],
            [len(v) for _,v in folds],0)
        choice['id']=name; choices.append(choice)
    chosen=max(choices,key=candidate_rank)
    result={'selected':chosen,'candidates':choices,'selection_max_date':str(data.trade_date.iloc[past[-1]].date())}
    save(out/f'{key}_selection.json',result)
    pd.DataFrame(records).to_csv(out/f'{key}_inner_predictions.csv',index=False)
    return result


def run(path):
    path=Path(path).resolve(); settings=yaml.safe_load(path.read_text())
    tab_path=path.parent/settings['base']; tab_settings=yaml.safe_load(tab_path.read_text())
    base_path=tab_path.parent/tab_settings['base']; contract,base,_=load_protocol(base_path)
    specs=candidates(settings)
    out=contract.root/settings['output_root']/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True,exist_ok=False)
    paths=[path,tab_path,base_path,Path(base['base_experiment_path']),Path(base['base_contract_path'])]
    hashes={}
    sources={Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m,'__file__',None)
             and str(Path(m.__file__).resolve()).startswith(str(contract.root/'src')) and str(m.__file__).endswith('.py')}
    sources.update(Path(__file__).parent.glob('*.py'))
    for p in sorted(sources):
        relative=p.relative_to(contract.root)
        dest=out/'source_snapshot'/relative; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(p.read_bytes())
        hashes[str(relative)]=sha256(p)
    registration=dict(approval=settings['approval'],settings=settings,candidates=specs,
        ensemble='S6=registered fixed-weight S2 + regime_F0, trained on past only',
        primary='inner-selected six-candidate system; no retrospective outer winner',
        source_sha256=hashes,config_sha256={str(p):sha256(p) for p in paths},
        runtime={p:version(p) for p in ['torch','numpy','pandas','scikit-learn','catboost']},python=platform.python_version(),
        registered_at_utc=datetime.now(timezone.utc).isoformat(),test_accessed=False,
        status='REPEATED_DEVELOPMENT_PROVISIONAL_NOT_INDEPENDENT_TEST')
    save(out/'registration.json',registration)
    source=contract.root/settings['source_run']; checks=json.loads((source/'checksums.json').read_text())
    for name in ['dataset.parquet','feature_groups.json','population_manifest.json']:
        if sha256(source/name)!=checks[name]: raise ContractError('V2 input cache changed')
    data=pd.read_parquet(source/'dataset.parquet')
    if data.trade_date.max()>=contract.date('protected_start'): raise ContractError('Protected rows')
    groups=json.loads((source/'feature_groups.json').read_text()); columns=groups['F1']+['scheduled_pm_minutes']
    data['scheduled_pm_minutes']=np.where(data.trade_date>=pd.Timestamp(tab_settings['schedule_change']),
        tab_settings['scheduled_minutes_after'],tab_settings['scheduled_minutes_before'])
    audit=json.loads((contract.root/'outputs/task2/afternoon/20261027T035403076161Z/audit.json').read_text())
    minute=contract.input_path('minute')
    if sha256(minute)!=audit['inputs']['minute']['sha256']: raise ContractError('M1 input changed')
    save(out/'input_hashes.json',{'cached_inputs':{n:checks[n] for n in ['dataset.parquet','feature_groups.json','population_manifest.json']},
        'minute_path':str(minute),'minute_sha256':sha256(minute)})
    packs=load_packs(data,contract,settings)
    save(out/'support_report.json',support_report(packs,settings))
    save(out/'population_manifest.json',json.loads((source/'population_manifest.json').read_text()))
    data.to_parquet(out/'dataset.parquet',index=False)
    for view,pack in packs.items():
        np.savez_compressed(out/f'{view}_signals.npz',values=pack['values'],mask=pack['mask'],source_dates=pack['source_dates'].to_numpy())
    predictions=[]; fixed=[]
    torch.set_num_threads(settings['training']['cpu_threads'])
    with threadpool_limits(limits=settings['training']['cpu_threads']):
        for symbol in contract.settings['symbols']:
            for fold,w in enumerate(base['evaluation']['outer_windows'],1):
                start,end=pd.Timestamp(w['start']),pd.Timestamp(w['end_exclusive'])
                print(f'OUTER {symbol} {fold}: inner selection first',flush=True)
                selection=select(packs,data,symbol,specs,settings,columns,groups,base,tab_settings,start,out,f'{symbol}_fold{fold}')
                indices=prefix(data,symbol,start)
                query=np.flatnonzero(data.symbol.eq(symbol)&(data.trade_date>=start)&(data.trade_date<end))
                models,evidence=fit_all(packs,data,indices,specs,settings,columns,groups,base,tab_settings,symbol,start)
                probs,tab=predict_all(models,packs,data,query,settings)
                save(out/f'{symbol}_fold{fold}_outer_fits.json',evidence)
                choices={c['id']:c for c in selection['candidates']}; chosen=selection['selected']
                for name,p in probs.items():
                    threshold=choices[name]['threshold']
                    for index,value in zip(query,p):
                        fixed.append(dict(symbol=symbol,fold=fold,candidate=name,trade_date=str(data.trade_date.iloc[index].date()),
                            target_up=int(data.target_up.iloc[index]),probability_up=float(value),threshold=threshold,predicted_up=int(value>=threshold)))
                p=probs[chosen['id']]
                for index,value,tp in zip(query,p,tab):
                    predictions.append(dict(symbol=symbol,fold=fold,trade_date=str(data.trade_date.iloc[index].date()),
                        target_up=int(data.target_up.iloc[index]),probability_up=float(value),threshold=chosen['threshold'],
                        predicted_up=int(value>=chosen['threshold']),selected=chosen['id'],tabular_probability=float(tp),tabular_prediction=int(tp>=.5)))
                score=score_predictions(data.target_up.iloc[query].to_numpy(),p,chosen['threshold'])
                print(f"RESULT {symbol} fold {fold} {chosen['id']} accuracy={score['accuracy']:.4f} gain={score['delta_accuracy']:+.4f}",flush=True)
                pd.DataFrame(predictions).to_csv(out/'development_predictions.csv',index=False)
                pd.DataFrame(fixed).to_csv(out/'fixed_candidate_predictions.csv',index=False)
            cutoff=data.trade_date.max()+pd.Timedelta(days=1)
            final=select(packs,data,symbol,specs,settings,columns,groups,base,tab_settings,cutoff,out,f'{symbol}_final')
            indices=prefix(data,symbol,cutoff)
            models,evidence=fit_all(packs,data,indices,specs,settings,columns,groups,base,tab_settings,symbol,cutoff)
            save(out/f'{symbol}_final_fits.json',evidence)
            joblib.dump(dict(symbol=symbol,models=models,selection=final,settings=settings,
                training_max_date=str(data.trade_date.max().date()),selection_max_date=final['selection_max_date'],
                status='PROVISIONAL_RESEARCH_ONLY',actual_auction_open_verified=False,live_ready=False,
                timezone=contract.settings['timezone'],prediction_deadline_exclusive=contract.settings['prediction_deadline_exclusive'],
                morning_end=contract.settings['morning_end'],minimum_morning_bars=contract.settings['minimum_morning_bars'],
                training_cutoff=str(cutoff.date()),config_sha256=sha256(path)),out/f'{symbol}_spectrogram_research.joblib')
    pred=pd.DataFrame(predictions); all_fixed=pd.DataFrame(fixed)
    summary={s:summarize(g,base) for s,g in pred.groupby('symbol')}
    fixed_summary={f'{s}_{c}':summarize(g,base) for (s,c),g in all_fixed.groupby(['symbol','candidate'])}
    for name,digest in hashes.items():
        if sha256(contract.root/name)!=digest: raise ContractError('Source changed during frozen run')
    for name,digest in registration['config_sha256'].items():
        if sha256(Path(name))!=digest: raise ContractError('Config changed during frozen run')
    save(out/'results.json',dict(summary=summary,fixed_candidate_diagnostics=fixed_summary,
        status=registration['status'],test_accessed=False,actual_open_verified=False,live_ready=False))
    save(out/'checksums.json',{str(p.relative_to(out)):sha256(p) for p in out.rglob('*') if p.is_file()})
    print(json.dumps({'output':str(out),'summary':summary},indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--config',required=True)
    run(parser.parse_args().config)
