"""Behavior checks at the separate experiment's public workflow boundary."""
import copy
import json

import numpy as np
import pandas as pd
import pytest
import torch

from cnn_arch.tests.test_workflow import bars
from spectral_v2_arch.config import default_config, smoke_config, validate_config
from spectral_v2_arch.data import prepare_data
from spectral_v2_arch.representations import transform
from spectral_v2_arch.comparison import run_experiment, select_representation
from spectral_v2_arch.models import make_model


def config():
    cfg = smoke_config(default_config())
    cfg['training']['device'] = 'cuda'
    cfg['bootstrap']['iterations'] = 20
    return cfg


@pytest.mark.parametrize('representation', ['complex_return', 'complex_price', 'signed_cwt'])
def test_transforms_retain_sign_and_have_verified_shapes(representation):
    cfg = default_config()['representation']
    returns = np.random.default_rng(42).normal(0, .005, 200)
    prices = np.r_[100., 100 * np.exp(returns.cumsum())]
    before = transform(prices, representation, cfg)
    after = transform(10000 / prices, representation, cfg)
    assert before.shape == (2, 16, 200) if representation == 'signed_cwt' else before.shape == (2, 17, 22)
    np.testing.assert_allclose(before, -after, atol=1e-7, rtol=1e-5)
    assert not np.allclose(before, after)


def test_wavelet_backend_agrees_and_constant_price_has_zero_map():
    cfg = default_config()['representation']
    prices = np.exp(np.linspace(0, .1, 201) + .01 * np.sin(np.arange(201)))
    fft = transform(prices, 'signed_cwt', cfg)
    direct = transform(prices, 'signed_cwt', {**cfg, 'cwt_method': 'conv'})
    np.testing.assert_allclose(fft, direct, atol=1e-7, rtol=1e-5)
    assert np.max(np.abs(transform(np.ones(201), 'signed_cwt', cfg))) == 0


def test_exact_original_rows_folds_and_stock_cutoff_isolation():
    cfg = default_config()
    original = bars()
    data = prepare_data(original, 'KBANK', cfg)
    assert set(data.membership.split) == {'train', 'valid'}
    assert len(data.membership.folds) == 8
    from cnn_arch.data import prepare_data as reference_data
    reference = reference_data(original, 'KBANK', cfg)
    pd.testing.assert_frame_equal(data.membership.identities, reference.identities)
    np.testing.assert_array_equal(data.membership.y, reference.y)
    for a,b in zip(data.membership.folds, reference.folds):
        np.testing.assert_array_equal(a.train, b.train)
        np.testing.assert_array_equal(a.valid, b.valid)
    changed = original.copy()
    mask = changed.symbol.ne('KBANK') | changed.timestamp.dt.strftime('%H:%M').eq('16:00')
    changed.loc[mask, ['open','high','low','close']] *= 1.02
    other = prepare_data(changed, 'KBANK', cfg, reference=data.membership.reference)
    for key in data.tensors:
        np.testing.assert_array_equal(data.tensors[key], other.tensors[key])
    date = data.membership.prediction_date.iloc[len(data.membership.y)//2]
    changed = original.copy()
    changed.loc[changed.trade_date.gt(date), ['open','high','low','close']] *= 1.03
    future = prepare_data(changed, 'KBANK', cfg, reference=data.membership.reference)
    row = len(data.membership.y)//2
    for key in data.tensors:
        np.testing.assert_array_equal(data.tensors[key][row], future.tensors[key][row])


@pytest.mark.parametrize('architecture', ['residual', 'inception', 'xception'])
@pytest.mark.parametrize('shape', [(2,17,22), (2,16,200)])
def test_all_architectures_handle_native_maps_and_backward(architecture, shape):
    model = make_model(architecture, shape[0], {'width':8,'dense':16,'dropout':.1}, 42)
    output = model(torch.randn(4,*shape))
    assert output.shape == (4,) and torch.isfinite(output).all()
    output.square().mean().backward()
    assert all(parameter.grad is not None for parameter in model.parameters())


def test_selection_ignores_outer_scores():
    candidates = [dict(representation=name, inner_balanced_accuracy=score,
                       metrics={'balanced_accuracy':outer})
                  for name,score,outer in [('complex_return',.51,.99),('complex_price',.56,.01),('signed_cwt',.54,1.)]]
    assert select_representation(candidates) == 'complex_price'
    candidates[0]['metrics']['balanced_accuracy'] = 0
    assert select_representation(candidates) == 'complex_price'


def test_public_smoke_runs_both_stages_and_restores_saved_models(tmp_path):
    cfg = config()
    cfg['outputs']['artifacts_dir'] = str(tmp_path/'artifacts')
    result = run_experiment(cfg,'KBANK',combined=bars(),output_dir=tmp_path/'reports')
    assert result['complete'] is False and result['observed_success'] is None
    assert result['test_scored'] is False
    assert len(result['representation_runs']) == 3
    assert len(result['architecture_runs']) == 2
    for candidate in result['representation_runs'] + result['architecture_runs']:
        assert candidate['complete'] is False
        fold = candidate['folds'][0]
        assert fold['study']['completed'] == 1
        assert fold['diagnostics']['predicted_up'] + fold['diagnostics']['predicted_not_up'] == len(fold['truth'])
        assert fold['runtime_seconds'] > 0 and fold['tensor_bytes'] > 0
        assert fold['inner']['normalizer_fit_end'] < fold['inner']['validation_prediction_start']
    from spectral_v2_arch.training import predict_bundle
    data = prepare_data(bars(),'KBANK',cfg)
    for candidate in result['representation_runs'] + result['architecture_runs']:
        fold = candidate['folds'][0]
        X = data.tensors[(fold['representation'],fold['study']['best_params']['lookback'])][data.membership.folds[0].valid]
        scores = predict_bundle(fold['bundle_path'],X)
        np.testing.assert_allclose(scores,fold['probability_up'],atol=1e-7)
    repeated = run_experiment(cfg,'KBANK',combined=bars(),output_dir=tmp_path/'reports')
    assert repeated['representation_runs'] == result['representation_runs']


def test_outer_truth_mutation_cannot_change_representation_selection_or_tuning():
    cfg = config()
    original = bars()
    data = prepare_data(original,'KBANK',cfg)
    index = data.membership.folds[0].valid[0]
    changed = original.copy()
    mask = changed.symbol.eq('KBANK') & changed.trade_date.eq(data.membership.outcome_date.iloc[index]) & changed.timestamp.dt.strftime('%H:%M').eq('16:00')
    changed.loc[mask,['open','high','low','close']] *= .5 if data.membership.y[index] else 1.5
    before = run_experiment(cfg,'KBANK',combined=original)
    after = run_experiment(cfg,'KBANK',combined=changed)
    assert before['representation_runs'][0]['folds'][0]['truth'][0] != after['representation_runs'][0]['folds'][0]['truth'][0]
    assert before['selection'] == after['selection']
    for a,b in zip(before['representation_runs']+before['architecture_runs'],after['representation_runs']+after['architecture_runs']):
        a,b=a['folds'][0],b['folds'][0]
        assert a['study']['best_params'] == b['study']['best_params']
        assert a['inner']['normalizer_hash'] == b['inner']['normalizer_hash']
        assert a['selected_epochs'] == b['selected_epochs']


def test_input_mutation_rejects_cached_results(tmp_path):
    cfg = config()
    cfg['outputs']['artifacts_dir'] = str(tmp_path/'artifacts')
    original = bars()
    run_experiment(cfg,'KBANK',combined=original,output_dir=tmp_path/'reports')
    changed = original.copy()
    changed.loc[changed.timestamp.dt.strftime('%H:%M').eq('15:30'),['open','high','low','close']] *= 1.01
    with pytest.raises(ValueError,match='stale'):
        run_experiment(cfg,'KBANK',combined=changed,output_dir=tmp_path/'reports')


def test_changed_bundle_rejects_cached_predictions(tmp_path):
    cfg = config()
    cfg['outputs']['artifacts_dir'] = str(tmp_path/'artifacts')
    result = run_experiment(cfg,'KBANK',combined=bars(),output_dir=tmp_path/'reports')
    path = result['representation_runs'][0]['folds'][0]['bundle_path']
    with open(path,'ab') as handle:
        handle.write(b'changed')
    with pytest.raises(ValueError,match='bundle checksum'):
        run_experiment(cfg,'KBANK',combined=bars(),output_dir=tmp_path/'reports')


def test_failed_trials_write_trace_and_failure(tmp_path,monkeypatch):
    from spectral_v2_arch import comparison
    def fail(*args,**kwargs):
        raise ValueError('injected failure')
    monkeypatch.setattr(comparison,'select_epochs',fail)
    with pytest.raises(ValueError,match='no completed trials'):
        run_experiment(config(),'KBANK',combined=bars(),output_dir=tmp_path)
    trace = json.loads((tmp_path/'KBANK_residual_complex_return_study1.json').read_text())
    assert trace['failed'] == 1
    failure = json.loads((tmp_path/'KBANK_failure.json').read_text())
    assert failure['complete'] is False and failure['observed_success'] is None


def test_protocol_and_wavelet_aliasing_changes_fail_clearly():
    cfg = default_config()
    cfg['evaluation']['threshold'] = .6
    with pytest.raises(ValueError,match='threshold'):
        validate_config(cfg)
    cfg = default_config()['representation']
    cfg['cwt_min_scale'] = 1
    with pytest.raises(ValueError,match='Nyquist|alias'):
        transform(np.linspace(100,101,201),'signed_cwt',cfg)


def test_report_prints_reference_uncertainty_and_confusion_counts(tmp_path):
    from spectral_v2_arch.reporting import comparison_report
    result = run_experiment(config(),'KBANK',combined=bars())
    result['baseline'] = copy.deepcopy(result['selected_residual'])
    result['baseline']['representation'] = 'return_power'
    other = copy.deepcopy(result)
    other['symbol'] = 'ADVANC'
    comparison_report([result,other],tmp_path/'report.md',{'pass':True,'stocks':{
        'KBANK':{'train_rows':10,'valid_rows':5},'ADVANC':{'train_rows':10,'valid_rows':5}}})
    body = (tmp_path/'report.md').read_text()
    assert 'reference (prior)' in body and 'return_power' in body
    assert 'Pooled 95% interval' in body and 'TN / FP / FN / TP' in body
    assert 'research success is not assessed' in body
    assert body.count('| Stock | Phase | Architecture |') == 2


def test_runtime_profile_projects_full_budget_from_smoke_settings():
    from spectral_v2_arch.benchmark import profile_runtime
    cfg = config()
    data = prepare_data(bars(),'KBANK',cfg)
    audit = {'stocks':{'KBANK':{'tensor_shapes':{f'{key[0]}_{key[1]}':list(value.shape) for key,value in data.tensors.items()},
                              'fold_counts':[[10,3]]}}}
    result = profile_runtime(cfg,audit)
    assert [row['assumed_epochs_for_trials_and_refits'] for row in result['scenarios']] == [7,40]
    assert result['full_campaign_new_trials'] == 4000
    assert result['scenarios'][1]['serial_training_hours'] > result['scenarios'][0]['serial_training_hours'] > 0


def test_explicit_gpu_request_fails_without_silent_cpu_fallback(monkeypatch):
    from spectral_v2_arch.runtime import resolve_device
    monkeypatch.setattr(torch.cuda,'is_available',lambda:False)
    cfg = config()
    cfg['training']['device'] = 'cuda'
    with pytest.raises(RuntimeError,match='CUDA requested'):
        resolve_device(cfg)
    cfg['training']['device'] = 'auto'
    assert resolve_device(cfg).type=='cpu'


@pytest.mark.skipif(not torch.cuda.is_available(),reason='CUDA environment required')
@pytest.mark.parametrize('architecture',['residual','inception','xception'])
def test_gpu_fitting_validation_refit_and_bundle_reproduction(architecture,tmp_path):
    from spectral_v2_arch.training import select_epochs,refit_predict,predict_bundle
    cfg = config()
    cfg['training']['device'] = 'cuda'
    cfg['training']['inference_batch_size'] = 7
    X = np.random.default_rng(42).normal(size=(24,2,16,200)).astype(np.float32)
    y = np.arange(24)%2
    weights = np.ones(16,dtype=np.float32)
    params = {'width':8,'dense':16,'dropout':.1,'lr':.001,'weight_decay':1e-5,'batch_size':8}
    epochs,score,_ = select_epochs(architecture,params,cfg,X[:16],y[:16],weights,X[16:],y[16:])
    assert np.isfinite(score)
    scores,bundle,_ = refit_predict(architecture,params,cfg,X[:16],y[:16],weights,X[16:],epochs)
    assert bundle['training_device']=='cuda'
    path = tmp_path/f'{architecture}.pt'
    torch.save(bundle,path)
    np.testing.assert_allclose(predict_bundle(str(path),X[16:]),scores.mean(axis=0),atol=1e-7,rtol=0)
    np.testing.assert_allclose(predict_bundle(str(path),X[16:],device='cpu'),scores.mean(axis=0),atol=1e-5,rtol=0)


def test_old_target_reference_and_bundle_are_rejected(tmp_path):
    from spectral_v2_arch.comparison import _baseline
    from spectral_v2_arch.training import predict_bundle
    cfg = config()
    cfg['baseline_dir'] = str(tmp_path)
    with pytest.raises(ValueError, match='target-matched residual baseline is missing'):
        _baseline('KBANK', cfg, None, {})
    (tmp_path / 'KBANK_residual.json').write_text(json.dumps({'target': 'same_session_close_gt_open'}))
    with pytest.raises(ValueError, match='baseline target differs'):
        _baseline('KBANK', cfg, None, {})
    path = tmp_path / 'old.pt'
    torch.save({'target': 'same_session_close_gt_open'}, path)
    with pytest.raises(ValueError, match='saved CNN target differs'):
        predict_bundle(str(path), np.zeros((1,2,17,22),dtype=np.float32))
