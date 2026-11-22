"""Deferred all-date reporting; reconstruct chronology, preprocessing and selection."""
from __future__ import annotations

import copy
import json

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram_v2.experiment import checkpoint
from ..preopen_spectrogram_v3.audit import check_metrics
from ..preopen_spectrogram_v4.experiment import choose, eligibility, selected_predictions
from ..preopen_spectrogram_v8.audit import verify_fit as parent_verify_fit
from ..preopen_spectrogram_v8.model import network_for
from ..preopen_spectrogram_v9.audit import _check_prediction_rows, _gap
from ..preopen_spectrogram_v9.diagnostics import shuffled_labels
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .data_audit import audit_inputs
from .features import MinuteTransform
from .training import digest, fit_key, predict_members, score


def reference_rows(frame, config):
    from .experiment import ROOT
    path = ROOT/config['reference_run']; old = pd.read_csv(path/'predictions.csv', float_precision='round_trip')
    keys = ['symbol', 'fold', 'target_date', 'target']
    a, b = frame.loc[frame.workflow.eq('prior_m1')], old.loc[old.workflow.eq('prior_m1')]
    if not a[keys].sort_values(keys).reset_index(drop=True).equals(b[keys].sort_values(keys).reset_index(drop=True)):
        raise ValueError('V8 control cohort differs')
    pair = a.merge(b, on=keys, suffixes=('_new', '_old'), validate='one_to_one')
    maximum = float(abs(pair.probability_odd_new-pair.probability_odd_old).max())
    if maximum > 1e-15 or not np.array_equal(pair.probability_odd_new >= config['threshold'], pair.probability_odd_old >= config['threshold']):
        raise ValueError('M1 control probabilities/decisions do not reproduce V8')
    return b.assign(workflow='v8_prior_m1'), {'predictions_sha256': sha256(path/'predictions.csv'),
        'rows': len(pair), 'max_absolute_difference': maximum, 'tolerance': 1e-15}


def verify_fit(fit, pack, training, spec, config):
    parent_verify_fit(fit, pack, training, spec, config)
    channels = len(spec['columns'])*(1 if spec.get('spectral_components') == 'power_only' else 3)
    scale = spec['minute_scales'][0]; shape = [channels+1, scale['n_fft']//2+1, (scale['slots']-scale['n_fft'])//scale['hop']+1]
    if (fit['fit_key'] != fit_key(pack, training, spec, config) or fit['input_columns'] != spec['columns']
            or fit['retained_channels'] != spec['columns'] or fit['early_retained_channels'] != spec['columns']
            or fit['image_channels'] != channels or fit['input_shape'] != shape
            or fit['parameters_per_network'] != sum(p.numel() for p in network_for(spec, channels+1).parameters())):
        raise ValueError('Fit prefix, retained signals, components, image shape or parameter count changed')


def finish(reports, packs, catalog, config, out, registry):
    from .experiment import source_hashes
    frame = pd.DataFrame([r for report in reports.values() for r in report['predictions']])
    selected = [p for symbol in config['symbols'] if not (p := selected_predictions(frame, symbol, reports[symbol]['outer_selections'])).empty]
    frame = pd.concat([frame, *selected], ignore_index=True)
    previous, evidence = reference_rows(frame, config); frame = pd.concat([frame, previous], ignore_index=True)
    summary = [{'symbol': s, 'workflow': w, **metrics(g.target, g.probability_odd, config['threshold'])}
               for (s, w), g in frame.groupby(['symbol', 'workflow'], sort=False)]
    gaps, symbols = [], {}
    for symbol, report in reports.items():
        subset = frame.loc[frame.symbol.eq(symbol)]; comparisons = {}
        for a, b in [(a, b) for a in config['candidate_ids'][1:] for b in ['prior_m1', 'always_even']]+[('prior_m1', 'always_even')]:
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
    joblib.dump({'models': {s: r['models'] for s, r in reports.items()}, 'config': config, 'catalog': catalog}, out/'research_models.joblib', compress=3)
    artifacts = [p for p in out.iterdir() if p.is_file() and p.name not in ['manifest.json', 'verification.json']]
    checkpoint(out/'manifest.json', {'release_id': config['release_id'], 'status': 'PROVISIONAL_CONTROLLED_M1_RESEARCH_NOT_LIVE',
        'config': config, 'source_hashes': registry['source_hashes'], 'environment': registry['environment'],
        'reference_evidence': registry['reference_evidence'], 'metrics': summary, 'symbols': symbols,
        'control_reproduction': evidence, 'artifact_sha256': {p.name: sha256(p) for p in sorted(artifacts)},
        'outer_scores_used_as_feedback': False, 'sealed_price_rows_loaded_or_scored': False, 'submission_selected': False,
        'limitations': ['Development has been inspected repeatedly; this is not independent confirmation.',
            'Neither train-validation gaps nor label-shuffle diagnostics prove zero leakage or zero memorization.',
            'Reduced train-validation gap alone is not improvement: constant or underfit models can have small gaps.',
            'Raw MT5 timezone and previous EOD18:00 availability remain provisional assumptions.',
            'Pre2021 prices are audited only; no history extension or raw correction.',
            'Ablations change one conceptual factor; input channel changes also change convolution parameter counts.',
            'No outer-based threshold, seed, epoch or candidate selection; no automatic promotion.',
            'Focal sigmoid scores are not assumed calibrated probabilities; no guarantee of 60%.']})


def verify(out, packs, config):
    from .experiment import candidates, reference_evidence, source_hashes
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((out/'registration.json').read_text(encoding='utf-8')); specs = candidates(config)
    if (registry['config'] != config or registry['candidates'] != specs or registry['source_hashes'] != source_hashes(config)
            or registry['source_hashes'] != manifest['source_hashes'] or reference_evidence(config) != registry['reference_evidence']):
        raise ValueError('Frozen sources/config/reference lineage changed')
    for name, value in manifest['artifact_sha256'].items():
        if sha256(out/name) != value:
            raise ValueError(f'Generated artifact changed: {name}')
    for item in config['minute_inputs']+[{'path': config['daily_path'], 'sha256': config['daily_sha256']}]:
        if sha256(item['path']) != item['sha256']:
            raise ValueError('Immutable input changed')
    if (audit_inputs(config) != json.loads((out/'old_history_audit.json').read_text(encoding='utf-8'))
            or sha256(config['data_audit']['source_readme']) != registry['source_readme_sha256']):
        raise ValueError('Historical QA or provenance evidence changed')
    frame = pd.read_csv(out/'predictions.csv', float_precision='round_trip')
    summary = pd.read_csv(out/'summary.csv', float_precision='round_trip'); bundle = joblib.load(out/'research_models.joblib')
    if bundle['config'] != config:
        raise ValueError('Bundle config changed')
    expected_rows = config['outer_splits']*config['outer_test_size']
    if (frame.duplicated(['symbol', 'workflow', 'target_date']).any() or not frame.probability_odd.between(0, 1).all()
            or len(frame) != expected_rows*len(manifest['metrics']) or len(summary) != len(manifest['metrics'])
            or summary.duplicated(['symbol', 'workflow']).any()):
        raise ValueError('Incomplete/invalid outputs')
    counts = {'candidate_prefix_scores_checked': 0, 'inner_fit_records_checked': 0, 'outer_fit_records_checked': 0,
              'recorded_fit_warnings': 0, 'negative_control_runs_checked': 0}
    replays, expected_gaps = [], []
    for symbol in config['symbols']:
        pack = packs['recent'][symbol]; outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        report = manifest['symbols'][symbol]; dates = list(pack.target_dates[np.concatenate([v for _, v in outer])].strftime('%Y-%m-%d'))
        expected_workflows = {s['id'] for s in specs} | {f'{s["id"]}_seed_{seed}' for s in specs for seed in config['seeds']}
        expected_workflows |= {'always_even', 'majority_train', 'previous_integer_parity', 'v8_prior_m1'}
        qualified = all(r['selected'] is not None for r in report['outer_selections'])
        if qualified:
            expected_workflows.add('selected')
        if set(frame.loc[frame.symbol.eq(symbol), 'workflow']) != expected_workflows:
            raise ValueError('Missing/unregistered workflow')
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            group = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            lookup = pd.Series(pack.y, index=pack.target_dates.strftime('%Y-%m-%d'))
            if group.target_date.tolist() != dates or not np.array_equal(group.target, lookup.loc[group.target_date]):
                raise ValueError('Evaluation cohort/official target changed')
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
                    path = out/f'{symbol}_{label}_search_inner{j}.json'; block = json.loads(path.read_text(encoding='utf-8'))
                    if fit != block[spec['id']]['fit'] or fit['valid_start'] != str(pack.target_dates[valid[0]].date()) or fit['valid_end'] != str(pack.target_dates[valid[-1]].date()):
                        raise ValueError('Inner checkpoint/chronology changed')
                    verify_fit(fit, pack, train, spec, config)
                    _check_prediction_rows(block[spec['id']]['training_predictions'], pack, train, config['threshold'], fit['training_score'])
                    prediction = _check_prediction_rows(block[spec['id']]['predictions'], pack, valid, config['threshold'])
                    members = np.asarray(prediction.members.tolist())
                    if members.shape != (len(valid), len(config['seeds'])) or not np.allclose(members.mean(1), prediction.probability_odd, atol=1e-15, rtol=0):
                        raise ValueError('Seed mean changed')
                    expected_gaps.append(_gap(symbol, path.stem, -1, spec['id'], fit['training_score'], score(prediction.target, prediction.probability_odd, config['threshold'])))
                    counts['inner_fit_records_checked'] += 1; counts['recorded_fit_warnings'] += len(fit['warnings'])
                counts['candidate_prefix_scores_checked'] += 1
            chosen = report['outer_selections'][fold]['selected'] if fold < len(outer) else report['final_candidate']
            if choose(search['scores']) != chosen:
                raise ValueError('Selection used different evidence')
        if ((report['primary_accuracy'] is not None) != qualified
                or report['qualified_outer_folds'] != sum(s['selected'] is not None for s in report['outer_selections'])):
            raise ValueError('Partial-coverage primary accuracy forbidden')
        if qualified:
            regenerated = selected_predictions(frame.loc[~frame.workflow.eq('selected')], symbol, report['outer_selections']).sort_values('target_date')
            saved = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('selected')].sort_values('target_date')
            if not np.allclose(saved.probability_odd, regenerated.probability_odd, atol=1e-15, rtol=0):
                raise ValueError('Selected predictions differ from inner choice')
        for selection, (train, valid) in zip(report['outer_selections'], outer, strict=True):
            done = json.loads((out/f'{symbol}_outer{selection["fold"]}_done.json').read_text(encoding='utf-8'))
            block = json.loads((out/f'{symbol}_outer{selection["fold"]}_block.json').read_text(encoding='utf-8'))
            if (selection['training_end'] != str(pack.target_dates[train[-1]].date()) or selection['valid_start'] != str(pack.target_dates[valid[0]].date())
                    or selection['valid_end'] != str(pack.target_dates[valid[-1]].date()) or done['selection'] != selection):
                raise ValueError('Outer chronology changed')
            for spec in specs:
                name = spec['id']; fit = selection['workflows'][name]; verify_fit(fit, pack, train, spec, config)
                if fit != block[name]['fit'] or done['training_predictions'][name] != block[name]['training_predictions']:
                    raise ValueError('Outer checkpoint changed')
                _check_prediction_rows(done['training_predictions'][name], pack, train, config['threshold'], fit['training_score'])
                prediction = _check_prediction_rows(block[name]['predictions'], pack, valid, config['threshold'])
                validation = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(selection['fold']) & frame.workflow.eq(name)]
                if not np.allclose(prediction.probability_odd, validation.probability_odd, atol=1e-15, rtol=0):
                    raise ValueError('Outer predictions changed')
                members = np.asarray(prediction.members.tolist())
                if members.shape != (len(valid), len(config['seeds'])) or not np.allclose(members.mean(1), validation.probability_odd, atol=1e-15, rtol=0):
                    raise ValueError('Outer seed average changed')
                for j, seed in enumerate(config['seeds']):
                    stored = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(selection['fold']) & frame.workflow.eq(f'{name}_seed_{seed}')]
                    if not np.allclose(members[:, j], stored.probability_odd, atol=1e-15, rtol=0):
                        raise ValueError('Seed-specific predictions changed')
                expected_gaps.append(_gap(symbol, 'outer_DEFERRED_UNTIL_ALL_FITTING_COMPLETE', selection['fold'], name,
                    fit['training_score'], score(validation.target, validation.probability_odd, config['threshold'])))
                counts['outer_fit_records_checked'] += 1; counts['recorded_fit_warnings'] += len(fit['warnings'])
        models = bundle['models'][symbol]
        if set(models) != {s['id'] for s in specs}:
            raise ValueError('Final candidate set changed')
        for spec in specs:
            model = models[spec['id']]
            if model.spec != spec:
                raise ValueError('Final model spec changed')
            verify_fit(model.diagnostics, pack, np.arange(len(pack)), spec, config)
            fresh = MinuteTransform(spec, config).fit(pack, np.arange(len(pack)))
            tail = np.arange(len(pack)-3, len(pack)); no_labels = copy.copy(pack); no_labels.y = None
            if not np.array_equal(fresh.transform(pack, tail), model.normalizer.transform(pack, tail)):
                raise ValueError('Final normalization reconstruction changed')
            if not np.array_equal(predict_members(model, pack, tail, config), predict_members(model, no_labels, tail, config)):
                raise ValueError('Inference depends on labels')
            replays.append(f'{symbol}/{spec["id"]}'); counts['recorded_fit_warnings'] += len(model.diagnostics['warnings'])
        negative = json.loads((out/f'{symbol}_negative_control.json').read_text(encoding='utf-8'))
        train, val = list(chronological_splits(outer[0][0], config, inner=True))[-1]
        if (negative['settings'] != config['negative_control'] or negative['candidate'] != specs[0]
                or negative['normalizer_fit_dates'] != list(pack.target_dates[train].strftime('%Y-%m-%d'))
                or len(negative['rows']) != len(config['negative_control']['permutation_seeds'])):
            raise ValueError('Negative control changed')
        for row, seed in zip(negative['rows'], config['negative_control']['permutation_seeds'], strict=True):
            if (row['permutation_seed'] != seed or row['network_seed'] != config['negative_control']['network_seed']
                    or row['epochs'] != config['negative_control']['epochs'] or not row['held_out_labels_unchanged'] or not row['class_counts_unchanged']
                    or row['shuffled_training_labels_sha256'] != digest(shuffled_labels(pack, train, seed)[train].tolist())
                    or row['held_out_labels_sha256'] != digest(pack.y[val].tolist())):
                raise ValueError('Shuffled/held-out labels or negative training budget changed')
            _check_prediction_rows(row['validation_predictions'], pack, val, config['threshold'], row['validation_score'])
            counts['negative_control_runs_checked'] += 1
    gaps = pd.read_csv(out/'generalization_gaps.csv', float_precision='round_trip'); keys = ['symbol', 'scope', 'fold', 'workflow']
    compared = pd.DataFrame(expected_gaps).merge(gaps, on=keys, suffixes=('_expected', '_saved'), validate='one_to_one')
    if len(compared) != len(gaps) or len(compared) != len(expected_gaps):
        raise ValueError('Missing generalization gap rows')
    for column in set(gaps.columns)-set(keys):
        if not np.allclose(compared[column+'_expected'], compared[column+'_saved'], atol=1e-12, rtol=0):
            raise ValueError('Generalization gap report changed')
    _, evidence = reference_rows(frame, config); before = manifest['control_reproduction']
    if (evidence['predictions_sha256'] != before['predictions_sha256'] or evidence['rows'] != before['rows']
            or evidence['tolerance'] != before['tolerance']
            or max(evidence['max_absolute_difference'], before['max_absolute_difference']) > evidence['tolerance']):
        raise ValueError('Control reproduction changed beyond original tolerance')
    result = {'status': 'PASS', **counts, 'metric_rows_recomputed': len(manifest['metrics']), 'prediction_rows_checked': len(frame),
        'final_transform_label_free_replays': replays, 'final_model_records_checked': len(replays),
        'control_reproduction_after_csv': evidence, 'train_validation_gap_rows_recomputed': len(gaps),
        'old_history_audit_recomputed': True, 'pre2021_rows_admitted': False,
        'all_possible_leakage_or_memorization_ruled_out': False, 'sealed_scores_used': False,
        'timezone_status': config['timezone_status'], 'development_reused_not_independent': True}
    checkpoint(out/'verification.json', result)
    return result
