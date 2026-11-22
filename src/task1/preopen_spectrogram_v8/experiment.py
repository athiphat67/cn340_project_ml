"""Three preregistered candidates; nested chronology, checkpointed stock workers."""
from __future__ import annotations

import argparse
import json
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
from ..preopen_spectrogram.features import load_daily
from ..preopen_spectrogram_v2.experiment import checkpoint, environment
from ..preopen_spectrogram_v4.experiment import choose, eligibility
from ..preopen_spectrogram_v7.experiment import candidates as parent_candidates
from ..preopen_spectrogram_v7.experiment import load_config as parent_config, source_hashes as parent_hashes
from ..preopen_v3.evaluate import metrics
from .data import build_packs, clock_slots, load_minutes
from .training import fit_candidate, predict_members, predict_probability, sanity_check

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name('config.json')


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding='utf-8'))
    config = parent_config(ROOT/overrides['base_config'])
    config['daily_template'] = parent_candidates(config)[-1]
    config.pop('registered_variants')
    config.update(overrides)
    config['config_path'] = str(Path(path).resolve())
    if (config['candidate_ids'] != ['daily_control', 'prior_m1', 'prior_m1_m5']
            or config['minute_data_admitted'] is not True
            or config['timezone_status'] != 'USER_APPROVED_PROVISIONAL_ASIA_BANGKOK_NOT_INDEPENDENTLY_VERIFIED'
            or config['minute_signals'] != ['log_return_bps', 'log_range_bps', 'position_mod2_sin', 'position_mod2_cos']):
        raise ValueError('Unregistered minute research contract')
    return config


def candidates(config):
    template = config['daily_template']
    control = {**template, 'id': 'daily_control'}
    common = {**template, 'model_kind': 'masked_minute', 'columns': config['minute_signals'],
              'profile': 'prior_session_intraday', 'normalization': 'valid_support_standard'}
    scales = [{**s, 'slots': len(clock_slots(config, s))} for s in config['minute_scales']]
    return [control, {**common, 'id': 'prior_m1', 'minute_scales': scales[:1]},
            {**common, 'id': 'prior_m1_m5', 'minute_scales': scales}]


def source_hashes(config):
    hashes = parent_hashes(config)
    paths = [*Path(__file__).parent.glob('*.py'), Path(config['config_path']),
             Path(__file__).with_name('METHOD_TH.md'), ROOT/config['base_config'],
             *(ROOT/'tests/task1/preopen_spectrogram_v8').glob('test_*.py')]
    hashes.update({p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths})
    return hashes


def select(pack, indices, specs, config, path, progress):
    splits = list(chronological_splits(indices, config, inner=True))
    valid = np.concatenate([v for _, v in splits])
    baseline = metrics(pack.y[valid], np.concatenate([np.full(len(v), pack.y[t].mean()) for t, v in splits]), config['threshold'])
    end = str(pack.target_dates[indices[-1]].date())
    rows = []
    if path.exists():
        saved = json.loads(path.read_text(encoding='utf-8'))
        if saved['training_end'] != end or saved['baseline'] != baseline:
            raise ValueError('Cached training prefix differs')
        rows = saved['scores']
        if len(rows) > len(specs) or any(r['candidate'] != specs[i] or r['order'] != i for i, r in enumerate(rows)):
            raise ValueError('Cached candidate order differs')
    for order, spec in enumerate(specs):
        if order < len(rows):
            continue
        start = time.monotonic(); predictions, fits = [], []
        for train, val in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                fitted = fit_candidate(pack, train, spec, config)
            probability = predict_probability(fitted, pack, val, config)
            predictions.extend({'target_date': str(pack.target_dates[i].date()), 'target': int(pack.y[i]),
                                'probability_odd': float(p)} for i, p in zip(val, probability, strict=True))
            fits.append({**fitted.diagnostics, 'valid_start': str(pack.target_dates[val[0]].date()),
                         'valid_end': str(pack.target_dates[val[-1]].date()),
                         'warnings': [f'{w.category.__name__}: {w.message}' for w in caught]})
        score = metrics([p['target'] for p in predictions], [p['probability_odd'] for p in predictions], config['threshold'])
        rows.append({'candidate': spec, 'order': order, 'inner_predictions': predictions, 'fits': fits,
                     **score, 'eligibility': eligibility(score, baseline['accuracy'], config)})
        checkpoint(path, {'training_end': end, 'baseline': baseline, 'scores': rows})
        print(f'{progress} {spec["id"]}: inner={score["accuracy"]:.4f} eligible={rows[-1]["eligibility"]["eligible"]} {time.monotonic()-start:.1f}s', flush=True)
    return choose(rows), rows


def fit_symbol(pack, specs, config, out):
    bundle_path = out/f'{pack.symbol}_models.joblib'
    if bundle_path.exists():
        evidence = json.loads((out/f'{pack.symbol}_models_hash.json').read_text(encoding='utf-8'))
        if sha256(bundle_path) != evidence['sha256']:
            raise ValueError('Worker bundle changed')
        return joblib.load(bundle_path)
    if not (out/f'{pack.symbol}_sanity.json').exists():
        raise ValueError('Prepare TRAIN diagnostics before workers')
    predictions, selections = [], []
    for fold, (train, valid) in enumerate(chronological_splits(np.arange(len(pack)), config, inner=False)):
        done = out/f'{pack.symbol}_outer{fold}_done.json'
        if done.exists():
            record = json.loads(done.read_text(encoding='utf-8'))
            predictions.extend(record['predictions']); selections.append(record['selection'])
            continue
        selected, _ = select(pack, train, specs, config, out/f'{pack.symbol}_outer{fold}_search.json', f'{pack.symbol} outer{fold}')
        probabilities, details = {}, {}
        for spec in specs:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                model = fit_candidate(pack, train, spec, config)
            members = predict_members(model, pack, valid, config)
            probabilities[spec['id']] = members.mean(0)
            probabilities.update({f'{spec["id"]}_seed_{seed}': members[i] for i, seed in enumerate(config['seeds'])})
            details[spec['id']] = {'candidate': spec, **model.diagnostics,
                                  'warnings': [f'{w.category.__name__}: {w.message}' for w in caught]}
        probabilities['majority_train'] = np.full(len(valid), pack.y[train].mean())
        probabilities['previous_integer_parity'] = pack.previous[valid]
        probabilities['always_even'] = np.zeros(len(valid))
        block = [{'symbol': pack.symbol, 'fold': fold, 'target_date': str(pack.target_dates[i].date()),
                  'target': int(pack.y[i]), 'workflow': name, 'probability_odd': float(p)}
                 for name, values in probabilities.items() for i, p in zip(valid, values, strict=True)]
        selection = {'fold': fold, 'selected': selected, 'training_end': str(pack.target_dates[train[-1]].date()),
                     'valid_start': str(pack.target_dates[valid[0]].date()), 'valid_end': str(pack.target_dates[valid[-1]].date()),
                     'workflows': details}
        checkpoint(done, {'predictions': block, 'selection': selection})
        predictions.extend(block); selections.append(selection)
        print(f'COMPLETE {pack.symbol} outer{fold}; outer scores deferred', flush=True)
    selected, scores = select(pack, np.arange(len(pack)), specs, config, out/f'{pack.symbol}_final_search.json', f'{pack.symbol} final')
    models = {}
    for spec in specs:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            models[spec['id']] = fit_candidate(pack, np.arange(len(pack)), spec, config)
        models[spec['id']].diagnostics['warnings'] = [f'{w.category.__name__}: {w.message}' for w in caught]
    payload = {'predictions': predictions, 'outer_selections': selections, 'final_candidate': selected, 'models': models,
               'final_inner_scores': [{k: v for k, v in r.items() if k not in ('fits', 'inner_predictions')} for r in scores]}
    joblib.dump(payload, bundle_path, compress=3)
    checkpoint(out/f'{pack.symbol}_models_hash.json', {'sha256': sha256(bundle_path)})
    print(f'WORKER COMPLETE {pack.symbol}; scores still deferred', flush=True)
    return payload


def context(config_path, output, resume):
    config = load_config(config_path); out = Path(output or ROOT/config['output'])
    registry = {'config': config, 'source_hashes': source_hashes(config), 'environment': environment(), 'candidates': candidates(config)}
    if out.exists():
        if not resume:
            raise FileExistsError('Refusing to overwrite experiment')
        saved = json.loads((out/'registration.json').read_text(encoding='utf-8'))
        if any(saved[k] != value for k, value in registry.items()):
            raise ValueError('Resume requires identical source/config/environment')
        if (out/'verification.json').exists():
            raise FileExistsError('Completed experiment cannot be overwritten')
    else:
        if resume:
            raise FileNotFoundError('No registered experiment')
        out.mkdir(parents=True, exist_ok=False)
        checkpoint(out/'registration.json', {**registry, 'created_at_utc': datetime.now(timezone.utc).isoformat(),
                   'outer_scores_used_as_feedback': False, 'research_metadata_frozen_before_training': True,
                   'timezone_status': config['timezone_status']})
    daily, cleaning = load_daily(config)
    frames, minute_audit = load_minutes(config, daily)
    packs, catalog, coverage = build_packs(daily, config, cleaning['session_dates'], frames)
    return config, out, registry, packs, catalog, {'daily': cleaning, 'minute': minute_audit, 'coverage': coverage}


def run(config_path=CONFIG_PATH, output=None, resume=False, prepare_only=False, worker=None):
    from .audit import finish, verify
    c, out, registry, packs, catalog, cleaning = context(config_path, output, resume)
    with threadpool_limits(limits=c['training']['cpu_threads']):
        if worker is None:
            checkpoint(out/'cleaning_report.json', cleaning)
            pd.DataFrame(catalog).to_csv(out/'feature_dictionary.csv', index=False)
            for symbol in c['symbols']:
                path = out/f'{symbol}_sanity.json'
                if not path.exists():
                    p = packs['recent'][symbol]
                    train, _ = next(chronological_splits(np.arange(len(p)), c, inner=False))
                    checkpoint(path, sanity_check(p, train, candidates(c), c))
        if prepare_only:
            return {'status': 'PREPARED'}
        if worker is not None:
            fit_symbol(packs['recent'][worker], candidates(c), c, out)
            return {'status': 'WORKER_COMPLETE'}
        reports = {s: fit_symbol(packs['recent'][s], candidates(c), c, out) for s in c['symbols']}
    finish(reports, packs, catalog, c, out, registry)
    return verify(out, packs, c)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(CONFIG_PATH)); parser.add_argument('--output')
    parser.add_argument('--resume', action='store_true'); parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--worker', choices=['ADVANC', 'KBANK'])
    args = parser.parse_args()
    print(run(args.config, args.output, args.resume, args.prepare_only, args.worker), flush=True)


if __name__ == '__main__':
    main()
