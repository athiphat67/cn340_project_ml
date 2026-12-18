"""Paired dependence-aware reporting; no outer-score-based model promotion."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..v2.statistics import classification_metrics, holm_adjust, moving_block_bootstrap_difference
from .data import write_json


def paired_rows(oof: pd.DataFrame, candidate: str, baseline: str) -> pd.DataFrame:
    left = oof.loc[oof.scenario == candidate].sort_values('trade_date')
    right = oof.loc[oof.scenario == baseline].sort_values('trade_date')
    keys = ['trade_date', 'fold', 'target']
    if left.empty or not left[keys].reset_index(drop=True).equals(right[keys].reset_index(drop=True)):
        raise ValueError('Paired comparison requires identical dates, folds and targets, without dropping rows')
    if left.duplicated('trade_date').any():
        raise ValueError('Duplicate paired date')
    return left.merge(right, on=keys, suffixes=('_candidate', '_baseline'), validate='one_to_one')


def build_report(output: Path, config: dict) -> None:
    oof = pd.read_csv(output / 'oof_predictions.csv', parse_dates=['trade_date'])
    if (oof.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Sealed outcomes cannot be reported by this experiment')
    metrics, fold_metrics, pairs, confidence = [], [], [], []
    for (symbol, scenario), frame in oof.groupby(['symbol', 'scenario']):
        if len(frame) != 300:
            raise ValueError('All workflows must score exactly the fixed 300 dates per symbol')
        score = classification_metrics(frame.target, frame.probability_odd, threshold=frame.threshold)
        metrics.append({'symbol': symbol, 'scenario': scenario, 'rows': len(frame), **score})
        for fold, sub in frame.groupby('fold'):
            fold_metrics.append({'symbol': symbol, 'scenario': scenario, 'fold': fold, 'rows': len(sub),
                                 **classification_metrics(sub.target, sub.probability_odd, threshold=sub.threshold)})
        if scenario == 'nested_joint':
            for minimum in (0.5, 0.6, 0.7, 0.8, 0.9):
                selected = frame.loc[np.maximum(frame.probability_odd, 1-frame.probability_odd) >= minimum]
                confidence.append({'symbol': symbol, 'minimum_probability': minimum, 'rows': len(selected),
                                   'coverage': len(selected)/len(frame), 'accuracy': float(((selected.probability_odd >= selected.threshold).astype(int) == selected.target).mean()) if len(selected) else None,
                                   'status': 'DESCRIPTIVE_ONLY_NOT_A_SELECTED_TRADING_RULE'})
    for symbol in config['symbols']:
        for candidate, baseline in config['comparisons']:
            paired = paired_rows(oof.loc[oof.symbol == symbol], candidate, baseline)
            for metric in ('accuracy', 'balanced_accuracy'):
                result = moving_block_bootstrap_difference(
                    paired.target.to_numpy(), paired.probability_odd_candidate.to_numpy(), paired.probability_odd_baseline.to_numpy(),
                    candidate_threshold=paired.threshold_candidate.to_numpy(), baseline_threshold=paired.threshold_baseline.to_numpy(),
                    metric=metric, repeats=config['bootstrap_repeats'], block_rows=config['bootstrap_block_rows'], random_seed=config['seed'])
                pairs.append({'symbol': symbol, 'candidate': candidate, 'baseline': baseline, 'metric': metric, 'rows': len(paired), **result})
            print(f'paired inference {symbol}: {candidate} vs {baseline}', flush=True)
    paired_frame = pd.DataFrame(pairs)
    # One family across all declared comparisons, symbols AND the two metrics.
    paired_frame['p_holm_all_comparisons'] = holm_adjust(paired_frame.p_value_one_sided.to_numpy())
    metric_frame = pd.DataFrame(metrics)
    metric_frame.to_csv(output / 'metrics.csv', index=False)
    pd.DataFrame(fold_metrics).to_csv(output / 'fold_metrics.csv', index=False)
    paired_frame.to_csv(output / 'paired_comparisons.csv', index=False)
    pd.DataFrame(confidence).to_csv(output / 'confidence_coverage.csv', index=False)
    rows = ['# Task 1 controlled minute research', '',
            'Research-only Development evaluation. Sealed Test was excluded before materializing data and never scored. No model promoted.', '',
            'All arms derive from the same MT5 1m source. A10=10m/15:40; B5=5m/15:40; C5=5m/15:45; D1=1m/15:45.',
            'Each symbol uses the same 300 evaluation dates and five outer folds as the previous 10m experiment. Training cohorts are common across new arms, not forced to legacy context-driven missing-row exclusions.', '',
            'Model, feature profile, resolution and history for `nested_joint` are chosen ONLY inside each outer training fold. Scenario rows are predeclared diagnostic workflows, not post-hoc champions. Threshold fixed at 0.5. Preprocessing is fitted separately inside every training split.', '',
            '| Symbol | Workflow | Accuracy | Balanced accuracy | AUC | Brier |',
            '|---|---|---:|---:|---:|---:|']
    for row in metric_frame.itertuples():
        rows.append(f'| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | {row.balanced_accuracy:.2%} | {row.roc_auc:.4f} | {row.brier_score:.4f} |')
    rows += ['', '## Primary paired comparison', '',
             '| Symbol | Metric | Joint minus selected baseline | 95% block CI | Holm p |',
             '|---|---|---:|---|---:|']
    for row in paired_frame.loc[paired_frame.candidate == 'nested_joint'].itertuples():
        rows.append(f'| {row.symbol} | {row.metric} | {row.difference:+.2%} | [{row.ci_lower_95:+.2%}, {row.ci_upper_95:+.2%}] | {row.p_holm_all_comparisons:.4f} |')
    rows += ['', '## Interpretation and limits', '',
             '- Positive observed scores alone are not proof of improvement. Paired block bootstrap uses 2,000 resamples of 10-day circular blocks; one-sided block-swap p-values are Holm-corrected across all 36 declared tests. CIs are pointwise, not simultaneous. Results depend on the block/stationarity approximation.',
             '- Previous Development outcomes have already informed research directions. Nested validation prevents direct outer-label selection within this run; it does not undo historical adaptive reuse of Development.',
             '- Formula correctness establishes feature meaning, NOT predictive power. Endpoint parity flips are not transaction-level flips; equal observed prices do not prove the price stayed unchanged between observations.',
             '- MT5 start-time/timezone assumptions remain provisional. Missing minutes are not automatically flat-price minutes. No forward fill, synthetic volume, or source adjustment is used. Supplied 5m is audited, never used as a feature input.',
             '- One label per stock per trading day: minute rows do not create independent daily outcomes. Longer training history is evaluated against the same outer and inner validation dates.',
             '- A10/B5 changes resolution at a common information deadline; B5/C5 changes deadline; C5/D1 changes resolution. These comparisons include the same inner model-selection procedure, so they measure end-to-end workflow changes, not a single fixed fitted model.',
             '- Per-fold baselines and models are frozen; lagged official daily-close features update using prior completed trading days, as they would in daily operation.',
             '- Current models cannot establish an 80% future accuracy guarantee. Confidence/coverage numbers are descriptive only and were not used to select an abstention policy.',
             '- Research model files are fitted using final Development inner selection, not the best reported outer score. They are NOT replacements for the existing model.', '',
             '## Artifacts', '',
             '`inner_fold_ledger.csv`: all 1,620 inner model fits with date boundaries and scores; `selections.csv`: fold-local choices and training sizes; `paired_comparisons.csv`: resolution/group/history ablations; `confidence_coverage.csv`: predeclared probability cutoffs; dataset manifest and feature catalog: provenance/formulas.', '',
             'See `src/task1/minute_research/README.md` for reproduction and external-data requirements.']
    (output / 'REPORT.md').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    write_json(output / 'decision.json', {'status': 'RESEARCH_COMPLETE_NO_AUTOMATIC_PROMOTION', 'sealed_test_scored': False,
                                        'accuracy_80_demonstrated': bool((metric_frame.loc[metric_frame.scenario == 'nested_joint', 'accuracy'] >= .8).all()),
                                        'reason': 'Provisional timing provenance and repeated Development reuse require independent confirmation before deployment.'})
