# Next-Session Up/Not-Up Variant

This package predicts whether the next trading session's official final close
will be strictly greater than the current session's official final close. A tie
is **Not Up**. It is separate from the consumed v3 same-day experiment.

## Information boundary and features

A prediction row dated `d` uses canonical intraday bars only through 15:30 and
official closes only through `d-1`. The target is realized on the following
trading session and split membership is assigned by that outcome date.

The feature matrix contains the original 15 v3 cutoff features plus lagged
official-close features with 3- to 60-session horizons. Peer features are the
other configured stock's lagged feature on the same prediction date. They are
available at the cutoff because they also stop at the previous official close.
The structural audit mutates each stock independently and verifies that:

- a post-cutoff mutation cannot change the current prediction row;
- the mutated official close first becomes visible one session later;
- the next-session target changes when its target close is mutated; and
- every outcome date follows its prediction date.

## Selection and evaluation

The chronological 70% train, 15% validation, and 15% historical-test split is
preserved. All feature selection, hyperparameter tuning, calibration, and model
selection use only the first 85% development period. Eight purged expanding
windows begin with 55% of development and evaluate the remainder in disjoint
blocks. The one-row purge separates every training prefix from its outer block.

MLP and HistGradientBoosting retain 50-trial Optuna tuning on the original v3
pool. Logistic Regression uses symbol-specific official-close pools and:

1. searches Standard and Quantile scaling plus
   `C = 0.001, 0.01, 0.1, 1, 10, 100`;
2. performs greedy backward elimination by trying every possible one-feature
   removal at each step;
3. chooses by worst development-window balanced accuracy, then mean, stability,
   ROC AUC, and smaller feature count; and
4. uses the median training score from the same fitted model as its threshold.

The last rule replaces the previous procedure that selected a threshold with an
inner model and then transferred that absolute threshold to a refitted model.

Sample weights remain
`abs(next_session_return) * exp(-0.01 * age_days)` and are re-anchored to each
training endpoint. MLP uses weighted focal loss with gamma 2, Logistic
Regression uses weighted logistic loss, and HistGradientBoosting uses weighted
binary log loss. Reported metrics are unweighted.

## Frozen results

Logistic Regression is the development-selected winner for both symbols.

| Symbol | Selected features | C | Scaler | Worst development BA | Mean development BA | Test BA | Gate |
|---|---|---:|---|---:|---:|---:|---|
| KBANK | `off_upfrac60`, `off_dist_ema40`, `off_dist_sma60`, `off_std20` | 1 | Standard | 0.5058 | 0.5479 | 0.5392 | paper-trade candidate |
| ADVANC | `off_mean20`, `off_std20`, `peer_off_upfrac60`, `peer_off_dist_sma60` | 100 | Standard | 0.5324 | 0.5482 | 0.4929 | no trade |

KBANK beats the 0.50 balanced-accuracy baseline in all eight development
windows and on the previously exposed historical test. ADVANC is consistent in
development but does not beat the test baseline, so it is blocked from trading.
Test rankings never replace development winners; in particular, ADVANC's
HistGradientBoosting test score does not make it the selected model.

The test period was exposed by earlier work and is not a pristine holdout.
Therefore even KBANK is authorized only as a paper-trading candidate. Both
symbols have `eligible_for_live_orders=false`; genuinely unseen forward data
and transaction-cost/slippage evaluation are required before real orders.

The checked-in source data ends on 2026-08-28. The generated prediction from
that row is historical, not a current market signal.

## Commands and artifacts

From `src/task2`, run:

```powershell
python -m next_day_arch.run_comparison
python -m next_day_arch.run_comparison --report-only
```

The configuration is `next_day_arch/config_task2_next_day.yaml`. The combined
record is `next_day_arch/reports/comparison_expanding.md`; deployment gates are
in `next_day_arch/reports/deployment_gate.json`; latest generated signals are in
`next_day_arch/outputs/latest_next_session_predictions.csv`. Detailed JSON
records and model bundles remain local generated artifacts.
