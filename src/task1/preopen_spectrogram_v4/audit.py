"""Deferred reporting; no partial-coverage Accuracy and no post-hoc promotion."""
from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram_v3.audit import check_fit, check_metrics
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .features import InputTransform
from .training import predict_probability


def previous_predictions(frame, config):
    from .experiment import ROOT
    keys = ['symbol', 'fold', 'target_date', 'target']
    expected = frame.loc[frame.workflow.eq('control_N16'), keys].sort_values(keys).reset_index(drop=True)
    result, evidence = [], {}
    for name, item in config['previous_runs'].items():
        path = ROOT/item['path']
        manifest = json.loads((path/'manifest.json').read_text(encoding='utf-8'))
        if any(manifest[k] != config[k] for k in ('target_definition', 'deadline_exclusive', 'sealed_start')):
            raise ValueError('Previous prediction contract differs')
        full = pd.read_csv(path/'predictions.csv')
        old = full.loc[full.workflow.eq(item['workflow'])].copy()
        if not old[keys].sort_values(keys).reset_index(drop=True).equals(expected):
            raise ValueError('Previous dates/labels differ')
        evidence[name] = {'manifest_sha256': sha256(path/'manifest.json'), 'predictions_sha256': sha256(path/'predictions.csv')}
        if name == 'previous_v3':
            pair = frame.loc[frame.workflow.eq('control_N16')].merge(full.loc[full.workflow.eq('N16_original')], on=keys,
                                                                   suffixes=('_new', '_old'), validate='one_to_one')
            if len(pair) != len(expected):
                raise ValueError('Incomplete control reproduction')
            difference = float(np.abs(pair.probability_odd_new-pair.probability_odd_old).max())
            if difference > 1e-15:
                raise ValueError('Historical control probabilities differ')
            evidence[name]['control_reproduction'] = {'status': 'PASS', 'rows': len(pair), 'max_absolute_difference': difference, 'tolerance': 1e-15}
        old['workflow'] = name
        result.append(old)
    return pd.concat(result, ignore_index=True), evidence


def comparisons(frame, config):
    names = ['control_N16', 'compact_N16', 'compact_N8', 'compact_multiscale']
    contrasts = [(a, b) for a in names for b in ('majority_extended', 'previous_integer_parity', 'previous_v3')]
    contrasts += [(a, 'control_N16') for a in names[1:]]
    contrasts += [('compact_multiscale', 'compact_N16'), ('compact_multiscale', 'compact_N8')]
    if 'selected' in set(frame.workflow):
        contrasts += [('selected', b) for b in ('control_N16', 'majority_extended', 'previous_v2', 'previous_v3')]
    result = {}
    keys = ['symbol', 'fold', 'target_date', 'target']
    for a, b in contrasts:
        pairs = frame.loc[frame.workflow.eq(a)].merge(frame.loc[frame.workflow.eq(b)], on=keys,
                                                     suffixes=('_a', '_b'), validate='one_to_one').sort_values('target_date')
        if len(pairs) != config['outer_splits']*config['outer_test_size']:
            raise ValueError('Incomplete paired comparison; selective-day scoring forbidden')
        result[f'{a}_minus_{b}'] = paired_block_interval(pairs.target, pairs.probability_odd_a, pairs.probability_odd_b, config)
    return result


def finish(reports, packs, catalog, config, output, hashes, env):
    from .experiment import checkpoint, eligibility, selected_predictions, source_hashes
    frame = pd.DataFrame([r for report in reports.values() for r in report['predictions']])
    selected = [part for s in config['symbols']
                if not (part := selected_predictions(frame, s, reports[s]['outer_selections'])).empty]
    frame = pd.concat([frame, *selected], ignore_index=True)
    old, evidence = previous_predictions(frame, config)
    frame = pd.concat([frame, old], ignore_index=True)
    summary = [{'symbol': s, 'workflow': w, **metrics(g.target, g.probability_odd, config['threshold'])}
               for (s, w), g in frame.groupby(['symbol', 'workflow'], sort=False)]
    symbols, models = {}, {}
    for symbol, report in reports.items():
        subset = frame.loc[frame.symbol.eq(symbol)]
        primary = next((r for r in summary if r['symbol'] == symbol and r['workflow'] == 'selected'), None)
        baseline = next(r for r in summary if r['symbol'] == symbol and r['workflow'] == 'majority_extended')
        passed = sum(r['selected'] is not None for r in report['outer_selections'])
        accepted = eligibility(primary, baseline['accuracy'], config) if primary is not None else None
        symbols[symbol] = {k: report[k] for k in ('outer_selections', 'final_candidate', 'final_inner_scores', 'final_diagnostics')}
        symbols[symbol].update({'qualified_outer_folds': passed, 'total_outer_folds': config['outer_splits'],
                               'primary_accuracy': primary['accuracy'] if primary is not None else None,
                               'qualification_status': 'FULL_COVERAGE_INNER_QUALIFIED' if primary is not None else 'NO_FULL_COVERAGE_QUALIFIED_WORKFLOW',
                               'outer_acceptance_diagnostic': accepted, 'paired_comparisons': comparisons(subset, config)})
        models[symbol] = report['models']
        pack = packs['extended'][symbol]
        for name, fitted in models[symbol].items():
            probabilities = predict_probability(fitted, pack, np.arange(len(pack)), config)
            symbols[symbol]['final_diagnostics'][name]['in_sample_metrics_NOT_FORECAST_ACCURACY'] = metrics(pack.y, probabilities, config['threshold'])
    if hashes != source_hashes(config):
        raise RuntimeError('Registered source changed during training')
    frame.to_csv(output/'predictions.csv', index=False)
    pd.DataFrame(summary).to_csv(output/'summary.csv', index=False)
    metadata = {'release_id': config['release_id'], 'status': 'EXPLORATORY_COMPACT_MULTISCALE_CNN_NOT_LIVE',
                'research_decision': 'NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION', 'source_hashes': hashes,
                'environment': env, 'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                **{k: config[k] for k in ('target_definition', 'deadline_exclusive', 'timezone', 'sealed_start', 'daily_sha256', 'goal_accuracy')},
                'eligibility_protocol': config['eligibility'], 'outer_scores_used_as_feedback': False,
                'test_prices_loaded_or_scored_by_this_experiment': False, 'whole_source_file_hashed': True,
                'symbols': symbols, 'metrics': summary, 'previous_run_evidence': evidence,
                'development_goal_met': {s: symbols[s]['primary_accuracy'] is not None and
                                         symbols[s]['primary_accuracy'] >= config['goal_accuracy'] and
                                         symbols[s]['outer_acceptance_diagnostic']['eligible'] for s in config['symbols']},
                'limitations': ['Repeated Development, not independent Test; choice to research V4 followed prior outer results.',
                                'Inner qualification does not guarantee skill or both predicted classes on future days.',
                                'No fallback qualified winner or selective-day Accuracy; all fixed candidates predict every date.',
                                'Compact readout and width change together vs control: pipeline comparison, not a causal isolation.',
                                'Shared multiscale adds representation, not new observations/features or guaranteed information.',
                                'Tiny-set memorization is an optimizer/capacity diagnostic, NOT stock forecast accuracy.',
                                'Prior EOD18:00 availability assumed; historical publication timing not proven.',
                                'Pre2021 calendars provider-inferred; corporate actions not independently verified.',
                                'Earlier legacy audit saw sealed-period metadata; no sealed scores/selection used here.',
                                'No new volume/external/intraday admission, raw numerical bypass, class weights or threshold/seed tuning.']}
    joblib.dump({'metadata': metadata, 'config': config, 'models': models, 'catalog': catalog}, output/'research_models.joblib', compress=3)
    checkpoint(output/'manifest.json', {**metadata, 'bundle_sha256': sha256(output/'research_models.joblib')})
    return metadata


def verify_artifacts(output, packs, config):
    from .experiment import candidates, checkpoint, choose, eligibility, source_hashes
    output = Path(output)
    manifest = json.loads((output/'manifest.json').read_text(encoding='utf-8'))
    registry = json.loads((output/'registration.json').read_text(encoding='utf-8'))
    specs = candidates(config)
    if (registry['config'] != config or registry['candidates'] != specs or
            registry['source_hashes'] != manifest['source_hashes'] or source_hashes(config) != manifest['source_hashes']):
        raise ValueError('Frozen registration changed')
    if sha256(config['daily_path']) != config['daily_sha256'] or sha256(output/'research_models.joblib') != manifest['bundle_sha256']:
        raise ValueError('Input/bundle hash differs')
    bundle = joblib.load(output/'research_models.joblib')
    if bundle['config'] != config or bundle['metadata'] != {k: v for k, v in manifest.items() if k != 'bundle_sha256'}:
        raise ValueError('Bundle metadata differs')
    frame = pd.read_csv(output/'predictions.csv')
    summary = pd.read_csv(output/'summary.csv')
    if frame.duplicated(['symbol', 'workflow', 'target_date']).any() or not frame.probability_odd.between(0, 1).all():
        raise ValueError('Invalid prediction records')
    expected_rows = config['outer_splits']*config['outer_test_size']
    if len(frame) != len(manifest['metrics'])*expected_rows or len(summary) != len(manifest['metrics']):
        raise ValueError('Unaccounted/missing prediction or summary rows')
    trials, fits, warnings_count, replays, sanity_records = 0, 0, 0, [], 0
    for symbol in config['symbols']:
        pack = packs['extended'][symbol]
        outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        dates = pack.target_dates[np.concatenate([v for _, v in outer])]
        report = manifest['symbols'][symbol]
        names = {s['id'] for s in specs} | {f"{s['id']}_seed_{seed}" for s in specs for seed in config['seeds']}
        names |= {'majority_extended', 'previous_integer_parity'} | set(config['previous_runs'])
        passed = sum(r['selected'] is not None for r in report['outer_selections'])
        if passed == config['outer_splits']:
            names.add('selected')
        if {r['workflow'] for r in manifest['metrics'] if r['symbol'] == symbol} != names:
            raise ValueError('Missing/unregistered workflow or partial primary score')
        for row in [r for r in manifest['metrics'] if r['symbol'] == symbol]:
            subset = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row['workflow'])].sort_values('target_date')
            np.testing.assert_array_equal(pd.to_datetime(subset.target_date).to_numpy(), dates.to_numpy())
            np.testing.assert_array_equal(subset.target, pack.y[pack.target_dates.get_indexer(dates)])
            if (pd.to_datetime(subset.target_date) >= pd.Timestamp(config['sealed_start'])).any():
                raise ValueError('Sealed evaluation date')
            check_metrics(row, subset.target, subset.probability_odd, config['threshold'])
            saved = summary.loc[summary.symbol.eq(symbol) & summary.workflow.eq(row['workflow'])]
            if len(saved) != 1:
                raise ValueError('Duplicate/missing summary')
            for key, value in row.items():
                if isinstance(value, (int, float)) and not np.isclose(saved.iloc[0][key], value, rtol=0, atol=1e-12):
                    raise ValueError('Summary differs')
        if comparisons(frame.loc[frame.symbol.eq(symbol)], config) != report['paired_comparisons']:
            raise ValueError('Paired intervals differ')
        sanity = json.loads((output/f'{symbol}_sanity.json').read_text(encoding='utf-8'))
        if sanity['settings'] != config['diagnostics'] or sanity['optimizer_gradient_checks'] != 'PASS':
            raise ValueError('Diagnostic settings/optimizer checks differ')
        allowed = set(str(d.date()) for d in pack.target_dates[outer[0][0]])
        for record in sanity['records']:
            sanity_records += 1
            if not set(record['training_dates']).issubset(allowed) or record['rows'] != 2*config['diagnostics']['examples_per_class']:
                raise ValueError('Diagnostic escaped first outer training prefix')
            if not all(v > 0 and np.isfinite(v) for v in record['parameter_update_norms'].values()):
                raise ValueError('Invalid optimizer diagnostic')
            if record['memorization_reached'] != (record['training_accuracy'] >= config['diagnostics']['minimum_training_accuracy']):
                raise ValueError('Memorization flag differs')
        for fold in range(config['outer_splits']+1):
            final = fold == config['outer_splits']
            name = 'final' if final else f'outer{fold}'
            train = np.arange(len(pack)) if final else outer[fold][0]
            search = json.loads((output/f'{symbol}_{name}_search.json').read_text(encoding='utf-8'))
            if search['training_end'] != str(pack.target_dates[train[-1]].date()) or len(search['scores']) != len(specs):
                raise ValueError('Search prefix/candidate count differs')
            inner = list(chronological_splits(train, config, inner=True))
            idx = np.concatenate([v for _, v in inner])
            baseline_probs = np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in inner])
            check_metrics(search['baseline'], pack.y[idx], baseline_probs, config['threshold'])
            for order, row in enumerate(search['scores']):
                trials += 1
                if row['candidate'] != specs[order] or row['order'] != order or len(row['fits']) != len(inner):
                    raise ValueError('Candidate identity/order differs')
                pred = pd.DataFrame(row['inner_predictions'])
                np.testing.assert_array_equal(pd.to_datetime(pred.target_date).to_numpy(), pack.target_dates[idx].to_numpy())
                np.testing.assert_array_equal(pred.target, pack.y[idx])
                check_metrics(row, pred.target, pred.probability_odd, config['threshold'])
                if row['eligibility'] != eligibility(row, search['baseline']['accuracy'], config):
                    raise ValueError('Inner eligibility differs')
                for fit, (tr, va) in zip(row['fits'], inner, strict=True):
                    check_fit(fit, pack, tr, config)
                    if (fit['valid_start'] != str(pack.target_dates[va[0]].date()) or fit['valid_end'] != str(pack.target_dates[va[-1]].date())
                            or not fit['training_end'] < fit['valid_start'] <= fit['valid_end'] <= search['training_end']):
                        raise ValueError('Inner chronology differs')
                    fits += 1; warnings_count += len(fit['warnings'])
            chosen = choose(search['scores'])
            if final:
                if report['final_candidate'] != chosen:
                    raise ValueError('Final qualification differs')
                for spec in specs:
                    fit = report['final_diagnostics'][spec['id']]
                    check_fit(fit, pack, train, config)
            else:
                record = report['outer_selections'][fold]
                if record['selected'] != chosen:
                    raise ValueError('Outer winner differs from INNER qualification')
                for spec in specs:
                    fit = record['workflows'][spec['id']]
                    check_fit(fit, pack, train, config)
                    warnings_count += len(fit['warnings'])
                    members = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.str.startswith(spec['id']+'_seed_')]
                    actual = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.eq(spec['id'])]
                    means = members.groupby('target_date').probability_odd.mean().reindex(actual.target_date)
                    np.testing.assert_allclose(means, actual.probability_odd, rtol=0, atol=1e-15)
                if 'selected' in names:
                    selected = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.eq('selected')]
                    actual = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.eq(chosen['id'])]
                    np.testing.assert_array_equal(selected.probability_odd, actual.probability_odd)
        primary = next((r for r in manifest['metrics'] if r['symbol'] == symbol and r['workflow'] == 'selected'), None)
        if report['qualified_outer_folds'] != passed or report['primary_accuracy'] != (primary['accuracy'] if primary else None):
            raise ValueError('Primary coverage/accuracy differs')
        baseline = next(r for r in manifest['metrics'] if r['symbol'] == symbol and r['workflow'] == 'majority_extended')
        if report['outer_acceptance_diagnostic'] != (eligibility(primary, baseline['accuracy'], config) if primary else None):
            raise ValueError('Outer acceptance diagnostic differs')
        targetless = copy.copy(pack); targetless.y = None
        for spec in specs:
            fitted = bundle['models'][symbol][spec['id']]
            if fitted.spec != spec:
                raise ValueError('Final model spec differs')
            fresh = InputTransform(spec, config).fit(pack, np.arange(len(pack)))
            for old, new in zip(fitted.normalizer.transforms, fresh.transforms, strict=True):
                np.testing.assert_array_equal(old.image_mean, new.image_mean)
                np.testing.assert_array_equal(old.image_std, new.image_std)
                np.testing.assert_array_equal(old.sequence.training_observation_positions, new.sequence.training_observation_positions)
            sample = [0, len(pack)-1]
            np.testing.assert_array_equal(fresh.transform(pack, sample), fitted.normalizer.transform(pack, sample))
            p = predict_probability(fitted, pack, sample, config)
            np.testing.assert_array_equal(p, predict_probability(fitted, targetless, sample, config))
            replays.append({'symbol': symbol, 'candidate': spec['id'], 'probabilities': p.tolist(), 'scope': 'Training-row smoke NOT Accuracy'})
    result = {'status': 'PASS', 'metric_rows_recomputed': len(manifest['metrics']), 'prediction_rows': len(frame),
              'candidate_records': trials, 'inner_fits_checked': fits, 'recorded_fit_warnings': warnings_count,
              'source_hashes_checked': len(manifest['source_hashes']), 'sanity_records_checked': sanity_records,
              'no_partial_primary_accuracy': True, 'label_free_smoke': replays}
    checkpoint(output/'verification.json', result)
    return result
