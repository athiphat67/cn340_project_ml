"""Registered replay of chronological score orientation and stacking."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import platform
import sys
import joblib
import pandas as pd
import yaml
from src.task2.afternoon.audit import sha256
from src.task2.afternoon_v2.protocol import load_protocol
from src.task2.afternoon_v2.experiment import summarize
from src.task2.afternoon_spectrogram_v4.experiment import save
from src.task2.afternoon_spectrogram_v9.training import Fitted as ImportedM5
from src.task2.afternoon_peer_v15.model import Fitted as ImportedPeer
from .data import load_scores, checked
from .training import select, predict_scores
from .model import Fitted


def run(path):
    path = Path(path).resolve(); settings = yaml.safe_load(path.read_text())
    root = path.parent.parent
    tab = yaml.safe_load((path.parent/settings['base']).read_text())
    contract, base, _ = load_protocol(path.parent/tab['base'])
    out = root/settings['output_root']/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True, exist_ok=False)
    sources = {Path(m.__file__).resolve() for m in list(sys.modules.values())
               if getattr(m, '__file__', None) and str(Path(m.__file__).resolve()).startswith(str(root/'src'))
               and str(m.__file__).endswith('.py')}
    sources.update(Path(__file__).parent.glob('*.py'))
    hashes = {}
    for p in sorted(sources):
        rel = p.relative_to(root); dest = out/'source_snapshot'/rel
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(p.read_bytes())
        hashes[str(rel)] = sha256(p)
    config_hash = sha256(path); (out/'config_snapshot.yaml').write_bytes(path.read_bytes())
    save(out/'registration.json', dict(settings=settings, source_sha256=hashes, config_sha256=config_hash,
         python=platform.python_version(), registered_at_utc=datetime.now(timezone.utc).isoformat(),
         primary='Chronological second-inner-window selected head/grid; explicit NotUp fallback',
         meta_protocol='fit first existing 60-day inner window, select next 60, refit 120 before outer',
         status='REPEATED_DEVELOPMENT_PROVISIONAL_NOT_INDEPENDENT_TEST', test_accessed=False))
    fixed, primary = [], []
    # All six outer decisions frozen before any outer score table is opened here.
    selections, heads_all = {}, {}
    for symbol in contract.settings['symbols']:
        for key in ['fold1', 'fold2', 'fold3', 'final']:
            rows = load_scores(root, settings, symbol, key)
            decision, heads = select(rows, settings)
            selections[symbol, key], heads_all[symbol, key] = decision, heads
            save(out/f'{symbol}_{key}_selection.json', decision)
            rows.to_csv(out/f'{symbol}_{key}_inner_scores.csv', index=False)
    save(out/'selection_stage_complete.json', dict(completed_at_utc=datetime.now(timezone.utc).isoformat(),
                                                   outer_scores_loaded=False, selections=8))
    for symbol in contract.settings['symbols']:
        for number in [1, 2, 3]:
            key = f'fold{number}'; rows = load_scores(root, settings, symbol, key, outer=True)
            decision = selections[symbol, key]
            if pd.Timestamp(decision['selection_max_date']) >= rows.trade_date.min():
                raise ValueError('Selection saw outer date')
            for spec in settings['candidates']:
                choice = next(c for c in decision['candidates'] if c['id'] == spec['id'])
                p = predict_scores(rows, spec, heads_all[symbol, key][spec['id']])
                for (_, row), value in zip(rows.iterrows(), p):
                    record = dict(symbol=symbol, fold=number, candidate=spec['id'],
                                  trade_date=str(row.trade_date.date()), target_up=int(row.target_up),
                                  probability_up=float(value), threshold=choice['threshold'],
                                  predicted_up=int(value >= choice['threshold']))
                    fixed.append(record)
                    if spec['id'] == decision['selected']['id']:
                        primary.append({**record, 'selected_policy': decision['selected_policy']})
        base_bundles = {name:joblib.load(checked(root, settings, spec['source'], f'{symbol}_spectrogram_research.joblib'))
                        for name, spec in settings['backbones'].items()}
        bases = {name:base_bundles[name]['models'][spec['candidate']] for name, spec in settings['backbones'].items()}
        models = {s['id']:Fitted(bases, s['members'], heads_all[symbol, 'final'][s['id']]) for s in settings['candidates']}
        bundle = {**base_bundles['m5'], 'models':models, 'selection':selections[symbol, 'final'],
                  'settings':{**settings, 'candidate_ids':[s['id'] for s in settings['candidates']]},
                  'config_sha256':config_hash, 'selection_max_date':selections[symbol, 'final']['selection_max_date']}
        joblib.dump(bundle, out/f'{symbol}_spectrogram_research.joblib')
    fixed, primary = pd.DataFrame(fixed), pd.DataFrame(primary)
    fixed.to_csv(out/'fixed_predictions.csv', index=False); primary.to_csv(out/'development_predictions.csv', index=False)
    save(out/'results.json', dict(summary={s:summarize(g, base) for s,g in primary.groupby('symbol')},
            fixed_diagnostics={f'{s}_{c}':summarize(g,base) for (s,c),g in fixed.groupby(['symbol','candidate'])},
            test_accessed=False, actual_open_verified=False, live_ready=False))
    for p, digest in hashes.items():
        if sha256(root/p) != digest: raise ValueError('Source changed during run')
    if sha256(path) != config_hash: raise ValueError('Config changed during run')
    save(out/'checksums.json', {str(p.relative_to(out)):sha256(p) for p in out.rglob('*') if p.is_file()})
    print(str(out), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--config', required=True)
    run(parser.parse_args().config)
