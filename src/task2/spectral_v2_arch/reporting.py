"""Partial/full reporting without promoting smoke results to research success."""
from __future__ import annotations

from pathlib import Path
from next_day_arch.target import NEXT_SESSION_TARGET, target_description


def comparison_report(results: list[dict],path: str | Path,audit: dict,benchmark=None) -> None:
    full = len(results)==2 and all(result['complete'] for result in results)
    targets = {result.get('target', NEXT_SESSION_TARGET) for result in results}
    if len(targets) != 1:
        raise ValueError('cannot combine spectral results for different targets')
    contract = target_description(targets.pop())
    lines = ['# Signed spectral experiment', '',
        contract, '',
        f'Status: {"complete development campaign" if full else "smoke / partial; research success is not assessed"}', '',
        'Original data, target, cutoff and eight outer folds are preserved. Each stock uses only its own numerical spectral inputs. Inner validation chooses the representation before the architecture study; outer scores do not choose that input.', '',
        'Threshold: 0.5. Metrics are unweighted. The exposed historical test is not scored. The mean-fold >0.5 research criterion is separate from statistical significance and deployment.', '',
        '| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |',
        '|---|---|---|---|---:|---:|---:|---:|---:|---|']
    for result in results:
        if result is not results[0]:
            lines += ['', '| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |',
                      '|---|---|---|---|---:|---:|---:|---:|---:|---|']
        groups = [('representation',result['representation_runs']),
                  ('architecture',[result['selected_residual'],*result['architecture_runs']])]
        if result['baseline']:
            groups.insert(0,('reference (prior)',[result['baseline']]))
        for phase,candidates in groups:
            for candidate in candidates:
                single = sum(fold.get('diagnostics',{}).get('single_class_predictions',
                    len(set(float(value)>=.5 for value in fold['probability_up']))==1) for fold in candidate['folds'])
                auc = f"{candidate['mean_roc_auc']:.4f}" if candidate['mean_roc_auc'] is not None else 'n/a'
                lines.append(f"| {result['symbol']} | {phase} | {candidate['architecture']} | {candidate['representation']} | {len(candidate['folds'])} | {candidate['mean_balanced_accuracy']:.4f} | {candidate['worst_balanced_accuracy']:.4f} | {auc} | {single} | {candidate['complete']} |")
        lines += ['',f"## {result['symbol']} provenance and selection", '',
            f"Observed success: {result['observed_success'] if result['complete'] else 'not assessed (partial)'}. Provisional architecture ranking: {result['selected_architecture']}.", '',
            f"Rows: {audit['stocks'][result['symbol']]['train_rows']} train + {audit['stocks'][result['symbol']]['valid_rows']} validation. Input audit passed: {audit['pass']}.", '',
            f"Configuration `{result['provenance']['config_hash']}`; implementation `{result['provenance']['implementation_hash']}`; row identities `{result['provenance']['identity_hash']}`.", '',
            'The previous residual reference is reused only after verifying source/configuration fingerprints, exact input hashes and fold identities. Its full-budget inner scores may win against one-trial smoke candidates; smoke ranking is not a fair full-budget comparison.', '',
            '| Fold | Inner-selected representation | Inner candidate scores |', '|---|---|---|']
        for selection in result['selection']:
            scores = ', '.join(f'{key}: {value:.4f}' for key,value in selection['inner_scores'].items())
            lines.append(f"| {selection['fold']} | {selection['representation']} | {scores} |")
        lines += ['', '| Architecture | Input | Shape | Parameters | Study + refit seconds | Dataset tensor MiB |',
                  '|---|---|---|---:|---:|---:|']
        for candidate in [*result['representation_runs'],*result['architecture_runs']]:
            for fold in candidate['folds']:
                lines.append(f"| {candidate['architecture']} | {fold['representation']} | {fold['tensor_shape']} | {fold['model_parameters']} | {fold['runtime_seconds']:.2f} | {fold['tensor_bytes']/2**20:.2f} |")
        lines += ['', 'Detailed local records contain every trial, normalization fingerprint, seed metric, confusion matrix, score range, prediction date and model bundle. Pooled bootstrap intervals describe pooled outer predictions, not mean fold BA.', '']
        lines += ['| Phase | Architecture / input | Pooled BA | Pooled 95% interval |', '|---|---|---:|---|']
        for phase,candidates in groups:
            for candidate in candidates:
                interval = candidate['pooled_balanced_accuracy_interval']
                estimate = f"{interval['estimate']:.4f}" if interval else 'n/a'
                bounds = f"[{interval['lower']:.4f}, {interval['upper']:.4f}]" if interval else 'n/a'
                lines.append(f"| {phase} | {candidate['architecture']} / {candidate['representation']} | {estimate} | {bounds} |")
        lines += ['', '| Phase | Architecture / input | Fold | TN / FP / FN / TP |', '|---|---|---:|---|']
        for phase,candidates in groups:
            for candidate in candidates:
                for fold in candidate['folds']:
                    matrix = fold['metrics']['confusion_matrix']
                    counts = ' / '.join(str(value) for row in matrix for value in row)
                    lines.append(f"| {phase} | {candidate['architecture']} / {candidate['representation']} | {fold['number']} | {counts} |")
        lines.append('')
    if benchmark:
        backend = benchmark.get('runtime',{}).get('device','cpu').upper()
        lines += [f'## {backend} runtime scenarios', '',
            'Synthetic profiles use the largest configured width at both lookbacks. Models are discarded. These serial training scenarios exclude validation, input preparation and host-to-device batch transfers and are not completion-time guarantees.', '',
            '| Assumed epochs per trial/refit | Serial training hours |', '|---:|---:|']
        for scenario in benchmark['scenarios']:
            lines.append(f"| {scenario['assumed_epochs_for_trials_and_refits']} | {scenario['serial_training_hours']:.2f} |")
        lines += ['', 'The planned full campaign comprises 4,000 new trials and 240 outer seeded models. The smoke budget is one trial, one fold, two epochs and one seed per new study. Full training requires separate approval.', '']
        lines += [f"Execution: {benchmark.get('runtime',{})}.", '',
                  'GPU timings synchronize CUDA before and after each measured step. GPU peak allocations are recorded in the detailed runtime profile.', '']
    lines += ['Wavelet maps use fixed scales and zero extension at cutoff-bounded edges. Large-scale boundary coefficients remain affected by edge handling. No future observations, full reconstruction or calibrated-probability claim is made.', '']
    target = Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('\n'.join(lines),encoding='utf-8')
