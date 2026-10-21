"""Two-stage nested comparison; outer outcomes never select inputs or settings."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import platform
import time

import numpy as np
import optuna
import torch

from cnn_arch.comparison import metrics, write_json, suggest_params, implementation_hash as baseline_implementation_hash
from cnn_arch.config import default_config as baseline_config
from cnn_arch.data import original_history, inner_partition, file_hash
from cnn_arch.reporting import rank_key
from cnn_arch.spectral import SpectralNormalizer
from cnn_arch.training import normalizer_hash
from v3_arch.config import config_hash
from v3_arch.evaluate import moving_block_bootstrap_interval
from next_day_arch.target import configured_target
from .config import validate_config, full_budget
from .data import prepare_data
from .training import select_epochs, refit_predict
from .representations import wavelet_metadata
from .runtime import runtime_info,resolve_device


def implementation_hash() -> str:
    digest = hashlib.sha256()
    root = Path(__file__).parent
    for path in sorted(root.glob('*.py')):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    digest.update(baseline_implementation_hash().encode())
    return digest.hexdigest()


def select_representation(candidates: list[dict]) -> str:
    """Only inner scores are eligible; stable order breaks ties."""
    if not candidates:
        raise ValueError('no representation candidates')
    return max(enumerate(candidates),key=lambda item:(item[1]['inner_balanced_accuracy'],-item[0]))[1]['representation']


def _baseline(symbol,cfg,membership,hashes):
    path = Path(cfg['baseline_dir'])/f'{symbol}_residual.json'
    if not path.is_file():
        raise ValueError('target-matched residual baseline is missing; run the corrected cnn_arch full campaign first')
    record = json.loads(path.read_text(encoding='utf-8'))
    if record.get('target') != configured_target(cfg):
        raise ValueError('residual baseline target differs; regenerate it for the requested target')
    provenance = record['provenance']
    if (record.get('complete') is not True or record.get('test_scored') is not False
        or provenance['input_hashes']!=hashes or provenance['identity_hash']!=membership.identity_hash
        or provenance['implementation_hash']!=baseline_implementation_hash()
        or provenance['config_hash']!=config_hash(baseline_config())):
        raise ValueError('original residual baseline provenance differs; do not silently reuse')
    if len(record['folds'])!=8:
        raise ValueError('reference baseline must have all eight folds')
    result = copy.deepcopy(record)
    result.update(representation='return_power',phase='reference')
    for fold,source in zip(membership.folds,result['folds']):
        dates = [str(value.date()) for value in membership.prediction_date.iloc[fold.valid]]
        if source['number']!=fold.fold or source['prediction_dates']!=dates or source['truth']!=membership.y[fold.valid].tolist():
            raise ValueError('baseline does not match exact original fold dates and truths')
        if source['study']['completed']!=50 or source['study']['failed'] or source['study']['pruned']:
            raise ValueError('baseline trial budget is incomplete')
        source['representation'] = 'return_power'
        source['inner_balanced_accuracy'] = source['study']['inner_balanced_accuracy']
    return result,file_hash(path)


def _fit_fold(data,fold,representation,architecture,cfg,directory):
    membership = data.membership
    train,valid = inner_partition(membership,fold.train,cfg)
    started = time.perf_counter()
    norms = {lookback:SpectralNormalizer(cfg['preprocessing']['std_floor']).fit(data.tensors[(representation,lookback)][train])
             for lookback in cfg['representation']['lookbacks']}
    inner_train = {key:norm.transform(data.tensors[(representation,key)][train]) for key,norm in norms.items()}
    inner_valid = {key:norm.transform(data.tensors[(representation,key)][valid]) for key,norm in norms.items()}
    weights = membership.weights(train,cfg['preprocessing']['sample_weight_lambda'])

    def objective(trial):
        parameters = suggest_params(trial,cfg)
        trial_started = time.perf_counter()
        epochs,score,completed = select_epochs(architecture,parameters,cfg,inner_train[parameters['lookback']],
            membership.y[train],weights,inner_valid[parameters['lookback']],membership.y[valid],trial)
        trial.set_user_attr('selected_epochs',epochs)
        trial.set_user_attr('epochs_completed',completed)
        trial.set_user_attr('seconds',time.perf_counter()-trial_started)
        return score

    study = optuna.create_study(direction='maximize',sampler=optuna.samplers.TPESampler(seed=cfg['seed']),
                                pruner=optuna.pruners.NopPruner())
    study.optimize(objective,n_trials=cfg['comparison']['n_trials'],catch=(ValueError,RuntimeError))
    traces = [{'number':trial.number,'state':trial.state.name,'value':trial.value,'params':trial.params,
               **trial.user_attrs} for trial in study.trials]
    trace = {'budget':cfg['comparison']['n_trials'],'completed':sum(t.state==optuna.trial.TrialState.COMPLETE for t in study.trials),
             'failed':sum(t.state==optuna.trial.TrialState.FAIL for t in study.trials),
             'pruned':sum(t.state==optuna.trial.TrialState.PRUNED for t in study.trials),'trials':traces}
    name = f'{membership.symbol}_{architecture}_{representation}'
    if directory:
        write_json(directory/f'{name}_study{fold.fold}.json',trace)
    if not trace['completed']:
        raise ValueError('study has no completed trials')
    parameters = study.best_params
    epochs = study.best_trial.user_attrs['selected_epochs']
    lookback = parameters['lookback']
    seed_scores,bundle,count = refit_predict(architecture,parameters,cfg,data.tensors[(representation,lookback)][fold.train],
        membership.y[fold.train],membership.weights(fold.train,cfg['preprocessing']['sample_weight_lambda']),
        data.tensors[(representation,lookback)][fold.valid],epochs)
    scores = seed_scores.mean(axis=0)
    bundle.update(target=configured_target(cfg),representation=representation,identity_hash=membership.identity_hash,
                  configuration=cfg,implementation_hash=implementation_hash())
    bundle_path = None
    if directory:
        artifact = Path(cfg['outputs']['artifacts_dir'])
        artifact.mkdir(parents=True,exist_ok=True)
        bundle_path = str(artifact/f'{name}_fold{fold.fold}.pt')
        torch.save(bundle,bundle_path)
    return {'number':fold.fold,'representation':representation,'study':{**trace,'best_params':parameters},
            'inner_balanced_accuracy':study.best_value,'selected_epochs':epochs,'model_parameters':count,
            'n_train':len(fold.train),'n_valid':len(fold.valid),
            'inner':{'n_train':len(train),'n_valid':len(valid),'purge_rows':1,
                     'normalizer_fit_end':str(membership.prediction_date.iloc[train[-1]].date()),
                     'validation_prediction_start':str(membership.prediction_date.iloc[valid[0]].date()),
                     'normalizer_hash':normalizer_hash(norms[lookback])},
            'prediction_dates':[str(value.date()) for value in membership.prediction_date.iloc[fold.valid]],
            'outcome_dates':[str(value.date()) for value in membership.outcome_date.iloc[fold.valid]],
            'truth':membership.y[fold.valid].tolist(),'probability_up':scores.tolist(),
            'metrics':metrics(membership.y[fold.valid],scores),
            'seed_metrics':{str(seed):metrics(membership.y[fold.valid],values) for seed,values in zip(cfg['ensemble']['seeds'],seed_scores)},
            'diagnostics':{'predicted_up':int((scores>=.5).sum()),'predicted_not_up':int((scores<.5).sum()),
                           'single_class_predictions':bool((scores>=.5).all() or (scores<.5).all()),
                           'score_min':float(scores.min()),'score_max':float(scores.max()),'score_mean':float(scores.mean())},
            'tensor_shape':list(data.tensors[(representation,lookback)].shape[1:]),
            'tensor_bytes':int(data.tensors[(representation,lookback)].nbytes),
            'runtime_seconds':time.perf_counter()-started,'refit_seconds':bundle['refit_seconds'],
            'bundle_path':bundle_path,'bundle_sha256':file_hash(bundle_path) if bundle_path else None}


def _aggregate(symbol,architecture,representation,folds,cfg,complete):
    scores = np.array([fold['metrics']['balanced_accuracy'] for fold in folds])
    truth = np.concatenate([fold['truth'] for fold in folds])
    predictions = np.concatenate([fold['probability_up'] for fold in folds])
    auc = [fold['metrics']['roc_auc'] for fold in folds if fold['metrics']['roc_auc'] is not None]
    settings = cfg['bootstrap']
    interval = (moving_block_bootstrap_interval(truth,(predictions>=.5).astype(int),
        block_length=min(settings['block_length'],len(truth)),iterations=settings['iterations'],seed=cfg['seed'],
        confidence_level=settings['confidence_level']) if len(np.unique(truth))==2 else None)
    return {'symbol':symbol,'architecture':architecture,'representation':representation,'folds':folds,
            'complete':complete,'observed_success':bool(scores.mean()>.5) if complete else None,
            'mean_balanced_accuracy':float(scores.mean()),'worst_balanced_accuracy':float(scores.min()),
            'std_balanced_accuracy':float(scores.std()),'mean_roc_auc':float(np.mean(auc)) if auc else None,
            'pooled_metrics':metrics(truth,predictions),'pooled_balanced_accuracy_interval':interval,
            'interval_scope':'pooled chronological outer predictions, not mean fold BA',
            'test_scored':False,'eligible_for_live_orders':False}


def run_experiment(cfg: dict,symbol: str,*,combined=None,output_dir=None,audit_receipt=None) -> dict:
    """Run both stages; supplied fixture data and smoke budgets remain partial."""
    validate_config(cfg)
    resolve_device(cfg)
    torch.set_num_threads(cfg['training']['torch_threads'])
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    original_inputs = combined is None
    hashes = {}
    if original_inputs:
        combined,hashes = original_history(cfg)
    prepared = time.perf_counter()
    data = prepare_data(combined,symbol,cfg)
    preparation_seconds = time.perf_counter()-prepared
    membership = data.membership
    baseline,baseline_hash = (None,None)
    if original_inputs:
        baseline,baseline_hash = _baseline(symbol,cfg,membership,hashes)
    digest = hashlib.sha256(membership.y.tobytes()+membership.returns.to_numpy(dtype=np.float64).tobytes())
    for key,value in sorted(data.tensors.items()):
        digest.update(str(key).encode())
        digest.update(value.tobytes())
    provenance = {'target':configured_target(cfg),'input_hashes':hashes,'identity_hash':membership.identity_hash,'content_hash':digest.hexdigest(),
                  'config_hash':config_hash(cfg),'implementation_hash':implementation_hash(),'baseline_hash':baseline_hash,
                  'reference_config_hash':file_hash(cfg['reference_config_path']),
                  'runtime':{'python':platform.python_version(),'numpy':np.__version__,**runtime_info(cfg)},
                  'configuration':cfg,'original_inputs':original_inputs,'wavelet':wavelet_metadata(cfg['representation'])}
    run_key = hashlib.sha256(json.dumps(provenance,sort_keys=True).encode()).hexdigest()
    directory = Path(output_dir) if output_dir else None
    if directory:
        directory.mkdir(parents=True,exist_ok=True)
    folds = membership.folds[:cfg['comparison']['fold_limit']]
    results = {name:[] for name in cfg['representation']['candidates']}
    architecture_results = {name:[] for name in cfg['comparison']['architectures']}
    selections,selected_residual = [],[]

    def fitted(fold,name,architecture):
        path = directory/f'{symbol}_{architecture}_{name}_fold{fold.fold}.json' if directory else None
        if path and path.exists():
            cached = json.loads(path.read_text())
            if cached.get('run_key')!=run_key:
                raise ValueError('stale checkpoint; use a fresh report directory')
            if not Path(cached['fold']['bundle_path']).is_file():
                raise ValueError('cached model bundle is missing')
            if file_hash(cached['fold']['bundle_path'])!=cached['fold'].get('bundle_sha256'):
                raise ValueError('stale model bundle checksum; cached predictions cannot be reused')
            return cached['fold']
        print(f'{symbol} {architecture} {name} fold {fold.fold}: {cfg["comparison"]["n_trials"]} trials',flush=True)
        value = _fit_fold(data,fold,name,architecture,cfg,directory)
        if path:
            write_json(path,{'run_key':run_key,'fold':value})
        return value

    try:
        for fold in folds:
            candidates = []
            if baseline:
                candidates.append(baseline['folds'][fold.fold-1])
            for name in results:
                value = fitted(fold,name,'residual')
                results[name].append(value)
                candidates.append(value)
            chosen = select_representation(candidates)
            selections.append({'fold':fold.fold,'representation':chosen,'selection_scope':'inner validation only',
                'inner_scores':{row['representation']:row['inner_balanced_accuracy'] for row in candidates}})
            selected_residual.append(next(row for row in candidates if row['representation']==chosen))
            for architecture in architecture_results:
                architecture_results[architecture].append(fitted(fold,chosen,architecture))
    except Exception as error:
        if directory:
            write_json(directory/f'{symbol}_failure.json',{'error':str(error),'run_key':run_key,
                'complete':False,'observed_success':None})
        raise
    audit_matches = (audit_receipt is not None and audit_receipt.get('pass') is True
        and audit_receipt.get('input_hashes')==hashes and audit_receipt.get('config_hash')==config_hash(cfg)
        and audit_receipt.get('implementation_hash')==implementation_hash()
        and audit_receipt.get('stocks',{}).get(symbol,{}).get('identity_hash')==membership.identity_hash)
    all_new = [row for values in [*results.values(),*architecture_results.values()] for row in values]
    complete = (original_inputs and audit_matches and baseline is not None and full_budget(cfg) and len(folds)==8
                and all(row['study']['completed']==50 and row['study']['failed']==0 and row['study']['pruned']==0 for row in all_new))
    representation_runs = [_aggregate(symbol,'residual',name,values,cfg,complete) for name,values in results.items()]
    architecture_runs = [_aggregate(symbol,name,'inner_selected',values,cfg,complete) for name,values in architecture_results.items()]
    residual_run = _aggregate(symbol,'residual','inner_selected',selected_residual,cfg,complete)
    winner = max([residual_run,*architecture_runs],key=rank_key)
    if original_inputs and original_history(cfg)[1]!=hashes:
        raise ValueError('original dataset hashes changed')
    result = {'symbol':symbol,'target':configured_target(cfg),'complete':bool(complete),'observed_success':winner['observed_success'],
              'selected_architecture':winner['architecture'],'test_scored':False,'threshold':.5,
              'selection':selections,'representation_runs':representation_runs,'architecture_runs':architecture_runs,
              'selected_residual':residual_run,'baseline':baseline,'provenance':{**provenance,'run_key':run_key,'audit_matches':audit_matches},
              'preparation_seconds':preparation_seconds}
    if directory:
        write_json(directory/f'{symbol}_comparison.json',result)
    return result
