"""Deferred full-cohort metrics and independently recomputed selection/fit gates."""
from __future__ import annotations

import copy
import json

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.model import early_stop_split
from ..preopen_spectrogram_v2.experiment import checkpoint
from ..preopen_spectrogram_v3.audit import check_metrics
from ..preopen_spectrogram_v4.experiment import choose, eligibility, selected_predictions
from ..preopen_spectrogram_v4.features import InputTransform
from ..preopen_spectrogram_v7.audit import verify_fit as parent_verify_fit
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .features import MinuteTransform
from .training import predict_probability


def reference_rows(frame, config):
    from .experiment import ROOT
    path = ROOT/config['reference_run']
    old_config = json.loads((path/'registration.json').read_text(encoding='utf-8'))['config']
    for key in ['target_definition', 'deadline_exclusive', 'sealed_start']:
        if old_config[key] != config[key]:
            raise ValueError('Old control contract differs')
    old = pd.read_csv(path/'predictions.csv')
    old = old.loc[old.workflow.eq(config['reference_workflow'])].copy()
    keys = ['symbol', 'fold', 'target_date', 'target']
    control = frame.loc[frame.workflow.eq('daily_control')]
    if not old[keys].sort_values(keys).reset_index(drop=True).equals(control[keys].sort_values(keys).reset_index(drop=True)):
        raise ValueError('Old control cohort differs')
    pairs = control.merge(old, on=keys, suffixes=('_new', '_old'), validate='one_to_one')
    maximum = float(abs(pairs.probability_odd_new-pairs.probability_odd_old).max())
    if maximum > 1e-15:
        raise ValueError('Daily CB-Focal control does not reproduce V7 probabilities')
    old['workflow'] = 'v7_cb_focal_reference'
    return old, {'rows': len(pairs), 'max_absolute_difference': maximum, 'tolerance': 1e-15,
                 'predictions_sha256': sha256(path/'predictions.csv')}


def finish(reports, packs, catalog, config, out, registry):
    from .experiment import source_hashes
    frame = pd.DataFrame([r for report in reports.values() for r in report['predictions']])
    selected = [part for symbol in config['symbols']
                if not (part := selected_predictions(frame, symbol, reports[symbol]['outer_selections'])).empty]
    frame = pd.concat([frame, *selected], ignore_index=True)
    old, evidence = reference_rows(frame, config)
    frame = pd.concat([frame, old], ignore_index=True)
    summary = [{'symbol': s, 'workflow': w, **metrics(g.target, g.probability_odd, config['threshold'])}
               for (s, w), g in frame.groupby(['symbol', 'workflow'], sort=False)]
    expected = config['outer_splits']*config['outer_test_size']
    symbols = {}
    for symbol, report in reports.items():
        primary = next((r for r in summary if r['symbol'] == symbol and r['workflow'] == 'selected'), None)
        subset = frame.loc[frame.symbol.eq(symbol)]; comparisons = {}
        for name, reference in [(a, b) for a in ['prior_m1', 'prior_m1_m5'] for b in ['daily_control', 'majority_train', 'always_even']]+[('prior_m1_m5', 'prior_m1')]:
            pairs = subset.loc[subset.workflow.eq(name)].merge(subset.loc[subset.workflow.eq(reference)],
                on=['symbol', 'fold', 'target_date', 'target'], suffixes=('_a', '_b'), validate='one_to_one').sort_values('target_date')
            if len(pairs) != expected:
                raise ValueError('Incomplete comparison')
            comparisons[f'{name}_minus_{reference}'] = paired_block_interval(pairs.target, pairs.probability_odd_a, pairs.probability_odd_b, config)
        symbols[symbol] = {'primary_accuracy': primary['accuracy'] if primary else None,
                           'qualified_outer_folds': sum(r['selected'] is not None for r in report['outer_selections']),
                           'outer_selections': report['outer_selections'], 'final_candidate': report['final_candidate'],
                           'final_inner_scores': report['final_inner_scores'], 'comparisons': comparisons,
                           'qualification_status': 'FULL_COVERAGE_INNER_QUALIFIED' if primary else 'NO_FULL_COVERAGE_QUALIFIED_WORKFLOW'}
    if registry['source_hashes'] != source_hashes(config):
        raise RuntimeError('Registered source changed')
    frame.to_csv(out/'predictions.csv', index=False)
    pd.DataFrame(summary).to_csv(out/'summary.csv', index=False)
    joblib.dump({'models': {s: r['models'] for s, r in reports.items()}, 'config': config, 'catalog': catalog}, out/'research_models.joblib', compress=3)
    checkpoint(out/'manifest.json', {'release_id': config['release_id'], 'status': 'PROVISIONAL_PRIOR_SESSION_IMAGES_NOT_LIVE',
               'config': config, 'source_hashes': registry['source_hashes'], 'environment': registry['environment'],
               'metrics': summary, 'symbols': symbols, 'control_reproduction': evidence,
               'bundle_sha256': sha256(out/'research_models.joblib'), 'minute_data_admitted': True,
               'timezone_status': config['timezone_status'], 'sealed_price_rows_loaded_or_scored': False,
               'outer_scores_used_as_feedback': False, 'submission_selected': False,
               'limitations': ['Repeated Development is not independent confirmation; no automatic promotion.',
                   'Raw MT5 server timezone and exchange-session classification are not independently verified.',
                   'User approved assuming Asia/Bangkok for provisional research only.',
                   'Prior EOD 18:00 availability is assumed, not historical publication proof.',
                   'M5 is derived from M1, not additional independent training days.',
                   'Sparse M5 support is conservatively masked; no-trade versus missing feed is unresolved.',
                   'No valid-window days remain in every score and use the learned network intercept.',
                   'Daily and intraday inputs have different channel counts/parameter counts; not a capacity-matched causal attribution.',
                   'Only recent 2021+ data admitted; older cross-source price conflicts unresolved.',
                   'Focal sigmoid outputs are not calibrated probabilities by assumption.',
                   'CSV/Parquet value equivalence not audited; only the four Parquet sources are used.',
                   'Neither cited research nor this experiment guarantees integer-baht parity is predictable.']})


def verify_fit(fit, pack, training, spec, config):
    parent_verify_fit(fit, pack, training, spec, config)
    if spec['id'] != 'daily_control':
        early, _ = early_stop_split(training, config)
        for key, indices in [('normalizer', training), ('early_normalizer', early)]:
            if (fit[f'{key}_fit_dates'] != list(pack.target_dates[indices].strftime('%Y-%m-%d'))
                    or fit[f'{key}_source_dates'] != list(pack.minute_source_dates[indices].strftime('%Y-%m-%d'))):
                raise ValueError('Normalizer learned from nontraining sessions')


def verify(out, packs, config):
    from .experiment import candidates, source_hashes
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((out/'registration.json').read_text(encoding='utf-8'))
    if (registry['config'] != config or registry['candidates'] != candidates(config)
            or registry['source_hashes'] != source_hashes(config) or registry['source_hashes'] != manifest['source_hashes']):
        raise ValueError('Registration changed')
    for item in config['minute_inputs']+[{'path': config['daily_path'], 'sha256': config['daily_sha256']}]:
        if sha256(item['path']) != item['sha256']:
            raise ValueError('Input changed')
    if sha256(out/'research_models.joblib') != manifest['bundle_sha256']:
        raise ValueError('Bundle changed')
    bundle = joblib.load(out/'research_models.joblib')
    if bundle['config'] != config:
        raise ValueError('Bundle config differs')
    frame, summary = pd.read_csv(out/'predictions.csv'), pd.read_csv(out/'summary.csv')
    expected = config['outer_splits']*config['outer_test_size']
    if (frame.duplicated(['symbol', 'workflow', 'target_date']).any() or not frame.probability_odd.between(0, 1).all()
            or len(frame) != expected*len(manifest['metrics']) or len(summary) != len(manifest['metrics'])):
        raise ValueError('Invalid/incomplete outputs')
    metric_checks, searches, inner_fits, outer_fits, warning_count, replays = 0, 0, 0, 0, 0, []
    for symbol in config['symbols']:
        pack = packs['recent'][symbol]
        outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        dates = list(pack.target_dates[np.concatenate([v for _, v in outer])].strftime('%Y-%m-%d'))
        report = manifest['symbols'][symbol]
        expected_workflows = {s['id'] for s in candidates(config)} | {f'{s["id"]}_seed_{seed}' for s in candidates(config) for seed in config['seeds']}
        expected_workflows |= {'majority_train', 'previous_integer_parity', 'always_even', 'v7_cb_focal_reference'}
        if all(r['selected'] is not None for r in report['outer_selections']):
            expected_workflows |= {'selected'}
        if set(frame.loc[frame.symbol.eq(symbol), 'workflow']) != expected_workflows:
            raise ValueError('Missing or unregistered workflow')
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            group = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            lookup = pd.Series(pack.y, index=pack.target_dates.strftime('%Y-%m-%d'))
            if group.target_date.tolist() != dates or not np.array_equal(group.target.to_numpy(), lookup.loc[group.target_date].to_numpy()):
                raise ValueError('Evaluation dates/labels changed')
            check_metrics(row, group.target, group.probability_odd, config['threshold'])
            saved = summary.loc[summary.symbol.eq(symbol) & summary.workflow.eq(row['workflow'])].iloc[0]
            check_metrics(saved, group.target, group.probability_odd, config['threshold']); metric_checks += 1
        for fold, training in enumerate([t for t, _ in outer]+[np.arange(len(pack))]):
            label = f'outer{fold}' if fold < len(outer) else 'final'
            search = json.loads((out/f'{symbol}_{label}_search.json').read_text(encoding='utf-8'))
            inner = list(chronological_splits(training, config, inner=True)); valid = np.concatenate([v for _, v in inner])
            base = metrics(pack.y[valid], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in inner]), config['threshold'])
            if base != search['baseline'] or len(search['scores']) != len(candidates(config)):
                raise ValueError('Inner baseline/count changed')
            for order, row in enumerate(search['scores']):
                spec = candidates(config)[order]
                if row['candidate'] != spec or row['order'] != order or len(row['fits']) != len(inner):
                    raise ValueError('Candidate changed')
                pred = pd.DataFrame(row['inner_predictions'])
                if pred.target_date.tolist() != list(pack.target_dates[valid].strftime('%Y-%m-%d')) or not np.array_equal(pred.target, pack.y[valid]):
                    raise ValueError('Inner cohort changed')
                check_metrics(row, pred.target, pred.probability_odd, config['threshold'])
                if row['eligibility'] != eligibility(row, base['accuracy'], config):
                    raise ValueError('Eligibility changed')
                for fit, (train, val) in zip(row['fits'], inner, strict=True):
                    verify_fit(fit, pack, train, spec, config)
                    if fit['valid_start'] != str(pack.target_dates[val[0]].date()) or fit['valid_end'] != str(pack.target_dates[val[-1]].date()):
                        raise ValueError('Inner chronology differs')
                    warning_count += len(fit['warnings']); inner_fits += 1
                searches += 1
            actual = report['outer_selections'][fold]['selected'] if fold < len(outer) else report['final_candidate']
            if choose(search['scores']) != actual:
                raise ValueError('Selection used different evidence')
        all_qualified = all(r['selected'] is not None for r in report['outer_selections'])
        selected = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('selected')]
        if (not selected.empty) != all_qualified or (report['primary_accuracy'] is not None) != all_qualified:
            raise ValueError('Partial-coverage primary score forbidden')
        if all_qualified:
            regenerated = selected_predictions(frame.loc[~frame.workflow.str.startswith('selected')], symbol, report['outer_selections'])
            keys = ['symbol', 'workflow', 'target_date']
            actual = frame.loc[frame.symbol.eq(symbol) & frame.workflow.str.startswith('selected')]
            pairs = regenerated.merge(actual, on=keys, suffixes=('_expected', '_actual'), validate='one_to_one')
            if len(pairs) != len(actual) or not np.allclose(pairs.probability_odd_expected, pairs.probability_odd_actual, atol=1e-15, rtol=0):
                raise ValueError('Selected workflow differs from inner choices')
        for selection, (train, valid) in zip(report['outer_selections'], outer, strict=True):
            if (selection['training_end'] != str(pack.target_dates[train[-1]].date())
                    or selection['valid_start'] != str(pack.target_dates[valid[0]].date())
                    or selection['valid_end'] != str(pack.target_dates[valid[-1]].date())):
                raise ValueError('Outer chronology differs')
            for spec in candidates(config):
                fit = selection['workflows'][spec['id']]; verify_fit(fit, pack, train, spec, config)
                warning_count += len(fit['warnings']); outer_fits += 1
        for spec in candidates(config):
            model = bundle['models'][symbol][spec['id']]
            verify_fit(model.diagnostics, pack, np.arange(len(pack)), spec, config)
            warning_count += len(model.diagnostics['warnings'])
            fresh = (InputTransform(spec, config) if spec['id'] == 'daily_control' else MinuteTransform(spec, config)).fit(pack, np.arange(len(pack)))
            tail = np.arange(len(pack)-3, len(pack))
            if not np.array_equal(fresh.transform(pack, tail), model.normalizer.transform(pack, tail)):
                raise ValueError('Transform reconstruction differs')
            no_labels = copy.copy(pack); no_labels.y = None
            if not np.array_equal(predict_probability(model, pack, tail, config), predict_probability(model, no_labels, tail, config)):
                raise ValueError('Inference depends on labels')
            replays.append(f'{symbol}/{spec["id"]}')
    _, evidence = reference_rows(frame, config)
    if evidence != manifest['control_reproduction']:
        raise ValueError('Control evidence changed')
    result = {'status': 'PASS', 'metric_rows_recomputed': metric_checks, 'candidate_searches_checked': searches,
              'inner_fits_checked': inner_fits, 'outer_fits_checked': outer_fits, 'recorded_fit_warnings': warning_count,
              'class_weights_training_only': True, 'final_transform_label_free_replays': replays,
              'control_reproduction': evidence, 'partial_primary_accuracy_forbidden': True,
              'minute_data_admitted': True, 'timezone_status': config['timezone_status'], 'sealed_scores_used': False}
    checkpoint(out/'verification.json', result)
    return result
