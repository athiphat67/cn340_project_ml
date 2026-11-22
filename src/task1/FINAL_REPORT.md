# Task 1 Final Report

## 1. Executive summary

This report records the current provisional Task 1 model trained from the
`SET_DATA_EXPORT` direct 30-minute stock data. The objective is binary
classification of the same-day raw close price tick parity:

- `Even` = class `0`
- `Odd` = class `1`

The current per-symbol champion is:

| Symbol | Selected model | Features | Train lookback | Validation accuracy | Validation balanced accuracy |
|---|---|---:|---:|---:|---:|
| ADVANC | Random Forest | 7 | 500 rows | 59.18% | 60.79% |
| KBANK | Logistic Regression | 16 | 120 rows | 57.14% | 63.05% |

The results are better than the corresponding direct `SET_DATA_EXPORT`
majority baselines, but they do not establish a production-level or
80%-accuracy model. The combined Validation accuracy is approximately 58.16%.
The Test/Holdout set was not evaluated.

## 2. Run identity and status

| Item | Value |
|---|---|
| Run ID | `task1-set-export-symbol-champion-v1` |
| Dataset basis | `SET_DATA_EXPORT` direct 30m stock/index/sector bars |
| Status | `PROVISIONAL_ONLY` |
| Selection metric | `balanced_accuracy` |
| Random seed | `42` |
| Cross-validation | Expanding-window `TimeSeriesSplit`, 5 folds |
| Threshold tuning | Train-only chronological OOF |
| Test evaluated | No |

This is called provisional because the export does not formally document the
timestamp semantics or historical bar-completion status. The implementation
treats each timestamp as the start of a 30-minute bar and historical rows as
complete; these assumptions are recorded in the data manifests.

## 3. Input data

### 3.1 Stock bars

The direct stock release contains:

- ADVANC: 22,761 rows
- KBANK: 22,765 rows
- Interval: 30 minutes
- Timezone: `Asia/Bangkok`
- Coverage: 2019-01-02 to 2026-08-31
- Volume: retained for provenance but excluded from the current Task 1 feature contract

### 3.2 Market context bars

The context release contains direct 30-minute bars for:

- `SET`: 21,414 rows
- `SET50`: 21,374 rows
- `BANK`: 21,025 rows
- `ICT`: 21,021 rows

The combined context release contains 84,834 rows and has no duplicate
`context_symbol + interval + timestamp` keys. Context features were generated
using bars whose calculated `bar_end` is at or before the 15:45 Asia/Bangkok
cutoff. Context overnight gaps use the previous completed session close.

Market Context was tested as a candidate feature group but did not improve the
selected Validation result consistently, so the current champion uses the
stock parity/overnight feature contracts instead.

## 4. Chronological protocol

The model uses the following windows:

| Split | Window | Purpose |
|---|---|---|
| Train | 2020-01-03 through 2026-03-24 | Fit, hyperparameter tuning, threshold tuning |
| Validation | 2026-03-25 through 2026-06-11 | Compare frozen candidates once |
| Test | 2026-06-12 onward in the approved window | Reserved for final evaluation |

The selected model uses only the latest part of Train for fitting:

- ADVANC: latest 500 Train rows
- KBANK: latest 120 Train rows

The Train lookback does not change the chronological split boundaries.

## 5. Selected feature contracts

### 5.1 ADVANC: 7 features

| Feature | Meaning |
|---|---|
| `odd_tick_ratio_3` | Proportion of Odd tick parities in the previous 3 daily observations |
| `odd_tick_ratio_5` | Proportion of Odd tick parities in the previous 5 daily observations |
| `odd_tick_ratio_10` | Proportion of Odd tick parities in the previous 10 daily observations |
| `tick_switch_ratio_10` | Frequency of Even/Odd parity changes across the previous 10 observations |
| `odd_tick_ratio_20` | Proportion of Odd tick parities in the previous 20 daily observations |
| `tick_switch_ratio_20` | Frequency of Even/Odd parity changes across the previous 20 observations |
| `overnight_gap_pct` | First usable intraday open relative to the previous completed daily close |

Selected model: Random Forest with 700 trees, maximum depth 4, minimum leaf
size 8, and `sqrt` feature selection per tree. The configured decision
threshold is `0.5`.

### 5.2 KBANK: 16 features

| Feature group | Features |
|---|---|
| Previous daily parity | `previous_tick_parity`, `previous_tick_change_parity` |
| Daily parity history | `odd_tick_ratio_3`, `tick_switch_ratio_3`, `odd_tick_ratio_5`, `tick_switch_ratio_5`, `odd_tick_ratio_10`, `tick_switch_ratio_10`, `odd_tick_ratio_20`, `tick_switch_ratio_20` |
| Intraday parity | `intraday_latest_tick_parity`, `intraday_tick_change_parity`, `intraday_penultimate_tick_parity`, `intraday_odd_tick_ratio`, `intraday_tick_switch_ratio` |
| Overnight information | `overnight_gap_pct` |

`previous_tick_parity` describes the previous daily close parity. The
`previous_tick_change_parity` feature describes the parity of the change from
the prior daily close. The ratio features summarize recent daily or intraday
Even/Odd behavior, while the switch ratios measure how often parity changes.
`intraday_latest_tick_parity` and `intraday_penultimate_tick_parity` use only
the latest usable bars before cutoff. `overnight_gap_pct` is calculated as:

```text
first_usable_intraday_open / previous_completed_daily_close - 1
```

Selected model: Logistic Regression with `C=100`, no class weighting, and
`max_iter=3000`. The configured decision threshold is `0.5`.

## 6. Model selection result

| Symbol | Candidate | Validation accuracy | Validation balanced accuracy | Decision |
|---|---|---:|---:|---|
| ADVANC | Majority baseline | 46.94% | 50.00% | Reference only |
| ADVANC | Random Forest | 59.18% | 60.79% | Selected |
| KBANK | Majority baseline | 34.69% | 50.00% | Reference only |
| KBANK | Logistic Regression | 57.14% | 63.05% | Selected |

Gradient Boosting and the alternative Random Forest configurations were not
selected when they failed the validation or train-validation robustness gates.
In particular, a high raw accuracy from a model that mostly predicts one
class is not treated as a reliable improvement; balanced accuracy and the
overfitting gap are checked together.

## 7. Leakage controls

The pipeline applies these controls:

- Chronological Train/Validation/Test windows; no random shuffle.
- Hyperparameter search uses Train-only chronological folds.
- Decision threshold tuning uses Train-only out-of-fold predictions.
- Daily rolling and parity features use prior completed observations.
- Intraday features include only bars with `bar_end <= 15:45`.
- Overnight gaps use the previous completed session close.
- Market Context is joined by symbol and trade date after cutoff-safe construction.
- Test/Holdout labels are not used for model, feature, lookback, or threshold selection.
- Cutoff and context audits are saved with each run.

## 8. Error and regime analysis

The Validation diagnostic files show that performance varies by market regime.
Examples from the selected models include:

- ADVANC performs better in low/mid `tick_switch_ratio_10` regimes and worse in high regimes.
- ADVANC has weaker results when `odd_tick_ratio_3` is in its high regime.
- KBANK performs relatively better in the high `tick_switch_ratio_5` regime.
- KBANK is weaker in the middle `overnight_gap_pct` regime and in some low recent-parity regimes.

These observations are diagnostic only. They were not used to alter the
Validation labels or to select a regime after seeing Test results.

## 9. Reproducibility artifacts

The local run directory is:

```text
result/task1/task1-set-export-symbol-champion-v1/
```

Important files:

- `run_manifest.json`: configuration, data identity, split, protocol, and model metadata
- `validation_metrics.csv`: all candidate metrics and selection decisions
- `validation_predictions.csv`: row-level Validation predictions
- `validation_error_analysis.csv`: selected-model Validation errors
- `validation_regime_summary.csv`: Train-derived regime diagnostics
- `intraday_cutoff_audit.csv`: stock intraday availability audit
- `market_context_cutoff_audit.csv`: context availability audit
- `models/`: locally saved selected `.joblib` models

The primary input checksums recorded in the run are:

```text
stock 30m parquet:
c4a07a74843aba7d77e22d298a5ddefb6bc2243deec97753c88ec97981fadcea

market context parquet:
a69e525bd72212769e5840f6968acab65da96c8ceb5f5db71174004dec276b8a
```

## 10. Verification

The Task 1 test suite completed successfully:

```text
60 tests passed
```

Additional checks completed:

- Python compilation passed.
- Dependency check passed: no broken requirements.
- `git diff --check` passed.
- No Test/Holdout evaluation was performed.

## 11. Limitations and next steps

The current results are evidence for a reproducible provisional pipeline, not
a guarantee of future trading performance. The Validation period is limited,
the source metadata contains unresolved semantic assumptions, and the selected
Accuracy values remain below the 60% target for both symbols.

Before using the model as a final project result:

1. Confirm the official 30-minute timestamp and completion semantics.
2. Freeze the model, features, lookbacks, threshold, and configuration.
3. Run the reserved Test/Holdout evaluation once.
4. Report Test results separately without tuning backward from them.
5. Keep model binaries and datasets in approved artifact storage rather than
   committing them to the source repository by default.

