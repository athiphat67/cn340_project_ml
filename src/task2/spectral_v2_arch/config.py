"""Bounded experiment settings and immutable evaluation contracts."""
from __future__ import annotations

import copy
from pathlib import Path

from v3_arch.config import load_config
from next_day_arch.target import configured_target


def default_config() -> dict:
    return load_config(Path(__file__).with_name('config_spectral_v2.yaml'))


def smoke_config(cfg: dict) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg['run_mode'] = 'smoke'
    cfg['comparison'].update(n_trials=1, fold_limit=1)
    cfg['training'].update(max_epochs=2, patience=1)
    cfg['ensemble']['seeds'] = [42]
    cfg['bootstrap']['iterations'] = 100
    for key in ('reports_dir','artifacts_dir'):
        cfg['outputs'][key] = str(Path(cfg['outputs'][key])/'smoke')
    cfg['outputs']['summary_path'] = str(Path(cfg['outputs']['reports_dir'])/'SMOKE_REPORT.md')
    return cfg


def validate_config(cfg: dict) -> None:
    configured_target(cfg)
    fixed = [('evaluation','threshold',.5),('comparison','n_folds',8),
             ('comparison','initial_fraction',.55),('comparison','outer_purge',1),
             ('comparison','inner_purge',1),('comparison','inner_valid_fraction',.15),
             ('training','focal_gamma',2.),('preprocessing','sample_weight_lambda',.01),
             ('preprocessing','std_floor',1e-12),('seed','value',42)]
    for section,key,value in fixed:
        actual = cfg['seed'] if section=='seed' else cfg[section][key]
        if actual != value:
            raise ValueError(f'confirmed {key} must remain {value}')
    if cfg['training']['scheduler'] != default_config()['training']['scheduler']:
        raise ValueError('the original training scheduler must remain unchanged')
    if cfg['training']['device'] not in {'cpu','cuda','auto'} or cfg['training']['inference_batch_size']<1:
        raise ValueError('invalid device or inference batch size')
    expected = default_config()['representation']
    if cfg['representation'] != expected:
        raise ValueError('representation bounds differ from the declared experiment')
    if cfg['comparison']['architectures'] != ['inception','xception']:
        raise ValueError('architecture comparison must contain inception and xception')
    if cfg['data']['symbols'] != ['KBANK','ADVANC']:
        raise ValueError('stock isolation requires the original two symbols')
    if cfg['run_mode'] not in {'full','smoke'}:
        raise ValueError('run_mode must be full or smoke')
    if cfg['comparison']['n_trials'] < 1 or cfg['training']['max_epochs'] < 1:
        raise ValueError('trial and epoch budgets must be positive')
    if not cfg['ensemble']['seeds'] or len(set(cfg['ensemble']['seeds'])) != len(cfg['ensemble']['seeds']):
        raise ValueError('seeds must be nonempty and unique')


def full_budget(cfg: dict) -> bool:
    return (cfg['run_mode']=='full' and cfg['comparison']['n_trials']==50
            and cfg['comparison']['fold_limit'] is None and cfg['training']['max_epochs']==40
            and cfg['training']['patience']==6 and cfg['ensemble']['seeds']==[42,43,44])
