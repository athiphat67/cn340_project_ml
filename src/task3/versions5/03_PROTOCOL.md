# Task 3 v5 — Phase 0 Frozen Protocol

- Status: `APPROVED_FOR_DEVELOPMENT_RUN`
- Approved by: `big`
- Approval date: `2026-09-10`
- Protocol revision: `5.0-phase0`

## 1. Research question and prediction contract

> จากข้อมูลที่พร้อมใช้งานจริงไม่เกิน 15:59 น. สามารถทำนายราคาปิดทางการของ
> KBANK และ ADVANC ในวันซื้อขายเดียวกันได้แม่นกว่า no-change baseline อย่างสม่ำเสมอหรือไม่?

- Symbols: `KBANK`, `ADVANC`; decisions and metrics are separate per symbol.
- Timezone: `Asia/Bangkok`.
- Information cutoff: `15:59:00` inclusive by availability time.
- Prediction deadline: `16:00:00` exclusive.
- Output: one float64 prediction of the same-day official raw close, THB, per symbol and SET trading day.
- Historical 1-minute availability uses the frozen `bar_end_assumption`: a bar is usable only when
  `bar_end <= 15:59:00`; live operation must use actual arrival timestamps.
- The MT5/MQL5 source timestamp denotes bar opening time; the v5 gate independently requires
  `bar_end = timestamp + 1 minute`. Therefore the 15:58 bar is eligible at 15:59 and the 15:59
  bar is forbidden. Provider references: `MqlRates` and `CopyTime` in the official MQL5 docs.

## 2. Data, price basis and isolation

The development feature source is the two pinned 1-minute Parquet files under
`data/final_data/master_dataset_1min_&_5min/1m/`. The canonical target and daily-history source
is `data/final_data/master-prices-v1-2/master_prices_v1_2.parquet`, whose release manifest declares
`canonical_price_basis = raw_unadjusted` and covers through `2026-09-04`.

`data_setsmart_reference` is supplementary Phase 2 information only. It is adjusted-price data and
must never be used as the v5 label or official-close history.

- Development scoring window: `2021-01-04` through `2025-08-25`.
- Final test: `2025-08-26` through `2026-09-04`, inclusive.
- The source Parquet files contain development and final rows in the same row group. A trusted
  builder may decode them once solely to write physically separate `development/` and `sealed/`
  files. It must not print sealed values or statistics.
- All normal development loaders reject any path containing a `sealed` component.
- The final test remains locked until the complete Phase 6 freeze and explicit owner authorization.

## 3. Eligibility and exact folds

A symbol-day is scorable only when all of the following hold:

1. it is inside the development scoring window;
2. an official raw close exists for that symbol-day;
3. at least one complete 1-minute bar has `bar_end <= 15:59:00`;
4. at least 20 strictly prior official raw closes exist.

The comparison population is the intersection of scorable dates for both symbols. The first date
and all exact eligible dates are generated from pinned data and frozen in the fold manifest.

- Split family: expanding-window development folds.
- Initial training size: 378 eligible SET sessions.
- Validation folds: 4 contiguous blocks consuming every remaining eligible development date.
- Remainder allocation: one extra date to the earliest validation blocks.
- Purge: `0` days. Same-day features end at the cutoff and each label is the same day's close, so
  adjacent day labels do not overlap. Any later feature with a forward label window must reopen this rule.
- No random split. No final-test date may appear in train or validation.

## 4. Targets and deterministic inverse transforms

Let `C_t` be the official same-day raw close and `L_t` the last eligible 1-minute close at the cutoff.

| ID | Training target | Inverse to price |
|---|---|---|
| `T0_RAW_CLOSE` | `C_t` | `ŷ_price = ŷ` |
| `T1_GAP` | `C_t - L_t` | `ŷ_price = L_t + ŷ` |
| `T2_SIMPLE_RETURN` | `C_t / L_t - 1` | `ŷ_price = L_t(1 + ŷ)` |
| `T3_LOG_RETURN` | `log(C_t / L_t)` | `ŷ_price = L_t exp(ŷ)` |

`T1_GAP` is the engineering reference because zero means no change and the inverse is additive; it
is not claimed to be a literature standard. `T3_LOG_RETURN` is the research-motivated challenger.
All four candidates use identical dates, folds, features and anchors. Primary scoring is always in
price space after inverse transformation.

## 5. Frozen F0 features

`F0_V5_MINIMAL` contains exactly:

| Feature | Frozen definition | Source availability |
|---|---|---|
| `cutoff_price` | last eligible 1m close `L_t` | bar end <= cutoff |
| `previous_official_close` | `C_(t-1)` | strictly prior daily row |
| `previous_day_return` | `C_(t-1)/C_(t-2)-1` | strictly prior daily rows |
| `return_5d` | `C_(t-1)/C_(t-6)-1` | strictly prior daily rows |
| `volatility_20d` | sample SD of the 19 log returns formed by the 20 prior closes | strictly prior daily rows |
| `open_to_cutoff_return` | `L_t/O_t-1`, first eligible 1m open | cutoff-filtered 1m rows |
| `intraday_range` | `(max(high)-min(low))/L_t` | cutoff-filtered 1m rows |
| `realized_volatility` | square root of sum of squared 1m log returns | cutoff-filtered 1m rows |

No imputation, feature selection or winsorization is permitted in Phase 0. A row missing any F0
feature is not scorable; this exclusion must be applied once before every comparator is evaluated.

## 6. Baselines and target-selection anchors

```yaml
baselines:
  B0_NO_CHANGE:
    fit: none
    price_prediction: L_t
    role: primary_comparator
  B1_TRAIN_MEAN:
    fit_scope: training_fold_only
    prediction:
      target_space: arithmetic_mean_of_training_target
      inverse_transform: target_specific
    role: fitted_constant_baseline
  B2_OLS_F0:
    model:
      type: ordinary_least_squares
      intercept: true
      solver: pseudoinverse
      scaling: none
      regularization: none
      feature_selection: none
    features: F0_V5_MINIMAL
    fit_scope: training_fold_only
    role: classical_linear_baseline
anchor_models:
  A0_RIDGE:
    pipeline: StandardScaler -> Ridge
    scaling: train_fold_only
    alpha: 1.0
    hyperparameters: frozen
  A1_EXTRATREES:
    n_estimators: 300
    min_samples_leaf: 5
    max_features: 1.0
    bootstrap: false
    n_jobs: 1
    fold_seeds: [340, 341, 342, 343]
    hyperparameters: frozen
    seeds: frozen
```

`B0` is the primary benchmark. `B1` and `B2` are diagnostic baselines. Ridge and ExtraTrees are
target-selection anchors, not candidates in the later model-family decision.

## 7. Metrics and comparison population

- Primary: pooled out-of-fold price RMSE, per symbol. Pool row-level errors across the four folds;
  do not average fold RMSE values.
- Primary comparator: `B0_NO_CHANGE` on exactly the same rows.
- Secondary: price MAE, median absolute error, mean signed error, P95 absolute error, directional
  accuracy of `sign(C_t-L_t)`, zero-move accuracy, OOS R² versus B0, RMSE skill and coverage/failures.
- `OOS_R2 = 1 - SSE_candidate/SSE_B0`; `RMSE_skill = 1 - RMSE_candidate/RMSE_B0`.
- Score float64 predictions without SET-tick rounding or clipping. Non-finite or missing predictions
  are technical failures; no fallback and no candidate-specific row deletion are allowed.
- Per-fold metrics are mandatory. Paired block bootstrap and Diebold-Mariano tests are supporting
  diagnostics only and cannot override the predeclared primary gate.

## 8. Target-selection rule and hard gates

The 2% threshold is a pre-registered project materiality rule, not a claimed literature standard.
A challenger target may be promoted for one symbol only if, relative to `T1_GAP`:

1. pooled price RMSE improves by at least 2% in both anchors;
2. it wins at least 3 of 4 folds in each anchor;
3. no fold is worse by more than 5% in either anchor;
4. pooled MAE is not worse by more than 1% in either anchor;
5. scoring dates are identical, all gates pass, and the owner approves.

If no challenger passes, freeze `T1_GAP`. If more than one passes, choose the largest geometric mean
RMSE improvement across the two anchors; ties within 0.1 percentage point go to the simpler inverse
in order `T1`, `T2`, `T3`, `T0`. Decisions remain per symbol unless both symbols choose the same target.

Phase 0 cannot close until `PRICE_BASIS`, `TIMESTAMP_SEMANTICS`, `SCORABLE_START`,
`EXACT_FOLD_MANIFEST`, `FINAL_TEST_ISOLATION`, and `RIDGE_TRAIN_ONLY_SCALING` all pass. Any gate
failure invalidates the target-selection run; it is never evidence for `REJECT`.
