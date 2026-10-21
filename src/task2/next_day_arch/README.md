# Next-Session Open-to-Close Up/Not-Up Variant

The default configuration now predicts `Up(d) = final_close(d+1) > open(d+1)` for
KBANK and ADVANC. A tie is **Not Up**. The package name is retained for existing
imports. MLP, Logistic Regression and HistGradientBoosting architectures, feature
families, preprocessing, losses and search spaces are unchanged. This experiment
is separate from the consumed v3 close-to-previous-close experiment.

## Information boundary and features

A prediction at 16:00 Bangkok on `d` uses completed canonical bars only through
15:30 and official-close features only through `d-1`. `open(d+1)` is the next
trading session's first canonical bar opening price; `final_close(d+1)` is that
session's 16:00 label bar close, realized after its closing period. Neither
tomorrow price enters today's inputs. These are the local dataset's existing
price proxies. The cutoff daily frame's `close` is not the final-close label.

Prediction date is `d`; outcome date is the next trading session `d+1`. Friday
therefore maps to the next observed trading session, not Saturday. Split
membership uses the outcome date and unchanged split-file boundaries. Missing,
nonfinite or nonpositive opening or final-close prices stay unlabeled. Feature
warm-up rules are unchanged.

The feature matrix contains the original 15 v3 cutoff features plus lagged
official-close features with 3- to 60-session horizons. Peer features are the
other configured stock's lagged feature on the same prediction date. They are
available at the cutoff because they also stop at the previous official close.
The structural audit mutates each stock independently and verifies that:

- a post-cutoff mutation cannot change the current prediction row;
- the mutated official close first becomes visible one session later;
- the target-aligned return changes when its final close is mutated;
- each outcome date follows its prediction date by one observed trading session;
- changing tomorrow's opening or closing price affects the target but not today's inputs; and
- changing today's final close cannot change the corrected target.

Inference refitting and training-score threshold calibration use only outcomes
dated strictly before the inference day. Even a next-session label from the
previous prediction day remains unresolved until today closes, so it is excluded
from today's 16:00 refit. The newest feature row has no next-session label.
Saved bundles record `fitted_outcome_end`; prediction rejects an unresolved
training boundary or a different target. An incomplete latest day remains usable
for inference if its cutoff features are available, without entering labeled data.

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
`abs(target_return) * exp(-0.01 * age_days)`, with
`target_return = final_close(d+1) / open(d+1) - 1`, and are re-anchored to each
training endpoint. MLP uses weighted focal loss with gamma 2, Logistic
Regression uses weighted logistic loss, and HistGradientBoosting uses weighted
binary log loss. Reported metrics are unweighted.

## Previous next-session results (old target only)

The following archived results used `final_close(d+1) > final_close(d)`.
They do not establish winners, scores or deployment gates for the new next-session open-to-close
target. Fresh training and evaluation are required for that target.
Logistic Regression was the development-selected winner for both symbols.

| Symbol | Selected features | C | Scaler | Worst development BA | Mean development BA | Test BA | Gate |
|---|---|---:|---|---:|---:|---:|---|
| KBANK | `off_upfrac60`, `off_dist_ema40`, `off_dist_sma60`, `off_std20` | 1 | Standard | 0.5058 | 0.5479 | 0.5392 | paper-trade candidate |
| ADVANC | `off_mean20`, `off_std20`, `peer_off_upfrac60`, `peer_off_dist_sma60` | 100 | Standard | 0.5324 | 0.5482 | 0.4929 | no trade |

Under the old target, KBANK beat the 0.50 balanced-accuracy baseline in all eight
development windows and on the previously exposed historical test. ADVANC was
consistent in development but did not beat the test baseline.
Test rankings never replace development winners; in particular, ADVANC's
HistGradientBoosting test score does not make it the selected model.

The test period was exposed by earlier work and is not a pristine holdout.
The old gates are not transferred to the new target. Both
symbols retain `eligible_for_live_orders=false`; unseen forward data
and transaction-cost/slippage evaluation are required before real orders.

The checked-in source data ends on 2026-08-28. The generated prediction from
that row is historical, not a current market signal.

The previous same-day run remains archived under `reports/same_session_open_close`
and matching artifact/output directories. Its high scores do not apply to this
corrected next-session target.

## Commands and artifacts

The configuration is `next_day_arch/config_task2_next_day.yaml`, with
`target.name: next_session_close_gt_next_session_open`. Outputs now use separate locations:

- `next_day_arch/reports/next_session_open_close/comparison_expanding.md`
- `next_day_arch/reports/next_session_open_close/deployment_gate.json`
- `next_day_arch/artifacts/next_session_open_close/`
- `next_day_arch/outputs/next_session_open_close/latest_predictions.csv`

Existing next-session reports and bundles remain in their original directories.
`--report-only` refuses results from another target. No new-target metrics are
available merely from changing the configuration.

From `src/task2`, the complete training/evaluation command (a separate approved
campaign, not an implementation smoke check) and report-only command are:

```powershell
python -m next_day_arch.run_comparison
python -m next_day_arch.run_comparison --report-only
```

Run targeted verification from `src/task2` in the Python 3.11 task environment:

```powershell
python -B -m pytest next_day_arch/tests -q -p no:cacheprovider
```

The tests include bounded synthetic fits and bundle restoration for all six
stock/model combinations; they do not measure historical predictive performance.
Detailed JSON records and model bundles remain local generated artifacts.

## Compatibility with dependent experiments

`build_outcomes(...)` and `assemble_next_session_dataset(...)` retain the legacy
close-to-close target when called without the optional `target_name`, to permit
explicit archived experiment reproduction. All four active workflow configurations
now supply the corrected target explicitly. The three CNN workflows use the same
new labels and returns; their tensor construction and model architectures remain
unchanged. The dataset's `target_return` property exposes the target-aligned return;
the stored `next_session_return` field remains as a compatibility API name.

All neural training defaults to explicit CUDA (GPU), including the tabular MLP.
Logistic Regression and HistGradientBoosting retain their existing CPU estimators.
Full campaigns are separate from implementation smoke verification.

## Historical-test boundary correction

The approved shared [historical evaluator](../historical_test_scoring.py) runs
after all four full development campaigns. It retains each tabular model's
training/validation-selected features, parameters, seeds, MLP epoch count and
numerical threshold. It refits preprocessing and models using only development
outcomes strictly before the first historical-test prediction cutoff, excluding
the single unresolved boundary label per stock. Test rows and labels keep their
original outcome-date membership. The MLP refits on CUDA; the existing sklearn
estimators use CPU.

The original comparison records and development/production bundles remain
archived unchanged. The authoritative combined historical table is
`reports/next_session_open_close/historical_test/RESULTS.md` (also `RESULTS.csv`),
using these separately saved boundary-corrected refits rather than the original
unpurged historical scores. Frozen development decisions, original input hashes,
per-row predictions and saved-model restoration are recorded beside the table.
No test outcome enters fitting, preprocessing, parameter selection or threshold
selection. The tabular numerical threshold is deliberately retained without
recalibration, as approved; the fitted model's training median can therefore
shift slightly after the boundary row is removed.

With `PYTHONPATH=src/task2`, run from the repository root:

```powershell
python -m historical_test_scoring --campaign-status src/task2/next_day_arch/reports/next_session_open_close/full_campaign_status.json
```

CNN settings freeze from the last development fold's inner validation and use
threshold 0.5. All reported historical periods were previously exposed and
remain descriptive; the table never changes the development-selected winners
or grants live-order eligibility.
