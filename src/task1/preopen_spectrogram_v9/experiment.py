"""Frozen four-candidate fusion study; same-prefix dependencies, no outer feedback."""
from __future__ import annotations

import argparse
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
from ..preopen_spectrogram_v2.experiment import checkpoint, environment as parent_environment
from ..preopen_spectrogram_v4.experiment import choose, eligibility
from ..preopen_spectrogram_v8.data import build_packs, load_minutes
from ..preopen_spectrogram_v8.experiment import candidates as parent_candidates
from ..preopen_spectrogram_v8.experiment import load_config as parent_config, source_hashes as parent_hashes
from ..preopen_v3.evaluate import metrics
from .diagnostics import gradient_check, negative_control, score
from .training import fit_group, fit_key, group_members

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name('config.json')


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding='utf-8'))
    config = parent_config(ROOT/overrides['base_config'])
    config.update(overrides); config['config_path'] = str(Path(path).resolve())
    if (config['candidate_ids'] != ['daily_control', 'prior_m1', 'late_mean', 'dual_image_fusion']
            or config['late_weights'] != [.5, .5] or config['threshold'] != .5
            or config['target_definition'] != 'floor(raw_official_close_in_baht) % 2'
            or config['deadline_exclusive'] != '08:30:00' or config['sealed_start'] != '2026-06-12'):
        raise ValueError('Unregistered fusion or changed evaluation contract')
    return config


def candidates(config):
    daily, minute = parent_candidates(config)[:2]
    late = {'id': 'late_mean', 'weights': config['late_weights'], 'dependency_specs': [daily, minute]}
    dual = {'id': 'dual_image_fusion', 'model_kind': 'two_image_encoders_joint_linear_head',
        'daily_spec': daily, 'minute_spec': minute, 'columns': {'daily': daily['columns'], 'minute': minute['columns']},
        **{k: daily[k] for k in ['loss_kind', 'gamma', 'beta', 'frequency_gate', 'weight_decay', 'dropout']}}
    return [daily, minute, late, dual]


def source_hashes(config):
    hashes = parent_hashes(parent_config(ROOT/config['base_config']))
    paths = [*Path(__file__).parent.glob('*.py'), Path(config['config_path']),
        Path(__file__).with_name('METHOD_TH.md'), Path(__file__).with_name('RELATED_WORK_TH.md'),
        Path(__file__).with_name('references.bib'), *(ROOT/'tests/task1/preopen_spectrogram_v9').glob('test_*.py')]
    hashes.update({p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths})
    return hashes


def reference_evidence(config):
    """Validate prior artifact/source identity only. Do not inspect old scores here."""
    path = ROOT/config['reference_run']
    registry = json.loads((path/'registration.json').read_text(encoding='utf-8'))
    verified = json.loads((path/'verification.json').read_text(encoding='utf-8'))
    if verified['status'] != 'PASS_WITH_VERIFIER_ERRATUM' or any(sha256(ROOT/k) != v for k, v in registry['source_hashes'].items()):
        raise ValueError('Frozen V8 sources or evidence are no longer valid')
    erratum = json.loads((path/'verification_erratum.json').read_text(encoding='utf-8'))
    if (sha256(path/'verification_erratum.json') != verified['erratum_sha256']
            or any(sha256(path/k) != v for k, v in erratum['frozen_artifacts'].items())
            or any(sha256(ROOT/k) != v for k, v in erratum['verifier_sources'].items())):
        raise ValueError('V8 erratum lineage changed')
    for key in ['target_definition', 'deadline_exclusive', 'sealed_start']:
        if registry['config'][key] != config[key]:
            raise ValueError('Reference contract differs')
    return {'registration_sha256': sha256(path/'registration.json'), 'predictions_sha256': sha256(path/'predictions.csv'),
        'verification_sha256': sha256(path/'verification.json'), 'scores_inspected_for_fitting': False}


def fit_block(pack, training, validation, specs, config):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always'); models = fit_group(pack, training, specs, config)
    train_values = group_members(models, pack, training, config)
    valid_values = group_members(models, pack, validation, config)
    rows = {}
    for spec in specs:
        name = spec['id']; model = models[name]
        rows[name] = {'fit': {**model.diagnostics,
                'warnings': [f'{w.category.__name__}: {w.message}' for w in caught],
                'valid_start': str(pack.target_dates[validation[0]].date()), 'valid_end': str(pack.target_dates[validation[-1]].date()),
                'training_score': score(pack.y[training], train_values[name].mean(0), config['threshold'])},
            'training_predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]), 'probability_odd': float(p)}
                for i, p in zip(training, train_values[name].mean(0), strict=True)],
            'predictions': [{'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                'probability_odd': float(p), 'members': valid_values[name][:, j].tolist()}
                for j, (i, p) in enumerate(zip(validation, valid_values[name].mean(0), strict=True))]}
    return rows


def select(pack, indices, specs, config, path, progress):
    splits = list(chronological_splits(indices, config, inner=True)); valid = np.concatenate([v for _, v in splits])
    baseline = metrics(pack.y[valid], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in splits]), config['threshold'])
    blocks = []
    for fold, (training, validation) in enumerate(splits):
        block_path = path.with_name(path.stem+f'_inner{fold}.json')
        if block_path.exists():
            block = json.loads(block_path.read_text(encoding='utf-8'))
        else:
            block = fit_block(pack, training, validation, specs, config); checkpoint(block_path, block)
            print(f'{progress} INNER{fold} fitted all registered candidates', flush=True)
        if set(block) != {s['id'] for s in specs}:
            raise ValueError('Cached inner candidates differ')
        for spec in specs:
            row = block[spec['id']]
            if (row['fit']['fit_key'] != fit_key(pack, training, spec, config)
                    or [p['target_date'] for p in row['predictions']] != list(pack.target_dates[validation].strftime('%Y-%m-%d'))):
                raise ValueError('Cached inner training prefix or validation dates differ')
        blocks.append(block)
    rows = []
    for order, spec in enumerate(specs):
        predictions = [p for b in blocks for p in b[spec['id']]['predictions']]
        result = metrics([p['target'] for p in predictions], [p['probability_odd'] for p in predictions], config['threshold'])
        rows.append({'candidate': spec, 'order': order, **result, 'eligibility': eligibility(result, baseline['accuracy'], config),
            'inner_predictions': predictions, 'fits': [b[spec['id']]['fit'] for b in blocks]})
        print(f'{progress} {spec["id"]}: inner={result["accuracy"]:.4f} eligible={rows[-1]["eligibility"]["eligible"]}', flush=True)
    checkpoint(path, {'training_end': str(pack.target_dates[indices[-1]].date()), 'baseline': baseline, 'scores': rows})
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
            block = fit_block(pack, training, validation, specs, config)
            baseline = {'majority_train': np.full(len(validation), pack.y[training].mean()),
                'previous_integer_parity': pack.previous[validation], 'always_even': np.zeros(len(validation))}
            values = {name: np.array([p['probability_odd'] for p in r['predictions']]) for name, r in block.items()}
            values.update({f'{name}_seed_{seed}': np.array([p['members'][j] for p in r['predictions']])
                for name, r in block.items() for j, seed in enumerate(config['seeds'])}); values.update(baseline)
            rows = [{'symbol': pack.symbol, 'fold': fold, 'target_date': str(pack.target_dates[i].date()),
                'target': int(pack.y[i]), 'workflow': name, 'probability_odd': float(p)}
                for name, v in values.items() for i, p in zip(validation, v, strict=True)]
            record = {'predictions': rows, 'training_predictions': {name: b['training_predictions'] for name, b in block.items()},
                'selection': {'fold': fold, 'selected': selected, 'training_end': str(pack.target_dates[training[-1]].date()),
                    'valid_start': str(pack.target_dates[validation[0]].date()), 'valid_end': str(pack.target_dates[validation[-1]].date()),
                    'workflows': {name: b['fit'] for name, b in block.items()}}}
            checkpoint(done, record)
        predictions.extend(record['predictions']); selections.append(record['selection'])
        print(f'COMPLETE {pack.symbol} outer{fold}; outer scores deferred', flush=True)
    selected, scores = select(pack, np.arange(len(pack)), specs, config, out/f'{pack.symbol}_final_search.json', f'{pack.symbol} final')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always'); models = fit_group(pack, np.arange(len(pack)), specs, config)
    payload = {'predictions': predictions, 'outer_selections': selections, 'final_candidate': selected, 'models': models,
        'final_fit_warnings': [f'{w.category.__name__}: {w.message}' for w in caught],
        'final_inner_scores': [{k: v for k, v in r.items() if k not in ('fits', 'inner_predictions')} for r in scores]}
    joblib.dump(payload, bundle_path, compress=3); checkpoint(out/f'{pack.symbol}_models_hash.json', {'sha256': sha256(bundle_path)})
    print(f'WORKER COMPLETE {pack.symbol}; scores still deferred', flush=True)
    return payload


def context(config_path, output, resume):
    config = load_config(config_path); out = Path(output or ROOT/config['output'])
    registry = {'config': config, 'source_hashes': source_hashes(config), 'candidates': candidates(config),
        'environment': {**parent_environment(), 'pyarrow': pyarrow.__version__}, 'reference_evidence': reference_evidence(config)}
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
    c, out, registry, packs, catalog, cleaning = context(config_path, output, resume)
    specs = candidates(c)
    with threadpool_limits(limits=c['training']['cpu_threads']):
        if worker is None:
            checkpoint(out/'cleaning_report.json', cleaning); pd.DataFrame(catalog).to_csv(out/'feature_dictionary.csv', index=False)
            for symbol in c['symbols']:
                path = out/f'{symbol}_sanity.json'; pack = packs['recent'][symbol]
                first, _ = next(chronological_splits(np.arange(len(pack)), c, inner=False))
                if not path.exists():
                    checkpoint(path, gradient_check(pack, first, specs[-1], c))
        if prepare_only:
            return {'status': 'PREPARED'}
        targets = [worker] if worker else c['symbols']
        for symbol in targets:
            path = out/f'{symbol}_negative_control.json'; pack = packs['recent'][symbol]
            first, _ = next(chronological_splits(np.arange(len(pack)), c, inner=False))
            if not path.exists():
                checkpoint(path, negative_control(pack, first, specs[-1], c))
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
