"""Versioned CLI for Task 1 V3 pooled parity-flip research."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import pandas as pd
import sklearn
import yaml

from ..minute_research.data import sha256, write_json
from .data import prepare
from .features import build, catalog
from .report import build as build_report
from .validation import run as run_validation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='configs/task1_pooled_flip_v3.yaml')
    parser.add_argument('--stage', choices=['prepare', 'train', 'report'], required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    if config['sealed_start'] != '2026-06-12' or config['cutoff'] != '15:45' or config['threshold'] != .5:
        raise ValueError('V3 primary protocol boundary/cutoff/threshold is locked')
    dataset, output = root / config['dataset_output'], root / config['run_output']
    if args.stage == 'prepare':
        bars, daily, manifest = prepare(config, root)
        features = build(bars, daily, config)
        features.to_parquet(dataset / 'features.parquet', index=False)
        catalog().to_csv(dataset / 'feature_catalog.csv', index=False)
        manifest['outputs']['features.parquet'] = sha256(dataset / 'features.parquet')
        manifest['config_sha256'] = sha256(config_path)
        manifest['feature_rows'] = len(features)
        write_json(dataset / 'manifest.json', manifest)
        print(features.groupby('symbol').trade_date.agg(['count', 'min', 'max']).to_string(), flush=True)
    elif args.stage == 'train':
        manifest = json.loads((dataset / 'manifest.json').read_text(encoding='utf-8'))
        if manifest['config_sha256'] != sha256(config_path) or manifest['outputs']['features.parquet'] != sha256(dataset / 'features.parquet'):
            raise ValueError('Prepared data/config integrity failure')
        features = pd.read_parquet(dataset / 'features.parquet')
        if (features.trade_date >= pd.Timestamp(config['sealed_start'])).any():
            raise ValueError('Sealed feature rows rejected')
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / 'frozen_config.json', config)
        write_json(output / 'run_manifest.json', {'python': platform.python_version(), 'sklearn': sklearn.__version__,
            'config_sha256': sha256(config_path), 'dataset_manifest_sha256': sha256(dataset / 'manifest.json'),
            'source_sha256': {path.name: sha256(path) for path in Path(__file__).parent.glob('*.py')},
            'sealed_test_scored': False})
        run_validation(features, config, root, output)
    else:
        if not (output / 'training_complete.json').exists():
            raise ValueError('Training is incomplete')
        if json.loads((output / 'frozen_config.json').read_text(encoding='utf-8')) != config:
            raise ValueError('Report config differs from frozen training config')
        build_report(root, output, dataset, config)


if __name__ == '__main__':
    main()
