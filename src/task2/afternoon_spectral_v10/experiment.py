"""Registered spectral readout comparison inspired by cRT and ROCKET."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import platform
from importlib.metadata import version
import joblib
import numpy as np
import pandas as pd
import torch
import yaml
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits
from src.task2.afternoon.audit import sha256
from src.task2.afternoon_v2.protocol import load_protocol
from src.task2.afternoon_v2.selection import choose_threshold, candidate_rank
from src.task2.afternoon_v2.experiment import summarize
from src.task2.afternoon_spectrogram_v4.experiment import prefix, save
from src.task2.afternoon_spectrogram_v4.data import load_packs, support_report
from .model import candidates
from .model import fit_models
from src.task2.afternoon_hybrid_v5.training import diagnostics
from src.task2.afternoon_spectrogram_v9.data import load_five
from src.task2.afternoon_hybrid_v5.experiment import load_inputs as load_old_inputs


def fit_all(packs, data, indices, specs, settings, out, key):
    print(f'FIT {key}: one CNN backbone and eight regularized heads', flush=True)
    models = fit_models(packs, data, indices, settings)
    save(out/f'{key}_fits.json', {k: v.evidence for k, v in models.items()})
    return models


def predict_all(models, packs, data, query):
    result = {k: m.predict(packs, data, query) for k, m in models.items()}
    for p in result.values():
        if not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
            raise ValueError('Invalid probabilities')
    return result


def select(packs, data, symbol, specs, settings, cutoff, out, key):
    past = prefix(data, symbol, cutoff)
    folds = list(TimeSeriesSplit(n_splits=settings['inner_splits'], test_size=settings['inner_sessions'], gap=1).split(past))
    rows, truth = [], []
    probabilities = {s['id']: [] for s in specs}
    for number, (_, v) in enumerate(folds, 1):
        query = past[v]
        training = prefix(data, symbol, data.trade_date.iloc[query[0]])
        models = fit_all(packs, data, training, specs, settings, out, f'{key}_inner{number}')
        result = predict_all(models, packs, data, query)
        truth.extend(data.target_up.iloc[query])
        for name, p in result.items():
            probabilities[name].extend(p)
            prior = models[name].evidence['train_prior_probability']
            for i, value in zip(query, p):
                rows.append(dict(candidate=name, inner_fold=number, trade_date=str(data.trade_date.iloc[i].date()),
                                 target_up=int(data.target_up.iloc[i]), probability_up=float(value), train_prior=prior))
    choices = []
    for spec in specs:
        name = spec['id']
        choice = choose_threshold(truth, probabilities[name], settings['thresholds'], [len(v) for _, v in folds], 0)
        choice.update(id=name, ranking=diagnostics(truth, probabilities[name]))
        choices.append(choice)
    selected = max([c for c in choices if c['id'] in settings['primary_candidates']], key=candidate_rank)
    result = dict(selected=selected, candidates=choices, selection_max_date=str(data.trade_date.iloc[past[-1]].date()),
                  selected_policy=selected['id'] if selected['inner_metrics']['delta_accuracy'] > 0 else 'always_not_up',
                  status='CANDIDATE_SELECTED' if selected['inner_metrics']['delta_accuracy'] > 0 else 'NO_CANDIDATE_BEATS_BASELINE')
    save(out/f'{key}_selection.json', result)
    pd.DataFrame(rows).to_csv(out/f'{key}_inner_predictions.csv', index=False)
    return result


def load_inputs(settings, contract, out):
    data, packs = load_old_inputs(settings, contract, out)
    packs['am5'] = load_five(data, contract, settings)
    body = packs['am5']
    np.savez_compressed(out/'five_signals.npz', values=body['values'], mask=body['mask'], source_dates=body['source_dates'].to_numpy())
    save(out/'five_support_report.json', {'rows': len(data), 'bar_minutes': 5, 'source_sha256': sha256(contract.root/settings['minute5_path'])})
    return data, packs


def run(path):
    path = Path(path).resolve()
    settings = yaml.safe_load(path.read_text(encoding='utf-8'))
    tab_path = path.parent/settings['base']
    tab = yaml.safe_load(tab_path.read_text())
    base_path = tab_path.parent/tab['base']
    contract, base, _ = load_protocol(base_path)
    specs = candidates(settings)
    if [s['id'] for s in specs] != settings['primary_candidates']:
        raise ValueError('Primary registry must be A-D')
    out = contract.root/settings['output_root']/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True, exist_ok=False)
    sources = {Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, '__file__', None)
               and str(Path(m.__file__).resolve()).startswith(str(contract.root/'src')) and str(m.__file__).endswith('.py')}
    sources.update(Path(__file__).parent.glob('*.py'))
    hashes = {}
    for p in sorted(sources):
        relative = p.relative_to(contract.root); dest = out/'source_snapshot'/relative
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(p.read_bytes())
        hashes[str(relative)] = sha256(p)
    paths = [path, tab_path, base_path, Path(base['base_experiment_path']), Path(base['base_contract_path'])]
    config_hashes = {str(p): sha256(p) for p in paths}
    for p in paths:
        dest = out/'config_snapshot'/p.name; dest.parent.mkdir(exist_ok=True); dest.write_bytes(p.read_bytes())
    save(out/'registration.json', dict(settings=settings, candidates=specs, source_sha256=hashes, config_sha256=config_hashes,
         registered_at_utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
         runtime={p: version(p) for p in ['torch', 'numpy', 'pandas', 'scikit-learn', 'joblib', 'PyYAML']},
         primary='historical inner-selected control/head/random policies, explicit always-Not-Up fallback; no retrospective outer winner',
         early_stopping='M5 control backbone BCE chronological tail, frozen before training L2 heads; no pretraining', calibration='none; registered inner threshold grid',
         status='REPEATED_DEVELOPMENT_PROVISIONAL_NOT_INDEPENDENT_TEST', test_accessed=False))
    data, packs = load_inputs(settings, contract, out)
    fixed, primary = [], []
    with threadpool_limits(limits=settings['training']['cpu_threads']):
        for symbol in contract.settings['symbols']:
            for fold, window in enumerate(base['evaluation']['outer_windows'], 1):
                start, end = pd.Timestamp(window['start']), pd.Timestamp(window['end_exclusive'])
                key = f'{symbol}_fold{fold}'
                choice = select(packs, data, symbol, specs, settings, start, out, key)
                training = prefix(data, symbol, start)
                query = np.flatnonzero(data.symbol.eq(symbol) & (data.trade_date >= start) & (data.trade_date < end))
                models = fit_all(packs, data, training, specs, settings, out, key+'_outer')
                result = predict_all(models, packs, data, query)
                for candidate in choice['candidates']:
                    name, threshold = candidate['id'], candidate['threshold']
                    for i, p in zip(query, result[name]):
                        record = dict(symbol=symbol, fold=fold, candidate=name, trade_date=str(data.trade_date.iloc[i].date()),
                                      target_up=int(data.target_up.iloc[i]), probability_up=float(p), threshold=threshold,
                                      predicted_up=int(p >= threshold), train_prior=models[name].evidence['train_prior_probability'])
                        fixed.append(record)
                        if name == choice['selected']['id']: primary.append({**record, 'selected_policy': choice['selected_policy']})
                pd.DataFrame(fixed).to_csv(out/'fixed_predictions.csv', index=False)
                pd.DataFrame(primary).to_csv(out/'development_predictions.csv', index=False)
                print(f'OUTER {key}: selected {choice["selected"]["id"]}', flush=True)
            cutoff = data.trade_date.max()+pd.Timedelta(days=1)
            choice = select(packs, data, symbol, specs, settings, cutoff, out, f'{symbol}_final')
            models = fit_all(packs, data, prefix(data, symbol, cutoff), specs, settings, out, f'{symbol}_final')
            joblib.dump(dict(symbol=symbol, models=models, selection=choice, settings=settings,
                        training_max_date=str(data.trade_date.max().date()), selection_max_date=choice['selection_max_date'],
                        timezone=contract.settings['timezone'], prediction_deadline_exclusive=contract.settings['prediction_deadline_exclusive'],
                        morning_end=contract.settings['morning_end'], minimum_morning_bars=contract.settings['minimum_morning_bars'],
                        config_sha256=sha256(path), status='PROVISIONAL_RESEARCH_ONLY', actual_auction_open_verified=False, live_ready=False),
                        out/f'{symbol}_spectrogram_research.joblib')
    fixed, primary = pd.DataFrame(fixed), pd.DataFrame(primary)
    ranks = []
    for (symbol, candidate, fold), g in fixed.groupby(['symbol', 'candidate', 'fold']):
        ranks.append(dict(symbol=symbol, candidate=candidate, fold=int(fold),
                          validation=diagnostics(g.target_up, g.probability_up),
                          training_prior_control=diagnostics(g.target_up, g.train_prior)))
    save(out/'ranking_diagnostics.json', ranks)
    results = dict(summary={s: summarize(g, base) for s, g in primary.groupby('symbol')},
                   fixed_diagnostics={f'{s}_{c}': summarize(g, base) for (s, c), g in fixed.groupby(['symbol', 'candidate'])},
                   test_accessed=False, actual_open_verified=False, live_ready=False)
    save(out/'results.json', results)
    for p, digest in hashes.items():
        if sha256(contract.root/p) != digest: raise ValueError('Source changed during run')
    for p, digest in config_hashes.items():
        if sha256(Path(p)) != digest: raise ValueError('Config changed during run')
    save(out/'checksums.json', {str(p.relative_to(out)): sha256(p) for p in out.rglob('*') if p.is_file()})
    print(json.dumps(dict(output=str(out), summary=results['summary']), indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--config', required=True)
    run(parser.parse_args().config)
