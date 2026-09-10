"""Dependence-aware V3 metrics, horizon audit and explicit 80% go/no-go decision."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..minute_research.data import write_json
from ..v2.statistics import classification_metrics, holm_adjust, moving_block_bootstrap_difference


def _paired(oof: pd.DataFrame, symbol: str, candidate: str) -> pd.DataFrame:
    keys = ['symbol', 'fold', 'trade_date', 'target']
    left = oof.loc[(oof.symbol == symbol) & (oof.scenario == candidate)].sort_values('trade_date')
    right = oof.loc[(oof.symbol == symbol) & (oof.scenario == 'baseline_cutoff')].sort_values('trade_date')
    if len(left) != 300 or not left[keys].reset_index(drop=True).equals(right[keys].reset_index(drop=True)):
        raise ValueError('Every paired workflow must have the same 300 dates, folds and targets')
    return left.merge(right, on=keys, suffixes=('_candidate', '_baseline'), validate='one_to_one')


def build(root: Path, output: Path, dataset: Path, config: dict) -> None:
    oof = pd.read_csv(output / 'oof_predictions.csv', parse_dates=['trade_date'])
    if (oof.trade_date >= pd.Timestamp(config['sealed_start'])).any():
        raise ValueError('Sealed predictions are forbidden')
    metric_rows, fold_rows = [], []
    for (symbol, scenario), frame in oof.groupby(['symbol', 'scenario']):
        score = classification_metrics(frame.target, frame.probability_odd, threshold=frame.threshold)
        metric_rows.append({'symbol': symbol, 'scenario': scenario, 'rows': len(frame), **score})
        for fold, part in frame.groupby('fold'):
            fold_rows.append({'symbol': symbol, 'scenario': scenario, 'fold': fold, 'rows': len(part),
                              **classification_metrics(part.target, part.probability_odd, threshold=part.threshold)})
    metrics, folds = pd.DataFrame(metric_rows), pd.DataFrame(fold_rows)
    comparisons = []
    for symbol in config['primary_symbols']:
        scenarios = [name for name in oof.loc[oof.symbol == symbol, 'scenario'].unique()
                     if name not in {'baseline_cutoff'}]
        for candidate in scenarios:
            paired = _paired(oof, symbol, candidate)
            for metric in ['accuracy', 'balanced_accuracy']:
                result = moving_block_bootstrap_difference(paired.target.to_numpy(),
                    paired.probability_odd_candidate.to_numpy(), paired.probability_odd_baseline.to_numpy(),
                    candidate_threshold=paired.threshold_candidate.to_numpy(),
                    baseline_threshold=paired.threshold_baseline.to_numpy(), metric=metric,
                    repeats=config['bootstrap_repeats'], block_rows=config['bootstrap_block_rows'],
                    random_seed=config['seed'])
                comparisons.append({'symbol': symbol, 'candidate': candidate, 'baseline': 'baseline_cutoff',
                                    'metric': metric, 'positive_folds': int(sum(
                                        folds.loc[(folds.symbol == symbol) & (folds.scenario == candidate)].set_index('fold').balanced_accuracy
                                        > folds.loc[(folds.symbol == symbol) & (folds.scenario == 'baseline_cutoff')].set_index('fold').balanced_accuracy)),
                                    **result})
    paired = pd.DataFrame(comparisons)
    paired['p_holm_all'] = holm_adjust(paired.p_value_one_sided.to_numpy())

    locked = pd.read_csv(output / 'locked_evaluation_dates.csv', parse_dates=['trade_date'])
    horizon = pd.read_parquet(dataset / 'horizon_predictions.parquet').merge(
        locked[['symbol', 'trade_date']], on=['symbol', 'trade_date'], validate='many_to_one')
    horizon_rows = []
    for (symbol, cutoff), frame in horizon.groupby(['symbol', 'cutoff']):
        probability = frame.cutoff_parity.to_numpy(dtype=float)
        horizon_rows.append({'symbol': symbol, 'cutoff': cutoff, 'rows': len(frame),
            **classification_metrics(frame.target, probability, threshold=.5),
            'median_staleness_minutes': frame.staleness_minutes.median(),
            'status': 'FEASIBILITY_ONLY_POST_1545_ROWS_NEVER_USED_BY_MODEL'})
    horizon_metrics = pd.DataFrame(horizon_rows)
    metrics.to_csv(output / 'metrics.csv', index=False)
    folds.to_csv(output / 'fold_metrics.csv', index=False)
    paired.to_csv(output / 'paired_comparisons.csv', index=False)
    horizon_metrics.to_csv(output / 'horizon_audit.csv', index=False)

    primary = metrics.loc[metrics.scenario == 'nested_joint'].set_index('symbol')
    primary_pairs = paired.loc[(paired.candidate == 'nested_joint') & (paired.metric == 'balanced_accuracy')].set_index('symbol')
    goal = config['go_no_go']
    goal_80 = bool((primary.accuracy >= goal['minimum_accuracy']).all())
    data_go = bool((primary.roc_auc >= goal['minimum_auc_for_full_data']).all()
                   and (primary_pairs.difference >= goal['minimum_paired_ba_gain']).all()
                   and (primary_pairs.ci_lower_95 > 0).all()
                   and (primary_pairs.positive_folds >= goal['minimum_positive_folds']).all()
                   and (primary_pairs.p_holm_all <= goal['maximum_holm_p']).all())
    decision = {'status': 'PASS_80' if goal_80 else 'NO_GO_CURRENT_INFORMATION_SET',
                'accuracy_80_reached_both_symbols': goal_80, 'qualifies_for_full_paid_tick_history': data_go,
                'sealed_test_scored': False, 'model_promoted': False,
                'next_gate': 'Exchange order-book/trade sample or pre-close protocol; do not tune this Development result further'}
    write_json(output / 'decision.json', decision)

    lines = ['# Task 1 pooled parity-flip V3', '',
        'Development-only nested walk-forward. The sealed Test begins 2026-06-12 and was not scored.', '',
        '| Symbol | Workflow | Accuracy | Balanced accuracy | AUC | Brier |',
        '|---|---|---:|---:|---:|---:|']
    for row in metrics.itertuples():
        lines.append(f'| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | {row.balanced_accuracy:.2%} | {row.roc_auc:.4f} | {row.brier_score:.4f} |')
    lines += ['', '## Primary result versus cutoff parity', '',
              '| Symbol | Accuracy | BA delta | 95% block CI | Positive folds | Holm p |',
              '|---|---:|---:|---|---:|---:|']
    for symbol in config['primary_symbols']:
        metric = primary.loc[symbol]; comparison = primary_pairs.loc[symbol]
        lines.append(f'| {symbol} | {metric.accuracy:.2%} | {comparison.difference:+.2%} | '
                     f'[{comparison.ci_lower_95:+.2%}, {comparison.ci_upper_95:+.2%}] | '
                     f'{int(comparison.positive_folds)}/5 | {comparison.p_holm_all:.4f} |')
    lines += ['', '## Interpretation', '',
        f"Decision: **{decision['status']}**. The 80% gate applies to both primary symbols, not the best scenario selected after viewing outer scores.",
        'The pooled model learns whether final parity flips relative to the 15:45 parity. Auxiliary labels are SETSMART adjusted-reference data and remain provisional even though primary overlap matches the official target exactly.',
        'Post-15:45 horizon rows are an isolated feasibility audit. Their scores cannot be reported as the 15:45 model and do not influence model selection.',
        'A score near 16:40 is contemporaneous with the random closing auction and is not an actionable advance prediction.',
        'Repeated Development reuse across Task 1 versions means this remains exploratory. A successful candidate would still require freezing before sealed Test.',
        'No production model is promoted automatically.']
    (output / 'REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
