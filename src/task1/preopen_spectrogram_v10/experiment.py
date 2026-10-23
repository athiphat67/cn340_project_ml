"""Seven one-factor M1 comparisons, frozen before training, no outer feedback."""
from __future__ import annotations

import argparse
import copy
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram.features import load_daily
from ..preopen_spectrogram_v2.experiment import checkpoint, environment
from ..preopen_spectrogram_v4.experiment import choose, eligibility
from ..preopen_spectrogram_v8.data import build_packs, load_minutes
from ..preopen_spectrogram_v8.experiment import candidates as parent_candidates, load_config as parent_config
from ..preopen_spectrogram_v9.experiment import (load_config as fusion_config, reference_evidence as parent_reference,
                                               source_hashes as frozen_hashes)
from ..preopen_v3.evaluate import metrics
from .data_audit import audit_inputs
from .training import fit_candidate, fit_key, gradient_check, negative_control, predict_members, score

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name('config.json')
IDS = ['prior_m1', 'm1_bce', 'm1_width2', 'm1_weight_decay005', 'm1_dropout040', 'm1_power_only', 'm1_no_parity']
ABLATIONS = [{}, {'loss_kind': 'bce', 'gamma': 0., 'beta': 0.}, {'width': 2}, {'weight_decay': .05},
             {'dropout': .4}, {'spectral_components': 'power_only'}, {'columns': ['log_return_bps', 'log_range_bps']}]


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding='utf-8'))
    config = parent_config(ROOT/overrides['base_config'])
    allowed = {'base_config', 'release_id', 'output', 'reference_run', 'candidate_ids', 'ablations', 'sanity',
               'negative_control', 'data_audit', 'research_accessed_at'}
    if (set(overrides)-allowed or overrides['candidate_ids'] != IDS or overrides['ablations'] != ABLATIONS
            or overrides['data_audit']['end_exclusive'] != config['histories']['recent']):
        raise ValueError('Unregistered candidates or evaluation/data contract override')
    config.update(overrides); config['config_path'] = str(Path(path).resolve())
    return config


def candidates(config):
    template = parent_candidates(config)[1]
    return [{**copy.deepcopy(template), **copy.deepcopy(delta), 'id': name}
            for name, delta in zip(config['candidate_ids'], config['ablations'], strict=True)]


def source_hashes(config):
    hashes = frozen_hashes(fusion_config())
    paths = [*Path(__file__).parent.glob('*.py'), Path(config['config_path']),
        Path(__file__).with_name('METHOD_TH.md'), Path(__file__).with_name('RELATED_WORK_TH.md'),
        Path(__file__).with_name('references.bib'), *(ROOT/'tests/task1/preopen_spectrogram_v10').glob('test_*.py')]
    hashes.update({p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths})
    return hashes


def reference_evidence(config):
    evidence = parent_reference(config)
    # Preserve V9 as well; only inspect its identities, never its candidate scores during fitting.
    path = ROOT/fusion_config()['output']
    manifest = json.loads((path/'manifest.json').read_text(encoding='utf-8'))
    verified = json.loads((path/'verification.json').read_text(encoding='utf-8'))
    if verified['status'] != 'PASS' or any(sha256(path/name) != value for name, value in manifest['artifact_sha256'].items()):
        raise ValueError('Frozen V9 artifacts changed')
    return {**evidence, 'v9_manifest_sha256': sha256(path/'manifest.json'), 'v9_verification_sha256': sha256(path/'verification.json')}


def check_row(row, pack, training, validation, spec, config):
    if (row['fit']['fit_key'] != fit_key(pack, training, spec, config)
            or [p['target_date'] for p in row['predictions']] != list(pack.target_dates[validation].strftime('%Y-%m-%d'))
            or [p['target'] for p in row['predictions']] != pack.y[validation].tolist()
            or [p['target_date'] for p in row['training_predictions']] != list(pack.target_dates[training].strftime('%Y-%m-%d'))
            or [p['target'] for p in row['training_predictions']] != pack.y[training].tolist()):
        raise ValueError('Cached training prefix/validation cohort differs')


def fit_block(pack, training, validation, specs, config, path, progress):
    block = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if set(block)-{s['id'] for s in specs}:
        raise ValueError('Unregistered cached candidate')
    for spec in specs:
        name = spec['id']
        if name not in block:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always'); model = fit_candidate(pack, training, spec, config)
            train_values = predict_members(model, pack, training, config)
            valid_values = predict_members(model, pack, validation, config)
            block[name] = {'fit': {**model.diagnostics, 'warnings': [f'{w.category.__name__}: {w.message}' for w in caught],
                'valid_start': str(pack.target_dates[validation[0]].date()), 'valid_end': str(pack.target_dates[validation[-1]].date()),
                'training_score': score(pack.y[training], train_values.mean(0), config['threshold'])},
                'training_predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]), 'probability_odd': float(p)}
                    for i, p in zip(training, train_values.mean(0), strict=True)],
                'predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                    'probability_odd': float(p), 'members': valid_values[:, j].tolist()}
                    for j, (i, p) in enumerate(zip(validation, valid_values.mean(0), strict=True))]}
            checkpoint(path, block)
            print(f'{progress} {name} fitted; held-out outer scores deferred', flush=True)
        check_row(block[name], pack, training, validation, spec, config)
    return block


def select(pack, indices, specs, config, path, progress):
    splits = list(chronological_splits(indices, config, inner=True)); valid = np.concatenate([v for _, v in splits])
    baseline = metrics(pack.y[valid], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in splits]), config['threshold'])
    blocks = [fit_block(pack, train, val, specs, config, path.with_name(path.stem+f'_inner{j}.json'), progress+f' INNER{j}')
              for j, (train, val) in enumerate(splits)]
    rows = []
    for order, spec in enumerate(specs):
        predictions = [p for b in blocks for p in b[spec['id']]['predictions']]
        result = metrics([p['target'] for p in predictions], [p['probability_odd'] for p in predictions], config['threshold'])
        rows.append({'candidate': spec, 'order': order, **result, 'eligibility': eligibility(result, baseline['accuracy'], config),
            'inner_predictions': predictions, 'fits': [b[spec['id']]['fit'] for b in blocks]})
    checkpoint(path, {'training_end': str(pack.target_dates[indices[-1]].date()), 'baseline': baseline, 'scores': rows})
    print(f'{progress} inner selection COMPLETE', flush=True)
    return choose(rows), rows


def fit_symbol(pack, specs, config, out):
    bundle_path = out/f'{pack.symbol}_models.joblib'
    if bundle_path.exists():
        if sha256(bundle_path) != json.loads((out/f'{pack.symbol}_models_hash.json').read_text())['sha256']:
            raise ValueError('Worker bundle changed')
        return joblib.load(bundle_path)
    if not (out/f'{pack.symbol}_sanity.json').exists():
        raise ValueError('Prepare first-TRAIN diagnostics before workers')
    predictions, selections = [], []
    for fold, (training, validation) in enumerate(chronological_splits(np.arange(len(pack)), config, inner=False)):
        done = out/f'{pack.symbol}_outer{fold}_done.json'
        if done.exists():
            record = json.loads(done.read_text(encoding='utf-8'))
        else:
            selected, _ = select(pack, training, specs, config, out/f'{pack.symbol}_outer{fold}_search.json', f'{pack.symbol} outer{fold}')
            block = fit_block(pack, training, validation, specs, config, out/f'{pack.symbol}_outer{fold}_block.json', f'{pack.symbol} OUTER{fold}')
            values = {name: np.array([p['probability_odd'] for p in row['predictions']]) for name, row in block.items()}
            values.update({f'{name}_seed_{seed}': np.array([p['members'][j] for p in row['predictions']])
                for name, row in block.items() for j, seed in enumerate(config['seeds'])})
            values.update(majority_train=np.full(len(validation), pack.y[training].mean()),
                          previous_integer_parity=pack.previous[validation], always_even=np.zeros(len(validation)))
            rows = [{'symbol': pack.symbol, 'fold': fold, 'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                'workflow': name, 'probability_odd': float(p)} for name, v in values.items() for i, p in zip(validation, v, strict=True)]
            record = {'predictions': rows, 'training_predictions': {k: v['training_predictions'] for k, v in block.items()},
                'selection': {'fold': fold, 'selected': selected, 'training_end': str(pack.target_dates[training[-1]].date()),
                    'valid_start': str(pack.target_dates[validation[0]].date()), 'valid_end': str(pack.target_dates[validation[-1]].date()),
                    'workflows': {k: v['fit'] for k, v in block.items()}}}
            checkpoint(done, record)
        predictions.extend(record['predictions']); selections.append(record['selection'])
        print(f'COMPLETE {pack.symbol} outer{fold}; outer scores deferred', flush=True)
    selected, scores = select(pack, np.arange(len(pack)), specs, config, out/f'{pack.symbol}_final_search.json', f'{pack.symbol} final')
    models = {}
    for spec in specs:
        path = out/f'{pack.symbol}_final_{spec["id"]}.joblib'; hashed = path.with_suffix('.sha256.json')
        if path.exists():
            if sha256(path) != json.loads(hashed.read_text())['sha256']:
                raise ValueError('Final model changed')
            model = joblib.load(path)
        else:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always'); model = fit_candidate(pack, np.arange(len(pack)), spec, config)
            model.diagnostics['warnings'] = [f'{w.category.__name__}: {w.message}' for w in caught]
            joblib.dump(model, path, compress=3); checkpoint(hashed, {'sha256': sha256(path)})
        if model.spec != spec or model.diagnostics['fit_key'] != fit_key(pack, np.arange(len(pack)), spec, config):
            raise ValueError('Final model prefix changed')
        models[spec['id']] = model
        print(f'{pack.symbol} FINAL {spec["id"]} complete', flush=True)
    payload = {'predictions': predictions, 'outer_selections': selections, 'final_candidate': selected, 'models': models,
        'final_inner_scores': [{k: v for k, v in r.items() if k not in ('fits', 'inner_predictions')} for r in scores]}
    joblib.dump(payload, bundle_path, compress=3); checkpoint(out/f'{pack.symbol}_models_hash.json', {'sha256': sha256(bundle_path)})
    print(f'WORKER COMPLETE {pack.symbol}; scores still deferred', flush=True)
    return payload


def context(config_path, output, resume):
    config = load_config(config_path); out = Path(output or ROOT/config['output'])
    registry = {'config': config, 'source_hashes': source_hashes(config), 'candidates': candidates(config),
        'environment': {**environment(), 'pyarrow': pyarrow.__version__}, 'reference_evidence': reference_evidence(config),
        'source_readme_sha256': sha256(config['data_audit']['source_readme'])}
    if out.exists():
        if not resume:
            raise FileExistsError('Refusing to overwrite an experiment')
        saved = json.loads((out/'registration.json').read_text(encoding='utf-8'))
        if any(saved[k] != v for k, v in registry.items()):
            raise ValueError('Resume requires identical sources/config/environment/reference lineage')
        if (out/'verification.json').exists():
            raise FileExistsError('Completed experiment cannot be overwritten')
    else:
        if resume:
            raise FileNotFoundError('No registered experiment')
        out.mkdir(parents=True, exist_ok=False)
        checkpoint(out/'registration.json', {**registry, 'created_at_utc': datetime.now(timezone.utc).isoformat(),
            'outer_scores_used_as_feedback': False, 'research_metadata_frozen_before_training': True,
            'development_reused': True, 'independent_confirmation_claimed': False})
    daily, cleaning = load_daily(config); frames, minute_audit = load_minutes(config, daily)
    packs, catalog, coverage = build_packs(daily, config, cleaning['session_dates'], frames)
    return config, out, registry, packs, catalog, {'daily': cleaning, 'minute': minute_audit, 'coverage': coverage}


def run(config_path=CONFIG_PATH, output=None, resume=False, prepare_only=False, worker=None):
    from .audit import finish, verify
    c, out, registry, packs, catalog, cleaning = context(config_path, output, resume); specs = candidates(c)
    with threadpool_limits(limits=c['training']['cpu_threads']):
        if worker is None:
            checkpoint(out/'cleaning_report.json', cleaning)
            pd.DataFrame(catalog).to_csv(out/'feature_dictionary.csv', index=False)
            if not (out/'old_history_audit.json').exists():
                checkpoint(out/'old_history_audit.json', audit_inputs(c))
            for symbol in c['symbols']:
                path = out/f'{symbol}_sanity.json'; pack = packs['recent'][symbol]
                first, _ = next(chronological_splits(np.arange(len(pack)), c, inner=False))
                if not path.exists():
                    checkpoint(path, gradient_check(pack, first, specs, c))
        if prepare_only:
            return {'status': 'PREPARED'}
        for symbol in [worker] if worker else c['symbols']:
            pack = packs['recent'][symbol]; path = out/f'{symbol}_negative_control.json'
            first, _ = next(chronological_splits(np.arange(len(pack)), c, inner=False))
            if not path.exists():
                checkpoint(path, negative_control(pack, first, specs[0], c))
            fit_symbol(pack, specs, c, out)
    if worker:
        return {'status': 'WORKER_COMPLETE'}
    reports = {s: fit_symbol(packs['recent'][s], specs, c, out) for s in c['symbols']}
    finish(reports, packs, catalog, c, out, registry)
    return verify(out, packs, c)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(CONFIG_PATH)); parser.add_argument('--output')
    parser.add_argument('--resume', action='store_true'); parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--worker', choices=['ADVANC', 'KBANK'])
    args = parser.parse_args(); print(run(args.config, args.output, args.resume, args.prepare_only, args.worker), flush=True)


if __name__ == '__main__':
    main()
