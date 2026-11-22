"""Independent fit/loss-count checks, deferred reporting and control reproduction."""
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
from ..preopen_spectrogram_v3.audit import check_fit, check_metrics
from ..preopen_spectrogram_v4.experiment import choose, eligibility, selected_predictions
from ..preopen_spectrogram_v4.features import InputTransform
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .losses import fit_class_weights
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
    control = frame.loc[frame.workflow.eq('bce_control')]
    if not old[keys].sort_values(keys).reset_index(drop=True).equals(control[keys].sort_values(keys).reset_index(drop=True)):
        raise ValueError('Old control cohort differs')
    pairs = control.merge(old, on=keys, suffixes=('_new', '_old'), validate='one_to_one')
    maximum = float(np.abs(pairs.probability_odd_new-pairs.probability_odd_old).max())
    if maximum > 1e-15:
        raise ValueError('BCE does not reproduce historical probabilities')
    old['workflow'] = 'v5_daily_bce'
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
        subset = frame.loc[frame.symbol.eq(symbol)]
        comparisons = {}
        for name in ['frequency_gate_bce', 'focal_g2', 'cb_focal_g2']:
            for reference in ['bce_control', 'majority_train']:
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
    checkpoint(out/'manifest.json', {'release_id': config['release_id'], 'status': 'EXPLORATORY_PAPER_ADAPTATIONS_NOT_LIVE',
               'config': config, 'source_hashes': registry['source_hashes'], 'environment': registry['environment'],
               'metrics': summary, 'symbols': symbols, 'control_reproduction': evidence,
               'bundle_sha256': sha256(out/'research_models.joblib'), 'minute_data_admitted': False,
               'sealed_price_rows_loaded_or_scored': False, 'outer_scores_used_as_feedback': False,
               'limitations': ['Repeated Development is not independent confirmation.',
                               'Papers do not establish predictability of integer-baht parity.',
                               'Frequency gates are an adaptation, not the published filter-bank reproduction.',
                               'Class imbalance here is mild; focal loss can emphasize noisy labels.',
                               'CB effective-count formula does not establish independent sample size of overlapping windows.',
                               'Focal sigmoid outputs are not calibrated probabilities by assumption.',
                               'Prior EOD18:00 availability remains assumed, not historical publication proof.',
                               'MT5 timezone decision remains unresolved; no MT5, futures or older Yahoo prices used.']})


def verify_fit(fit, pack, training, spec, config):
    check_fit(fit, pack, training, config)
    early, _ = early_stop_split(training, config)
    counts, weights = fit_class_weights(pack.y[training], spec)
    ec, ew = fit_class_weights(pack.y[early], spec)
    if (fit['class_counts'] != counts or fit['class_weights'] != weights
            or fit['early_class_counts'] != ec or fit['early_class_weights'] != ew
            or fit['early_stopping_metric'] != 'unweighted_binary_cross_entropy'):
        raise ValueError('Class weights used nontraining labels or stopping changed')
    gates = np.asarray(fit['frequency_gates_by_seed'])
    if spec['frequency_gate']:
        if gates.shape != (len(config['seeds']), 3) or not np.isfinite(gates).all() or (gates <= 0).any() or not np.allclose(gates.sum(1), 3, atol=1e-6, rtol=0):
            raise ValueError('Invalid learned frequency gates')
    elif gates.size:
        raise ValueError('Unexpected frequency gates')


def verify(out, packs, config):
    from .experiment import candidates, source_hashes
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((out/'registration.json').read_text(encoding='utf-8'))
    if (registry['config'] != config or registry['candidates'] != candidates(config)
            or registry['source_hashes'] != source_hashes(config) or registry['source_hashes'] != manifest['source_hashes']):
        raise ValueError('Registration changed')
    if sha256(config['daily_path']) != config['daily_sha256'] or sha256(out/'research_models.joblib') != manifest['bundle_sha256']:
        raise ValueError('Input/bundle changed')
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
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            group = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            lookup = pd.Series(pack.y, index=pack.target_dates.strftime('%Y-%m-%d'))
            if group.target_date.tolist() != dates or not np.array_equal(group.target.to_numpy(), lookup.loc[group.target_date].to_numpy()):
                raise ValueError('Evaluation dates/labels changed')
            check_metrics(row, group.target, group.probability_odd, config['threshold'])
            saved = summary.loc[summary.symbol.eq(symbol) & summary.workflow.eq(row['workflow'])].iloc[0]
            check_metrics(saved, group.target, group.probability_odd, config['threshold'])
            metric_checks += 1
        report = manifest['symbols'][symbol]
        for fold, training in enumerate([t for t, _ in outer]+[np.arange(len(pack))]):
            label = f'outer{fold}' if fold < len(outer) else 'final'
            search = json.loads((out/f'{symbol}_{label}_search.json').read_text(encoding='utf-8'))
            inner = list(chronological_splits(training, config, inner=True))
            valid = np.concatenate([v for _, v in inner])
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
                    if fit['valid_start'] != str(pack.target_dates[val[0]].date()) or not pack.target_dates[train[-1]] < pack.target_dates[val[0]]:
                        raise ValueError('Inner chronology differs')
                    warning_count += len(fit['warnings']); inner_fits += 1
                searches += 1
            chosen = choose(search['scores'])
            actual = report['outer_selections'][fold]['selected'] if fold < len(outer) else report['final_candidate']
            if chosen != actual:
                raise ValueError('Selection used different evidence')
        all_qualified = all(r['selected'] is not None for r in report['outer_selections'])
        selected = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('selected')]
        if (not selected.empty) != all_qualified or (report['primary_accuracy'] is not None) != all_qualified:
            raise ValueError('Partial-coverage primary score forbidden')
        for selection, (train, valid) in zip(report['outer_selections'], outer, strict=True):
            if not selection['training_end'] < selection['valid_start']:
                raise ValueError('Outer chronology differs')
            for spec in candidates(config):
                fit = selection['workflows'][spec['id']]
                verify_fit(fit, pack, train, spec, config)
                warning_count += len(fit['warnings']); outer_fits += 1
        for spec in candidates(config):
            model = bundle['models'][symbol][spec['id']]
            verify_fit(model.diagnostics, pack, np.arange(len(pack)), spec, config)
            warning_count += len(model.diagnostics['warnings'])
            fresh = InputTransform(spec, config).fit(pack, np.arange(len(pack)))
            tail = np.arange(len(pack)-3, len(pack))
            if not np.array_equal(fresh.transform(pack, tail), model.normalizer.transform(pack, tail)):
                raise ValueError('Transform reconstruction differs')
            no_labels = copy.copy(pack); no_labels.y = None
            if not np.array_equal(predict_probability(model, pack, tail, config), predict_probability(model, no_labels, tail, config)):
                raise ValueError('Inference depends on labels')
            replays.append(f'{symbol}/{spec["id"]}')
    result = {'status': 'PASS', 'metric_rows_recomputed': metric_checks, 'candidate_searches_checked': searches,
              'inner_fits_checked': inner_fits, 'outer_fits_checked': outer_fits, 'recorded_fit_warnings': warning_count,
              'class_weights_training_only': True, 'final_transform_label_free_replays': replays,
              'control_reproduction': manifest['control_reproduction'], 'partial_primary_accuracy_forbidden': True,
              'minute_data_admitted': False, 'sealed_scores_used': False}
    checkpoint(out/'verification.json', result)
    return result
