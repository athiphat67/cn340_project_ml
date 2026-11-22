"""Reproduce dataset, controlled nested training and paired report from the CLI."""
from __future__ import annotations

import argparse
import platform
from pathlib import Path

import pandas as pd
import sklearn
import yaml

from .data import build_dataset, sha256, write_json
from .features import build_features, feature_catalog
from .report import build_report
from .validation import run_validation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='configs/task1_minute_research.yaml')
    parser.add_argument('--stage', choices=['prepare', 'train', 'report'], required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    output = root / config['run_output']
    dataset = root / config['dataset_output']
    if config['sealed_start'] != '2026-06-12' or config['threshold'] != .5:
        raise ValueError('Approved sealed boundary and threshold are locked for this protocol')
    if args.stage == 'prepare':
        bars, daily, manifest = build_dataset(config, root)
        features = build_features(bars, daily, config)
        manifest['feature_outputs'] = {}
        quality = []
        for arm, frame in features.items():
            name = f'features_{arm}.parquet'
            frame.to_parquet(dataset / name, index=False)
            manifest['feature_outputs'][name] = {'rows': len(frame), 'sha256': sha256(dataset / name)}
            for symbol, sub in frame.groupby('symbol'):
                quality.append({'arm': arm, 'symbol': symbol, 'days': len(sub), 'start': sub.trade_date.min(), 'end': sub.trade_date.max(),
                                'missing_cutoff_days': int(sub.cutoff_parity.isna().sum()),
                                'staleness_median': sub.staleness_minutes.median(), 'staleness_max': sub.staleness_minutes.max(),
                                'coverage_30_median': sub.coverage_30.median() if arm == 'D1' else None})
        feature_catalog().to_csv(dataset / 'feature_catalog.csv', index=False)
        pd.DataFrame(quality).to_csv(dataset / 'feature_quality.csv', index=False)
        manifest['config_sha256'] = sha256(config_path)
        write_json(dataset / 'manifest.json', manifest)
        print(pd.DataFrame(quality).to_string(index=False), flush=True)
    elif args.stage == 'train':
        import json
        manifest = json.loads((dataset / 'manifest.json').read_text(encoding='utf-8'))
        if manifest['config_sha256'] != sha256(config_path):
            raise ValueError('Frozen dataset config differs from requested experiment')
        features = {}
        for arm in config['arms']:
            name = f'features_{arm}.parquet'
            if sha256(dataset / name) != manifest['feature_outputs'][name]['sha256']:
                raise ValueError('Feature file integrity failure')
            frame = pd.read_parquet(dataset / name)
            if (frame.trade_date >= pd.Timestamp(config['sealed_start'])).any():
                raise ValueError('Sealed feature rows rejected')
            features[arm] = frame
        # Reserve output BEFORE expensive work; never overwrite previous experiment results.
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / 'frozen_config.json', config)
        source_dir = Path(__file__).parent
        write_json(output / 'run_manifest.json', {'python': platform.python_version(), 'sklearn': sklearn.__version__,
                   'config_sha256': sha256(config_path), 'dataset_manifest_sha256': sha256(dataset / 'manifest.json'),
                   'source_sha256': {p.name: sha256(p) for p in source_dir.glob('*.py')}, 'sealed_test_scored': False})
        run_validation(features, root, output, config)
    else:
        if not (output / 'training_complete.json').exists():
            raise ValueError('Training has not completed')
        import json
        if json.loads((output / 'frozen_config.json').read_text(encoding='utf-8')) != config:
            raise ValueError('Report config differs from frozen training config')
        build_report(output, config)


if __name__ == '__main__':
    main()
