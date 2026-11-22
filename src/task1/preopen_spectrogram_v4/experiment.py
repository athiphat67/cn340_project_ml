"""Frozen compact/multiscale study with honest no-qualified-model handling."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram.audit import quality_report
from ..preopen_spectrogram.features import build_packs, load_daily
from ..preopen_spectrogram_v3.experiment import (checkpoint, environment, load_config as base_config,
                                               source_hashes as base_hashes, rank)
from ..preopen_v3.evaluate import metrics
from .diagnostics import run_checks
from .training import fit_candidate, predict_members, predict_probability

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name('config.json')


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding='utf-8'))
    config = base_config(ROOT/overrides['base_config'])
    config.update(overrides)
    config['config_path'] = str(Path(path).resolve())
    if (config['compact_width'] != 4 or config['time_bands'] != 3 or config['frequency_bands'] != 3
            or config['eligibility'] != {'minimum_balanced_accuracy_exclusive': .5, 'minimum_class_recall_exclusive': .0,
                                         'must_beat_training_majority': True}):
        raise ValueError('Unapproved architecture/eligibility protocol')
    return config


def candidates(config):
    common = {**config['architecture'], 'representation': 'spectrogram', 'readout': 'original',
              'history': 'extended', 'profile': 'price10', 'columns': config['feature_profiles']['price10'],
              'normalization': 'standard', 'lookback': 60, 'image_mode': 'combined', 'window': 'hann',
              'frequency_bands': config['frequency_bands'], 'time_bands': config['time_bands']}
    long, short = {'n_fft': 16, 'hop': 4}, {'n_fft': 8, 'hop': 2}
    result = [{**common, **long, 'id': 'control_N16', 'model_kind': 'control', 'scales': [long]}]
    for name, scales in [('compact_N16', [long]), ('compact_N8', [short]), ('compact_multiscale', [long, short])]:
        result.append({**common, 'id': name, 'model_kind': 'compact', 'width': config['compact_width'],
                       **scales[0], 'scales': scales})
    return result


def source_hashes(config):
    hashes = base_hashes(config)
    paths = [*Path(__file__).parent.glob('*.py'), *(ROOT/'tests/task1/preopen_spectrogram_v4').glob('test_*.py'),
             ROOT/'src/task1/preopen_spectrogram_v3/config.json']
    hashes.update({p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths})
    return hashes


def eligibility(score, baseline_accuracy, config):
    """Apply approved gate to combined INNER OOF, baseline fit separately per fold."""
    counts = [(score['true_even_pred_even'], score['true_even_pred_odd']),
              (score['true_odd_pred_odd'], score['true_odd_pred_even'])]
    recalls = [correct/(correct+wrong) if correct+wrong else 0. for correct, wrong in counts]
    settings = config['eligibility']
    reasons = []
    if min(recalls) <= settings['minimum_class_recall_exclusive']:
        reasons.append('zero_recall_for_at_least_one_class')
    if score['balanced_accuracy'] <= settings['minimum_balanced_accuracy_exclusive']:
        reasons.append('balanced_accuracy_not_above_50pct')
    if score['accuracy'] <= baseline_accuracy:
        reasons.append('does_not_beat_training_majority')
    return {'eligible': not reasons, 'reasons': reasons, 'recall_even': recalls[0], 'recall_odd': recalls[1],
            'baseline_accuracy': baseline_accuracy}


def choose(scores):
    eligible = [r for r in scores if r['eligibility']['eligible']]
    return max(eligible, key=rank)['candidate'] if eligible else None


def select(pack, indices, specs, config, path, progress):
    path = Path(path)
    end = str(pack.target_dates[indices[-1]].date())
    rows = []
    splits = list(chronological_splits(indices, config, inner=True))
    valid_indices = np.concatenate([v for _, v in splits])
    baseline_probabilities = np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in splits])
    baseline = metrics(pack.y[valid_indices], baseline_probabilities, config['threshold'])
    if path.exists():
        saved = json.loads(path.read_text(encoding='utf-8'))
        if saved['training_end'] != end or saved['baseline'] != baseline:
            raise ValueError('Cached prefix/baseline differs')
        rows = saved['scores']
        if len(rows) > len(specs) or any(r['candidate'] != specs[i] or r['order'] != i for i, r in enumerate(rows)):
            raise ValueError('Cached candidate order differs')
    for order, spec in enumerate(specs):
        if order < len(rows):
            continue
        start = time.monotonic()
        predictions, fits = [], []
        for train, valid in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                fitted = fit_candidate(pack, train, spec, config)
            probabilities = predict_probability(fitted, pack, valid, config)
            predictions.extend({'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                                'probability_odd': float(p)} for i, p in zip(valid, probabilities, strict=True))
            fits.append({**fitted.diagnostics, 'valid_start': str(pack.target_dates[valid[0]].date()),
                         'valid_end': str(pack.target_dates[valid[-1]].date()),
                         'warnings': [f'{w.category.__name__}: {w.message}' for w in caught]})
        score = metrics([r['target'] for r in predictions], [r['probability_odd'] for r in predictions], config['threshold'])
        rows.append({'candidate': spec, 'order': order, 'fits': fits, 'inner_predictions': predictions,
                     **score, 'eligibility': eligibility(score, baseline['accuracy'], config)})
        checkpoint(path, {'training_end': end, 'baseline': baseline, 'scores': rows})
        print(f"{progress} {spec['id']} inner={score['accuracy']:.4f} eligible={rows[-1]['eligibility']['eligible']} {time.monotonic()-start:.1f}s", flush=True)
    return choose(rows), rows


def evaluate_symbol(pack, specs, config, output):
    rows, selections = [], []
    for fold, (train, valid) in enumerate(chronological_splits(np.arange(len(pack)), config, inner=False)):
        done = output/f'{pack.symbol}_outer{fold}_done.json'
        if done.exists():
            document = json.loads(done.read_text(encoding='utf-8'))
            rows.extend(document['predictions']); selections.append(document['selection'])
            continue
        chosen, _ = select(pack, train, specs, config, output/f'{pack.symbol}_outer{fold}_search.json', f'{pack.symbol} outer{fold}')
        probabilities, details = {}, {}
        for spec in specs:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                fitted = fit_candidate(pack, train, spec, config)
            members = predict_members(fitted, pack, valid, config)
            probabilities[spec['id']] = members.mean(0)
            probabilities.update({f"{spec['id']}_seed_{seed}": members[i] for i, seed in enumerate(config['seeds'])})
            details[spec['id']] = {'candidate': spec, **fitted.diagnostics,
                                    'warnings': [f'{w.category.__name__}: {w.message}' for w in caught]}
        probabilities['majority_extended'] = np.full(len(valid), pack.y[train].mean())
        probabilities['previous_integer_parity'] = pack.previous[valid]
        block = [{'symbol': pack.symbol, 'fold': fold, 'workflow': name, 'target_date': str(pack.target_dates[i].date()),
                  'target': int(pack.y[i]), 'probability_odd': float(p)} for name, pvalues in probabilities.items()
                 for i, p in zip(valid, pvalues, strict=True)]
        record = {'fold': fold, 'training_end': str(pack.target_dates[train[-1]].date()),
                  'valid_start': str(pack.target_dates[valid[0]].date()), 'valid_end': str(pack.target_dates[valid[-1]].date()),
                  'selected': chosen, 'qualification_status': 'INNER_QUALIFIED' if chosen is not None else 'NO_INNER_QUALIFIED_MODEL',
                  'workflows': details}
        checkpoint(done, {'selection': record, 'predictions': block})
        rows.extend(block); selections.append(record)
        print(f'COMPLETE {pack.symbol} outer{fold}; outer scores deferred', flush=True)
    return rows, selections


def context(config_path, output, resume):
    config = load_config(config_path)
    output = Path(output or ROOT/config['output'])
    hashes, env, specs = source_hashes(config), environment(), candidates(config)
    if output.exists():
        if not resume:
            raise FileExistsError('Refusing to overwrite experiment')
        registry = json.loads((output/'registration.json').read_text(encoding='utf-8'))
        if registry['config'] != config or registry['source_hashes'] != hashes or registry['environment'] != env:
            raise ValueError('Resume requires identical source/config/environment')
        if (output/'verification.json').exists():
            raise FileExistsError('Completed experiment must not be overwritten')
    else:
        if resume:
            raise FileNotFoundError('No experiment to resume')
        output.mkdir(parents=True, exist_ok=False)
        checkpoint(output/'registration.json', {'config': config, 'source_hashes': hashes, 'environment': env,
                   'candidates': specs, 'created_at_utc': datetime.now(timezone.utc).isoformat(),
                   'selection_rule': 'INNER: both recalls>0, balanced accuracy>.5, accuracy>fold-trained majority; then accuracy/balanced/order',
                   'no_qualified_policy': 'None; no fallback winner or selective-day primary metric', 'outer_scores_used_as_feedback': False})
    daily, cleaning = load_daily(config)
    packs, _, catalog = build_packs(daily, config, sessions=cleaning['session_dates'])
    return config, output, hashes, env, specs, packs, cleaning, catalog


def prepare(config, output, specs, packs, cleaning, catalog):
    checkpoint(output/'cleaning_report.json', cleaning)
    checkpoint(output/'feature_quality.json', quality_report(packs, config))
    pd.DataFrame(catalog).to_csv(output/'feature_dictionary.csv', index=False)
    for symbol in config['symbols']:
        path = output/f'{symbol}_sanity.json'
        if not path.exists():
            pack = packs['extended'][symbol]
            train, _ = next(chronological_splits(np.arange(len(pack)), config, inner=False))
            checkpoint(path, run_checks(pack, train, specs, config))


def fit_symbol(pack, specs, config, output):
    done = output/f'{pack.symbol}_models.joblib'
    if done.exists():
        evidence = json.loads((output/f'{pack.symbol}_models_hash.json').read_text(encoding='utf-8'))
        if sha256(done) != evidence['sha256']:
            raise ValueError('Worker bundle changed')
        return joblib.load(done)
    if not (output/f'{pack.symbol}_sanity.json').exists():
        raise ValueError('Prepare training diagnostics before workers')
    rows, selections = evaluate_symbol(pack, specs, config, output)
    chosen, scores = select(pack, np.arange(len(pack)), specs, config, output/f'{pack.symbol}_final_search.json', f'{pack.symbol} final')
    models = {s['id']: fit_candidate(pack, np.arange(len(pack)), s, config) for s in specs}
    payload = {'predictions': rows, 'outer_selections': selections, 'final_candidate': chosen,
               'final_inner_scores': [{k: v for k, v in r.items() if k not in ('fits', 'inner_predictions')} for r in scores],
               'models': models, 'final_diagnostics': {name: m.diagnostics for name, m in models.items()}}
    joblib.dump(payload, done, compress=3)
    checkpoint(output/f'{pack.symbol}_models_hash.json', {'sha256': sha256(done)})
    print(f'WORKER COMPLETE {pack.symbol}; outer scores still deferred', flush=True)
    return payload


def selected_predictions(frame, symbol, selections):
    """Never report a primary Accuracy calculated on only the passing folds."""
    if any(r['selected'] is None for r in selections):
        return pd.DataFrame(columns=frame.columns)
    parts = [frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(r['fold']) & frame.workflow.eq(r['selected']['id'])].assign(workflow='selected')
             for r in selections]
    return pd.concat(parts, ignore_index=True)


def run(config_path=CONFIG_PATH, output=None, resume=False, prepare_only=False, worker=None):
    from .audit import finish, verify_artifacts
    c, out, hashes, env, specs, packs, cleaning, catalog = context(config_path, output, resume)
    with threadpool_limits(limits=c['training']['cpu_threads']):
        if worker is None:
            prepare(c, out, specs, packs, cleaning, catalog)
        if prepare_only:
            return {'status': 'PREPARED'}
        if worker is not None:
            if worker not in c['symbols']:
                raise ValueError('Unapproved worker symbol')
            fit_symbol(packs['extended'][worker], specs, c, out)
            return {'status': 'WORKER_COMPLETE'}
        reports = {s: fit_symbol(packs['extended'][s], specs, c, out) for s in c['symbols']}
    metadata = finish(reports, packs, catalog, c, out, hashes, env)
    verify_artifacts(out, packs, c)
    print('COMPLETE ALL: metrics/eligibility/chronology/artifacts verified', flush=True)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(CONFIG_PATH)); parser.add_argument('--output')
    parser.add_argument('--resume', action='store_true'); parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--worker', choices=['ADVANC', 'KBANK'])
    args = parser.parse_args()
    run(args.config, args.output, args.resume, args.prepare_only, args.worker)


if __name__ == '__main__':
    main()
