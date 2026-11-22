"""Frozen prior-minute ablation; reuse V4 training, selection and checkpoints."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram.features import load_daily
from ..preopen_spectrogram_v2.experiment import checkpoint, environment
from ..preopen_spectrogram_v4.diagnostics import run_checks
from ..preopen_spectrogram_v4.experiment import candidates as old_candidates
from ..preopen_spectrogram_v4.experiment import fit_symbol, load_config as old_config
from .features import MINUTE_COLUMNS, build_packs, friend_inventory, load_minutes

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name('config.json')


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding='utf-8'))
    config = old_config(ROOT/overrides['base_config'])
    config['daily10'] = config['feature_profiles']['price10']
    config.update(overrides)
    config['config_path'] = str(Path(path).resolve())
    config['minute_path'] = str((ROOT/config['minute_path']).resolve())
    if (config['history_start'] != '2021-01-04' or config['candidate_profiles'] != ['daily10', 'hybrid10', 'hybrid12']
            or len(config['daily_core']) != 6 or not set(config['daily_core']).issubset(config['daily10'])
            or config['minute_start'] != '10:00:00' or config['minute_end'] != '15:45:00'
            or config['late_minutes'] != 60 or config['minimum_minute_rows'] != 2):
        raise ValueError('Unregistered feature/cadence protocol')
    return config


def candidates(config):
    template = old_candidates(config)[-1]
    profiles = {'daily10': config['daily10'],
                'hybrid10': config['daily_core']+MINUTE_COLUMNS[:4],
                'hybrid12': config['daily_core']+MINUTE_COLUMNS}
    return [{**template, 'id': name, 'history': 'recent', 'profile': name, 'columns': profiles[name]}
            for name in config['candidate_profiles']]


def source_hashes(config):
    paths = [ROOT/'requirements.txt', ROOT/'src/task1/requirements_task1.txt', ROOT/'src/task1/target.py']
    for directory in ('preopen_v3', 'preopen_cnn', 'preopen_cnn_v2', 'preopen_spectrogram',
                      'preopen_spectrogram_v2', 'preopen_spectrogram_v3', 'preopen_spectrogram_v4',
                      'preopen_spectrogram_v5'):
        paths.extend((ROOT/'src/task1'/directory).glob('*.py'))
        paths.extend((ROOT/'src/task1'/directory).glob('*.json'))
    paths.extend((ROOT/'tests/task1/preopen_spectrogram_v5').glob('test_*.py'))
    paths.append(Path(config['config_path']))
    return {p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in sorted(set(paths))}


def context(config_path, output, resume):
    config = load_config(config_path)
    out = Path(output or ROOT/config['output'])
    registry = {'config': config, 'source_hashes': source_hashes(config),
                'environment': environment(), 'candidates': candidates(config)}
    if out.exists():
        if not resume:
            raise FileExistsError('Refusing to overwrite an experiment')
        saved = json.loads((out/'registration.json').read_text(encoding='utf-8'))
        if any(saved[k] != value for k, value in registry.items()):
            raise ValueError('Resume requires identical source/config/environment')
        if (out/'verification.json').exists():
            raise FileExistsError('Completed run cannot be overwritten')
    else:
        if resume:
            raise FileNotFoundError('No registered experiment')
        out.mkdir(parents=True, exist_ok=False)
        checkpoint(out/'registration.json', {**registry, 'created_at_utc': datetime.now(timezone.utc).isoformat(),
                   'outer_scores_used_as_feedback': False, 'friend_packages_admitted': False})
    local = {**config, 'histories': {'recent': config['history_start']}}
    daily, daily_audit = load_daily(local)
    minutes, minute_audit = load_minutes(config, daily)
    packs, _, catalog = build_packs(daily, config, daily_audit['session_dates'], minutes)
    return config, out, registry, packs, catalog, {'daily': daily_audit, 'minute': minute_audit}


def prepare(config, out, packs, catalog, cleaning):
    checkpoint(out/'cleaning_report.json', cleaning)
    checkpoint(out/'friend_intake.json', friend_inventory(config))
    pd.DataFrame(catalog).to_csv(out/'feature_dictionary.csv', index=False)
    quality = {}
    for symbol, pack in packs['recent'].items():
        # No row dropping for missing minutes, especially on evaluation dates.
        quality[symbol] = {'eligible_daily_examples': len(pack), 'first_target': str(pack.target_dates[0].date()),
                           'last_target': str(pack.target_dates[-1].date()),
                           'missing_feature_rows': {n: int(pack.frame[n].isna().sum()) for n in MINUTE_COLUMNS}}
        train, _ = next(chronological_splits(range(len(pack)), config, inner=False))
        sanity = out/f'{symbol}_sanity.json'
        if not sanity.exists():
            checkpoint(sanity, run_checks(pack, train, candidates(config), config))
    checkpoint(out/'feature_quality.json', quality)


def run(config_path=CONFIG_PATH, output=None, resume=False, prepare_only=False, worker=None):
    from .audit import finish, verify
    c, out, registry, packs, catalog, cleaning = context(config_path, output, resume)
    with threadpool_limits(limits=c['training']['cpu_threads']):
        if worker is None:
            prepare(c, out, packs, catalog, cleaning)
        if prepare_only:
            return {'status': 'PREPARED'}
        if worker:
            fit_symbol(packs['recent'][worker], candidates(c), c, out)
            return {'status': 'WORKER_COMPLETE'}
        reports = {s: fit_symbol(packs['recent'][s], candidates(c), c, out) for s in c['symbols']}
    finish(reports, packs, catalog, c, out, registry)
    return verify(out, packs, c)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(CONFIG_PATH))
    parser.add_argument('--output')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--worker', choices=['ADVANC', 'KBANK'])
    args = parser.parse_args()
    print(run(args.config, args.output, args.resume, args.prepare_only, args.worker), flush=True)


if __name__ == '__main__':
    main()
