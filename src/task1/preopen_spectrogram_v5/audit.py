"""Deferred scores and independent reconstruction checks for the minute ablation."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram_v2.experiment import checkpoint
from ..preopen_spectrogram_v3.audit import check_fit, check_metrics
from ..preopen_spectrogram_v4.experiment import choose, eligibility, selected_predictions
from ..preopen_spectrogram_v4.features import InputTransform
from ..preopen_spectrogram_v4.training import predict_probability
from ..preopen_v3.evaluate import metrics, paired_block_interval


def finish(reports, packs, catalog, config, out, registry):
    from .experiment import ROOT, source_hashes
    frame = pd.DataFrame([row for report in reports.values() for row in report['predictions']])
    parts = [part for symbol in config['symbols']
             if not (part := selected_predictions(frame, symbol, reports[symbol]['outer_selections'])).empty]
    frame = pd.concat([frame, *parts], ignore_index=True)
    # Frozen V4 helper's historical key is a label, not this run's history.
    frame['workflow'] = frame.workflow.replace({'majority_extended': 'majority_train'})
    old_path = ROOT/config['old_v4_output']
    old_manifest = json.loads((old_path/'manifest.json').read_text(encoding='utf-8'))
    for key in ('target_definition', 'deadline_exclusive', 'sealed_start'):
        if old_manifest[key] != config[key]:
            raise ValueError('Historical contract differs')
    old = pd.read_csv(old_path/'predictions.csv')
    keys = ['symbol', 'fold', 'target_date', 'target']
    expected = frame.loc[frame.workflow.eq('daily10'), keys].sort_values(keys).reset_index(drop=True)
    old = old.loc[old.workflow.eq('compact_multiscale')].copy()
    if not old[keys].sort_values(keys).reset_index(drop=True).equals(expected):
        raise ValueError('Not the same 400 outer dates and labels as V4')
    old['workflow'] = 'v4_extended_multiscale'
    frame = pd.concat([frame, old], ignore_index=True)
    summary = [{'symbol': s, 'workflow': w, **metrics(g.target, g.probability_odd, config['threshold'])}
               for (s, w), g in frame.groupby(['symbol', 'workflow'], sort=False)]
    symbols = {}
    for symbol, report in reports.items():
        sub = frame.loc[frame.symbol.eq(symbol)]
        primary = next((r for r in summary if r['symbol'] == symbol and r['workflow'] == 'selected'), None)
        comparisons = {}
        for name in ('hybrid10', 'hybrid12'):
            for reference in ('daily10', 'majority_train', 'v4_extended_multiscale'):
                pairs = sub.loc[sub.workflow.eq(name)].merge(sub.loc[sub.workflow.eq(reference)], on=keys,
                                                           suffixes=('_a', '_b'), validate='one_to_one').sort_values('target_date')
                if len(pairs) != 400:
                    raise ValueError('Incomplete paired comparison')
                comparisons[f'{name}_minus_{reference}'] = paired_block_interval(pairs.target, pairs.probability_odd_a,
                                                                                pairs.probability_odd_b, config)
        symbols[symbol] = {'primary_accuracy': primary['accuracy'] if primary else None,
                           'qualified_outer_folds': sum(r['selected'] is not None for r in report['outer_selections']),
                           'outer_selections': report['outer_selections'], 'final_candidate': report['final_candidate'],
                           'final_inner_scores': report['final_inner_scores'], 'comparisons': comparisons,
                           'qualification_status': 'FULL_COVERAGE_INNER_QUALIFIED' if primary else 'NO_FULL_COVERAGE_QUALIFIED_WORKFLOW'}
    if registry['source_hashes'] != source_hashes(config):
        raise RuntimeError('Source changed during the frozen experiment')
    frame.to_csv(out/'predictions.csv', index=False)
    pd.DataFrame(summary).to_csv(out/'summary.csv', index=False)
    payload = {'models': {s: r['models'] for s, r in reports.items()}, 'config': config, 'catalog': catalog}
    joblib.dump(payload, out/'research_models.joblib', compress=3)
    checkpoint(out/'manifest.json', {'status': 'PROVISIONAL_PRIOR_MINUTE_RESEARCH_NOT_LIVE',
               'release_id': config['release_id'], 'config': config, 'source_hashes': registry['source_hashes'],
               'environment': registry['environment'], 'symbols': symbols, 'metrics': summary,
               'bundle_sha256': sha256(out/'research_models.joblib'), 'outer_scores_used_as_feedback': False,
               'sealed_price_rows_loaded_or_scored': False, 'new_friend_data_admitted': False,
               'old_v4_predictions_sha256': sha256(old_path/'predictions.csv'),
               'limitations': ['Repeated Development, not independent confirmation.',
                               'Minute timezone/start semantics and EOD availability are inherited assumptions.',
                               'No volume, raw numeric bypass, threshold tuning, seed selection or deployment.',
                               'Daily vs hybrid also changes the first convolution parameter count.',
                               'Quality counts are observed density, not proof of exchange completeness.',
                               'Minute summaries are transformed across 60 sessions, not at minute-frequency.',
                               'V4 helper internally calls majority_train majority_extended; history here is recent.']})


def verify(out, packs, config):
    from .experiment import candidates, source_hashes
    out = Path(out)
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((out/'registration.json').read_text(encoding='utf-8'))
    if (source_hashes(config) != registry['source_hashes'] or manifest['source_hashes'] != registry['source_hashes']
            or registry['config'] != config or registry['candidates'] != candidates(config)):
        raise ValueError('Registration differs')
    for field in ('daily', 'minute'):
        if sha256(config[f'{field}_path']) != config[f'{field}_sha256']:
            raise ValueError('Raw input changed')
    if sha256(out/'research_models.joblib') != manifest['bundle_sha256']:
        raise ValueError('Bundle changed')
    bundle = joblib.load(out/'research_models.joblib')
    if bundle['config'] != config:
        raise ValueError('Bundle config changed')
    frame, summaries = pd.read_csv(out/'predictions.csv'), pd.read_csv(out/'summary.csv')
    if (frame.duplicated(['symbol', 'workflow', 'target_date']).any() or not frame.probability_odd.between(0, 1).all()
            or len(frame) != 400*len(manifest['metrics']) or len(summaries) != len(manifest['metrics'])):
        raise ValueError('Invalid/incomplete output')
    checks, searches, fits, warning_count, replays = 0, 0, 0, 0, []
    for symbol in config['symbols']:
        pack = packs['recent'][symbol]
        outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        expected_dates = [str(d.date()) for d in pack.target_dates[np.concatenate([v for _, v in outer])]]
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            group = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            if group.target_date.tolist() != expected_dates:
                raise ValueError('Evaluation cohort changed')
            lookup = pd.Series(pack.y, index=pack.target_dates.strftime('%Y-%m-%d'))
            if not np.array_equal(group.target.to_numpy(), lookup.loc[group.target_date].to_numpy()):
                raise ValueError('Saved truth differs from raw-close target')
            check_metrics(row, group.target, group.probability_odd, config['threshold'])
            saved = summaries.loc[summaries.symbol.eq(symbol) & summaries.workflow.eq(row['workflow'])].iloc[0]
            check_metrics(saved, group.target, group.probability_odd, config['threshold'])
            checks += 1
        report = manifest['symbols'][symbol]
        all_prefixes = [t for t, _ in outer]+[np.arange(len(pack))]
        for fold, training in enumerate(all_prefixes):
            label = f'outer{fold}' if fold < len(outer) else 'final'
            search = json.loads((out/f'{symbol}_{label}_search.json').read_text(encoding='utf-8'))
            inner = list(chronological_splits(training, config, inner=True))
            valid = np.concatenate([v for _, v in inner])
            baseline = metrics(pack.y[valid], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in inner]), .5)
            if search['baseline'] != baseline or len(search['scores']) != len(candidates(config)):
                raise ValueError('Search baseline/count differs')
            for order, row in enumerate(search['scores']):
                if row['candidate'] != candidates(config)[order] or row['order'] != order or len(row['fits']) != len(inner):
                    raise ValueError('Search candidate changed')
                pred = pd.DataFrame(row['inner_predictions'])
                if pred.target_date.tolist() != list(pack.target_dates[valid].strftime('%Y-%m-%d')):
                    raise ValueError('Inner validation dates changed')
                if not np.array_equal(pred.target.to_numpy(), pack.y[valid]):
                    raise ValueError('Inner labels changed')
                check_metrics(row, pred.target, pred.probability_odd, .5)
                if row['eligibility'] != eligibility(row, baseline['accuracy'], config):
                    raise ValueError('Eligibility changed')
                for fit, (t, v) in zip(row['fits'], inner, strict=True):
                    check_fit(fit, pack, t, config)
                    if not pack.target_dates[t[-1]] < pack.target_dates[v[0]]:
                        raise ValueError('Chronology violation')
                    warning_count += len(fit['warnings']); fits += 1
                searches += 1
            chosen = choose(search['scores'])
            expected = report['outer_selections'][fold]['selected'] if fold < len(outer) else report['final_candidate']
            if chosen != expected:
                raise ValueError('Inner selection changed')
        has_selected = not frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('selected')].empty
        all_qualified = all(r['selected'] is not None for r in report['outer_selections'])
        if has_selected != all_qualified or (report['primary_accuracy'] is not None) != all_qualified:
            raise ValueError('Partial-coverage primary score forbidden')
        for spec in candidates(config):
            model = bundle['models'][symbol][spec['id']]
            check_fit(model.diagnostics, pack, np.arange(len(pack)), config)
            fitted = InputTransform(spec, config).fit(pack, np.arange(len(pack)))
            tail = np.arange(len(pack)-3, len(pack))
            if not np.array_equal(fitted.transform(pack, tail), model.normalizer.transform(pack, tail)):
                raise ValueError('Train-only transform reconstruction differs')
            no_labels = copy.copy(pack); no_labels.y = None
            if not np.array_equal(predict_probability(model, pack, tail, config), predict_probability(model, no_labels, tail, config)):
                raise ValueError('Inference requires future label')
            replays.append(f'{symbol}/{spec["id"]}')
    result = {'status': 'PASS', 'metric_rows_recomputed': checks, 'candidate_searches_checked': searches,
              'inner_fits_checked': fits, 'recorded_inner_fit_warnings': warning_count,
              'final_transform_and_label_free_replays': replays,
              'input_source_config_bundle_hashes': 'PASS', 'same_400_dates_as_v4': True,
              'partial_primary_accuracy_forbidden': True, 'sealed_scores_used': False}
    checkpoint(out/'verification.json', result)
    return result
