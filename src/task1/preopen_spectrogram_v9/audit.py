"""Independent leakage/fit/selection checks and deferred generalization reports."""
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
from ..preopen_spectrogram_v8.audit import verify_fit as parent_verify_fit
from ..preopen_spectrogram_v8.features import MinuteTransform
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .diagnostics import score, shuffled_labels
from .features import DualTransform
from .training import digest, fit_key, predict_members, predict_probability


def reference_rows(frame, config):
    from .experiment import ROOT
    path = ROOT/config['reference_run']; old = pd.read_csv(path/'predictions.csv', float_precision='round_trip')
    keys = ['symbol', 'fold', 'target_date', 'target']; rows, evidence = [], {}
    for workflow in ['daily_control', 'prior_m1']:
        a = frame.loc[frame.workflow.eq(workflow)]; b = old.loc[old.workflow.eq(workflow)]
        if not a[keys].sort_values(keys).reset_index(drop=True).equals(b[keys].sort_values(keys).reset_index(drop=True)):
            raise ValueError('V8 control cohort differs')
        pair = a.merge(b, on=keys, suffixes=('_new', '_old'), validate='one_to_one')
        maximum = float(abs(pair.probability_odd_new-pair.probability_odd_old).max())
        if maximum > 1e-15 or not np.array_equal(pair.probability_odd_new >= config['threshold'], pair.probability_odd_old >= config['threshold']):
            raise ValueError('V8 control probabilities/decisions do not reproduce')
        evidence[workflow] = {'rows': len(pair), 'max_absolute_difference': maximum, 'tolerance': 1e-15}
        rows.append(b.assign(workflow=f'v8_{workflow}'))
    return pd.concat(rows, ignore_index=True), {'predictions_sha256': sha256(path/'predictions.csv'), 'workflows': evidence}


def _gap(symbol, scope, fold, name, training_score, validation_score):
    return {'symbol': symbol, 'scope': scope, 'fold': fold, 'workflow': name,
        'train_accuracy': training_score['accuracy'], 'validation_accuracy': validation_score['accuracy'],
        'train_minus_validation_accuracy': training_score['accuracy']-validation_score['accuracy'],
        'train_unweighted_bce': training_score['unweighted_bce'], 'validation_unweighted_bce': validation_score['unweighted_bce'],
        'validation_balanced_accuracy': validation_score['balanced_accuracy']}


def finish(reports, packs, catalog, config, out, registry):
    from .experiment import candidates, source_hashes
    frame = pd.DataFrame([r for report in reports.values() for r in report['predictions']])
    selected = [p for symbol in config['symbols'] if not (p := selected_predictions(frame, symbol, reports[symbol]['outer_selections'])).empty]
    frame = pd.concat([frame, *selected], ignore_index=True)
    previous, evidence = reference_rows(frame, config); frame = pd.concat([frame, previous], ignore_index=True)
    summary = [{'symbol': s, 'workflow': w, **metrics(g.target, g.probability_odd, config['threshold'])}
        for (s, w), g in frame.groupby(['symbol', 'workflow'], sort=False)]
    gaps, symbols = [], {}
    for symbol, report in reports.items():
        subset = frame.loc[frame.symbol.eq(symbol)]; comparisons = {}
        for a, b in [(a, b) for a in ['late_mean', 'dual_image_fusion'] for b in ['daily_control', 'prior_m1', 'always_even']]+[('dual_image_fusion', 'late_mean')]:
            pair = subset.loc[subset.workflow.eq(a)].merge(subset.loc[subset.workflow.eq(b)],
                on=['symbol', 'fold', 'target_date', 'target'], suffixes=('_a', '_b'), validate='one_to_one').sort_values('target_date')
            comparisons[f'{a}_minus_{b}'] = paired_block_interval(pair.target, pair.probability_odd_a, pair.probability_odd_b, config)
        primary = next((r for r in summary if r['symbol'] == symbol and r['workflow'] == 'selected'), None)
        symbols[symbol] = {'primary_accuracy': primary['accuracy'] if primary else None,
            'qualified_outer_folds': sum(s['selected'] is not None for s in report['outer_selections']),
            'outer_selections': report['outer_selections'], 'final_candidate': report['final_candidate'],
            'final_inner_scores': report['final_inner_scores'], 'comparisons': comparisons,
            'qualification_status': 'FULL_COVERAGE_INNER_QUALIFIED' if primary else 'NO_FULL_COVERAGE_QUALIFIED_WORKFLOW'}
        for selection in report['outer_selections']:
            for name, fit in selection['workflows'].items():
                pred = subset.loc[subset.fold.eq(selection['fold']) & subset.workflow.eq(name)]
                gaps.append(_gap(symbol, 'outer_DEFERRED_UNTIL_ALL_FITTING_COMPLETE', selection['fold'], name,
                    fit['training_score'], score(pred.target, pred.probability_odd, config['threshold'])))
        for path in sorted(out.glob(f'{symbol}_*_search_inner*.json')):
            block = json.loads(path.read_text(encoding='utf-8'))
            for name, row in block.items():
                pred = row['predictions']
                gaps.append(_gap(symbol, path.stem, -1, name, row['fit']['training_score'],
                    score([r['target'] for r in pred], [r['probability_odd'] for r in pred], config['threshold'])))
    if source_hashes(config) != registry['source_hashes']:
        raise ValueError('Preregistered sources changed')
    frame.to_csv(out/'predictions.csv', index=False); pd.DataFrame(summary).to_csv(out/'summary.csv', index=False)
    pd.DataFrame(gaps).to_csv(out/'generalization_gaps.csv', index=False)
    joblib.dump({'models': {s: w['models'] for s, w in reports.items()}, 'config': config, 'catalog': catalog}, out/'research_models.joblib', compress=3)
    artifacts = [p for p in out.iterdir() if p.is_file() and p.name not in ['manifest.json', 'verification.json']]
    checkpoint(out/'manifest.json', {'release_id': config['release_id'], 'status': 'PROVISIONAL_IMAGE_FUSION_RESEARCH_NOT_LIVE',
        'config': config, 'source_hashes': registry['source_hashes'], 'environment': registry['environment'],
        'reference_evidence': registry['reference_evidence'], 'metrics': summary, 'symbols': symbols,
        'control_reproduction': evidence, 'artifact_sha256': {p.name: sha256(p) for p in sorted(artifacts)},
        'outer_scores_used_as_feedback': False, 'sealed_price_rows_loaded_or_scored': False, 'submission_selected': False,
        'limitations': ['Development was inspected in earlier research; this is not independent confirmation.',
            'Neither leakage checks nor shuffled-label controls prove absence of every possible leakage or memorization mechanism.',
            'Training accuracy is a resubstitution diagnostic, never the reported forecasting accuracy or selection criterion.',
            'Raw MT5 Asia/Bangkok timezone and prior EOD18:00 availability remain user-approved assumptions, not independent proof.',
            'No pre2021 prices, additional data, test access, threshold tuning, seed selection, learned fusion weights or architecture grid.',
            'Focal sigmoid scores are not assumed calibrated probabilities.',
            'No guarantee of reaching 60% or improving either symbol.']})


def _base_fit(fit):
    return {k: v for k, v in fit.items() if k not in ['warnings', 'valid_start', 'valid_end', 'training_score']}


def verify_fit(fit, pack, training, spec, config, fits):
    if fit['fit_key'] != fit_key(pack, training, spec, config):
        raise ValueError('Wrong training prefix, labels, symbol, config or seed dependency')
    if spec['id'] == 'late_mean':
        expected = [digest(_base_fit(fits[s['id']])) for s in spec['dependency_specs']]
        if (fit['dependency_diagnostics_sha256'] != expected or fit['weights'] != [.5, .5]
                or fit['additional_trainable_parameters'] != 0 or fit['no_meta_model_or_weight_search'] is not True
                or fit['training_rows'] != len(training) or fit['seeds'] != config['seeds']):
            raise ValueError('Fixed late fusion used different/future fitted dependencies')
    else:
        parent_verify_fit(fit, pack, training, spec, config)


def _check_prediction_rows(rows, pack, indices, threshold, expected_score=None):
    frame = pd.DataFrame(rows)
    if frame.target_date.tolist() != list(pack.target_dates[indices].strftime('%Y-%m-%d')) or not np.array_equal(frame.target, pack.y[indices]):
        raise ValueError('Prediction dates/labels changed')
    if frame.duplicated('target_date').any() or not frame.probability_odd.between(0, 1).all():
        raise ValueError('Invalid predictions')
    if expected_score is not None:
        check_metrics(expected_score, frame.target, frame.probability_odd, threshold)
        if not np.isclose(expected_score['unweighted_bce'], score(frame.target, frame.probability_odd, threshold)['unweighted_bce'], atol=1e-12, rtol=0):
            raise ValueError('Train/validation BCE changed')
    return frame


def verify(out, packs, config):
    from .experiment import candidates, reference_evidence, source_hashes
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((out/'registration.json').read_text(encoding='utf-8')); specs = candidates(config)
    if (registry['config'] != config or registry['candidates'] != specs or registry['source_hashes'] != source_hashes(config)
            or registry['source_hashes'] != manifest['source_hashes'] or reference_evidence(config) != registry['reference_evidence']):
        raise ValueError('Frozen sources/config/reference lineage changed')
    for name, expected_hash in manifest['artifact_sha256'].items():
        if sha256(out/name) != expected_hash:
            raise ValueError(f'Generated artifact changed: {name}')
    for item in config['minute_inputs']+[{'path': config['daily_path'], 'sha256': config['daily_sha256']}]:
        if sha256(item['path']) != item['sha256']:
            raise ValueError('Raw input changed')
    frame = pd.read_csv(out/'predictions.csv', float_precision='round_trip')
    summary = pd.read_csv(out/'summary.csv', float_precision='round_trip')
    bundle = joblib.load(out/'research_models.joblib')
    if bundle['config'] != config:
        raise ValueError('Bundle config changed')
    expected_rows = config['outer_splits']*config['outer_test_size']
    if (frame.duplicated(['symbol', 'workflow', 'target_date']).any() or not frame.probability_odd.between(0, 1).all()
            or len(frame) != expected_rows*len(manifest['metrics']) or len(summary) != len(manifest['metrics'])):
        raise ValueError('Incomplete/invalid outputs')
    counts = {'candidate_prefix_scores_checked': 0, 'inner_candidate_records_checked': 0, 'outer_candidate_records_checked': 0,
        'inner_trainable_fits_checked': 0, 'outer_trainable_fits_checked': 0, 'recorded_fit_warnings': 0}
    replays = []; negative_runs = 0; expected_gaps = []
    for symbol in config['symbols']:
        pack = packs['recent'][symbol]; outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        report = manifest['symbols'][symbol]; dates = list(pack.target_dates[np.concatenate([v for _, v in outer])].strftime('%Y-%m-%d'))
        expected_workflows = {s['id'] for s in specs} | {f'{s["id"]}_seed_{seed}' for s in specs for seed in config['seeds']}
        expected_workflows |= {'always_even', 'majority_train', 'previous_integer_parity', 'v8_daily_control', 'v8_prior_m1'}
        qualified = all(r['selected'] is not None for r in report['outer_selections'])
        if qualified:
            expected_workflows.add('selected')
        if set(frame.loc[frame.symbol.eq(symbol), 'workflow']) != expected_workflows:
            raise ValueError('Missing/unregistered workflow')
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            group = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            if group.target_date.tolist() != dates:
                raise ValueError('Scoring dropped or shifted an outer date')
            lookup = pd.Series(pack.y, index=pack.target_dates.strftime('%Y-%m-%d'))
            if not np.array_equal(group.target, lookup.loc[group.target_date]):
                raise ValueError('Official target changed')
            check_metrics(row, group.target, group.probability_odd, config['threshold'])
            check_metrics(summary.loc[summary.symbol.eq(symbol) & summary.workflow.eq(row['workflow'])].iloc[0], group.target, group.probability_odd, config['threshold'])
        for fold, training in enumerate([t for t, _ in outer]+[np.arange(len(pack))]):
            label = f'outer{fold}' if fold < len(outer) else 'final'
            search = json.loads((out/f'{symbol}_{label}_search.json').read_text(encoding='utf-8'))
            inner = list(chronological_splits(training, config, inner=True)); val = np.concatenate([v for _, v in inner])
            base = metrics(pack.y[val], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in inner]), config['threshold'])
            if search['baseline'] != base or search['training_end'] != str(pack.target_dates[training[-1]].date()) or len(search['scores']) != len(specs):
                raise ValueError('Inner baseline/prefix changed')
            for order, row in enumerate(search['scores']):
                spec = specs[order]
                if row['candidate'] != spec or row['order'] != order or len(row['fits']) != len(inner):
                    raise ValueError('Candidate/fit count changed')
                pred = _check_prediction_rows(row['inner_predictions'], pack, val, config['threshold'])
                check_metrics(row, pred.target, pred.probability_odd, config['threshold'])
                if row['eligibility'] != eligibility(row, base['accuracy'], config):
                    raise ValueError('Eligibility changed')
                for j, ((train, valid), fit) in enumerate(zip(inner, row['fits'], strict=True)):
                    block = json.loads((out/f'{symbol}_{label}_search_inner{j}.json').read_text(encoding='utf-8'))
                    fits = {k: v['fit'] for k, v in block.items()}
                    if fit != fits[spec['id']] or fit['valid_start'] != str(pack.target_dates[valid[0]].date()) or fit['valid_end'] != str(pack.target_dates[valid[-1]].date()):
                        raise ValueError('Inner checkpoint/chronology changed')
                    verify_fit(fit, pack, train, spec, config, fits)
                    _check_prediction_rows(block[spec['id']]['training_predictions'], pack, train, config['threshold'], fit['training_score'])
                    _check_prediction_rows(block[spec['id']]['predictions'], pack, valid, config['threshold'])
                    prediction = block[spec['id']]['predictions']
                    expected_gaps.append(_gap(symbol, f'{symbol}_{label}_search_inner{j}', -1, spec['id'], fit['training_score'],
                        score([p['target'] for p in prediction], [p['probability_odd'] for p in prediction], config['threshold'])))
                    counts['inner_candidate_records_checked'] += 1
                    counts['inner_trainable_fits_checked'] += int(spec['id'] != 'late_mean')
                    counts['recorded_fit_warnings'] += len(fit['warnings'])
                counts['candidate_prefix_scores_checked'] += 1
            chosen = report['outer_selections'][fold]['selected'] if fold < len(outer) else report['final_candidate']
            if choose(search['scores']) != chosen:
                raise ValueError('Model selection used different evidence')
        if (report['primary_accuracy'] is not None) != qualified:
            raise ValueError('Partial-coverage primary accuracy forbidden')
        if qualified:
            regenerated = selected_predictions(frame.loc[~frame.workflow.eq('selected')], symbol, report['outer_selections']).sort_values('target_date')
            saved = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('selected')].sort_values('target_date')
            if not np.allclose(saved.probability_odd, regenerated.probability_odd, atol=1e-15, rtol=0):
                raise ValueError('Selected predictions differ from inner choice')
        for selection, (train, valid) in zip(report['outer_selections'], outer, strict=True):
            done = json.loads((out/f'{symbol}_outer{selection["fold"]}_done.json').read_text(encoding='utf-8'))
            if (selection['training_end'] != str(pack.target_dates[train[-1]].date()) or selection['valid_start'] != str(pack.target_dates[valid[0]].date())
                    or selection['valid_end'] != str(pack.target_dates[valid[-1]].date()) or done['selection'] != selection):
                raise ValueError('Outer chronology changed')
            for spec in specs:
                fit = selection['workflows'][spec['id']]
                verify_fit(fit, pack, train, spec, config, selection['workflows'])
                _check_prediction_rows(done['training_predictions'][spec['id']], pack, train, config['threshold'], fit['training_score'])
                validation = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(selection['fold']) & frame.workflow.eq(spec['id'])]
                expected_gaps.append(_gap(symbol, 'outer_DEFERRED_UNTIL_ALL_FITTING_COMPLETE', selection['fold'], spec['id'], fit['training_score'],
                    score(validation.target, validation.probability_odd, config['threshold'])))
                counts['outer_candidate_records_checked'] += 1; counts['outer_trainable_fits_checked'] += int(spec['id'] != 'late_mean')
                counts['recorded_fit_warnings'] += len(fit['warnings'])
        for name in ['late_mean']:
            parts = [frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(w)].sort_values('target_date') for w in [name, 'daily_control', 'prior_m1']]
            if not np.allclose(parts[0].probability_odd, (parts[1].probability_odd.to_numpy()+parts[2].probability_odd.to_numpy())/2, atol=1e-15, rtol=0):
                raise ValueError('50/50 prediction formula changed')
        models = bundle['models'][symbol]; fits = {k: v.diagnostics for k, v in models.items()}
        for spec in specs:
            model = models[spec['id']]; verify_fit(model.diagnostics, pack, np.arange(len(pack)), spec, config, fits)
            tail = np.arange(len(pack)-3, len(pack)); no_labels = copy.copy(pack); no_labels.y = None
            if not np.array_equal(predict_members(model, pack, tail, config), predict_members(model, no_labels, tail, config)):
                raise ValueError('Inference depends on labels')
            if spec['id'] != 'late_mean':
                fresh = (InputTransform(spec, config) if spec['id'] == 'daily_control' else MinuteTransform(spec, config) if spec['id'] == 'prior_m1' else DualTransform(spec, config)).fit(pack, np.arange(len(pack)))
                a, b = fresh.transform(pack, tail), model.normalizer.transform(pack, tail)
                if spec['id'] == 'dual_image_fusion':
                    if not all(np.array_equal(x, y) for x, y in zip(a, b, strict=True)):
                        raise ValueError('Dual transform reconstruction changed')
                elif not np.array_equal(a, b):
                    raise ValueError('Transform reconstruction changed')
            replays.append(f'{symbol}/{spec["id"]}')
        negative = json.loads((out/f'{symbol}_negative_control.json').read_text(encoding='utf-8'))
        ntrain, nval = list(chronological_splits(outer[0][0], config, inner=True))[-1]
        if negative['normalizer_fit_dates'] != list(pack.target_dates[ntrain].strftime('%Y-%m-%d')) or negative['settings'] != config['negative_control']:
            raise ValueError('Negative-control training boundary changed')
        if len(negative['rows']) != len(config['negative_control']['permutation_seeds']):
            raise ValueError('Negative-control count changed')
        for row, seed in zip(negative['rows'], config['negative_control']['permutation_seeds'], strict=True):
            if row['permutation_seed'] != seed or not row['held_out_labels_unchanged'] or not row['class_counts_unchanged']:
                raise ValueError('Negative control changed held-out labels or class balance')
            if (row['shuffled_training_labels_sha256'] != digest(shuffled_labels(pack, ntrain, seed)[ntrain].tolist())
                    or row['held_out_labels_sha256'] != digest(pack.y[nval].tolist())):
                raise ValueError('Negative-control shuffled/held-out labels do not reconstruct')
            _check_prediction_rows(row['validation_predictions'], pack, nval, config['threshold'], row['validation_score']); negative_runs += 1
    gaps = pd.read_csv(out/'generalization_gaps.csv', float_precision='round_trip')
    keys = ['symbol', 'scope', 'fold', 'workflow']
    compared = pd.DataFrame(expected_gaps).merge(gaps, on=keys, suffixes=('_expected', '_saved'), validate='one_to_one')
    if len(compared) != len(gaps) or len(compared) != len(expected_gaps):
        raise ValueError('Missing train/validation generalization gap rows')
    for column in set(gaps.columns)-set(keys):
        if not np.allclose(compared[column+'_expected'], compared[column+'_saved'], atol=1e-12, rtol=0):
            raise ValueError('Generalization gap report changed')
    _, evidence = reference_rows(frame, config)
    before = manifest['control_reproduction']
    if evidence['predictions_sha256'] != before['predictions_sha256']:
        raise ValueError('Reference predictions changed')
    for name, row in evidence['workflows'].items():
        previous = before['workflows'][name]
        if row['rows'] != previous['rows'] or row['tolerance'] != previous['tolerance'] or max(row['max_absolute_difference'], previous['max_absolute_difference']) > row['tolerance']:
            raise ValueError('Control reproduction changed beyond original tolerance')
    result = {'status': 'PASS', **counts, 'metric_rows_recomputed': len(manifest['metrics']), 'prediction_rows_checked': len(frame),
        'final_model_records_checked': len(replays), 'final_transform_label_free_replays': replays,
        'negative_control_runs_checked': negative_runs, 'control_reproduction_after_csv': evidence,
        'train_validation_gap_rows_recomputed': len(gaps),
        'causal_features_and_train_only_normalization_verified_by_tests': True,
        'all_possible_leakage_or_memorization_ruled_out': False, 'sealed_scores_used': False,
        'timezone_status': config['timezone_status'], 'development_reused_not_independent': True}
    checkpoint(out/'verification.json', result)
    return result
