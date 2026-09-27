# Task 3 v5 — Phase 0 Frozen Protocol

- Status: `APPROVED_FOR_DEVELOPMENT_RUN`
- Approved by: `big`
- Approval date: `2026-09-10`
- Protocol revision: `5.1-phase0` (adds the DATA READINESS phase; supersedes `5.0-phase0`)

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

## 2.1 DATA READINESS gates (DQ01-DQ10)

No baseline, target screen or later experiment may run until every gate below passes. The run
that produces them is `pipeline.dataquality`; its frozen output is
`registries/scoring_manifest.json`, and every downstream runner must re-derive the population
and compare `eligible_dates_sha256` against that manifest before doing any work.

| Gate | Verifies | Type |
|---|---|---|
| `DQ01` Source contract | pinned path, sha256, symbol, interval, timezone, market, currency, price basis, timestamp semantics, date coverage | HARD |
| `DQ02` Schema and invariants | required columns, nulls, duplicates on `(symbol, bar_start)` and `(symbol, bar_end)`, whole-row duplicates, finiteness, `low <= open,close <= high`, positive prices, non-negative volume | HARD |
| `DQ03` Calendar and session | official calendar identical across symbols, every official session has intraday facts, each session classified | HARD |
| `DQ04` Intraday completeness | bars before the cutoff, longest internal gap, minute fill ratio, whether an outage hits every symbol at once | HARD |
| `DQ05` Cutoff origin quality | `Age_t = 15:59 - bar_end(L_t)` distribution and the eligibility threshold | HARD |
| `DQ06` Label quality | coverage, uniqueness, positivity, tick grid, close inside its own daily range, at-the-close audit sample | HARD |
| `DQ07` Point-in-time | FULL-vs-TRUNCATED equality, future-bar perturbation, same-day label perturbation, rolling windows exclude `t`, no eligible bar after the cutoff | HARD |
| `DQ08` Cross-source alignment | symbol, date, timezone, currency, unit and price basis between the 1-minute feed and the daily label | HARD |
| `DQ09` Feature-history readiness | per-session warm-up flags and `ScorableStart = FirstDate(AllRequiredInputsAvailable)` | HARD |
| `DQ10` Split and population integrity | fold overlap, chronology, containment in development, no final-test date, identical rows across symbols | HARD |

### 2.2 Point-in-time rule for eligibility

A rule may remove a session from the scoring population only when it is computable from
information that exists at 15:59. Anything that needs the official close or the official daily
volume is a diagnostic and never removes a session, because selecting the population with
future information is itself look-ahead.

Point-in-time eligibility rules, frozen:

```yaml
max_origin_staleness_minutes: 15   # Age_t of the cutoff anchor
max_first_bar_lateness_minutes: 30 # first eligible bar_end after 10:01
max_internal_gap_minutes: 30       # longest hole in the continuous session before the cutoff
min_bars_pre_cutoff: 30            # guards degenerate realized volatility and intraday range
```

`max_origin_staleness_minutes` is set from the contract, not from the data: 15:59 -> official
close is roughly a 36-minute horizon, so an anchor more than a quarter of an hour old is a
materially different forecasting problem. Observed staleness is 0-5 minutes on every session
except two, so any threshold from 6 to 25 minutes selects the identical population.

Retrospective diagnostics, report only:

```yaml
min_volume_reconciliation_ratio: 0.90  # intraday volume sum vs official daily volume
volume_field_broken_below: 0.01        # MetaTrader real-volume dropout, not missing trading
```

### 2.3 Session classification

Each symbol-day carries a point-in-time class (`OK`, `STALE_ORIGIN`, `LATE_START`,
`INTERNAL_OUTAGE`, `TOO_FEW_BARS`, `NO_ORIGIN`) and a retrospective class (`NORMAL`,
`SHORT_SESSION_OR_HALT`, `DATA_FAILURE`, `LOW_VOLUME_RECONCILIATION`,
`VOLUME_FIELD_UNRELIABLE`, `NO_INTRADAY`). The project has no point-in-time SET half-day or
halt calendar, so a halt is separated from a feed outage by volume reconciliation: a halted
session still delivers essentially all of the day's official volume before it stops, while an
outage loses volume the official tape recorded. Detection classifies; it never deletes.

## 3. Eligibility and exact folds

A symbol-day is scorable only when all of the following hold:

1. it is inside the development scoring window;
2. an official raw close exists for that symbol-day;
3. at least one complete 1-minute bar has `bar_end <= 15:59:00`;
4. at least 20 strictly prior official raw closes exist;
5. its point-in-time session class is `OK` under the §2.2 rules;
6. every `F0_V5_MINIMAL` feature is present without imputation.

The comparison population is the intersection of scorable dates for both symbols. The first date
and all exact eligible dates are generated from pinned data and frozen in
`registries/scoring_manifest.json`, and the fold manifest is derived from it.

Five of the 1,124 official development sessions fail rule 5 and are excluded:

| Session | Point-in-time class | Retrospective class | What happened |
|---|---|---|---|
| `2021-03-31` | `STALE_ORIGIN` (26 min) | `DATA_FAILURE` | feed stops at 15:33; only 34% (KBANK) of the day's official volume arrives |
| `2021-04-01` | `NO_ORIGIN` | `DATA_FAILURE` | 4 bars all day, none before the cutoff |
| `2021-04-02` | `LATE_START+INTERNAL_OUTAGE` | `DATA_FAILURE` | feed resumes at 10:37; the session open is missing |
| `2022-04-18` | `LATE_START+INTERNAL_OUTAGE` | `DATA_FAILURE` | feed starts at 11:25; 44-62% of official volume |
| `2025-03-28` | `STALE_ORIGIN+INTERNAL_OUTAGE` (112 min) | `SHORT_SESSION_OR_HALT` | trading halted at 14:07; 99.96% of official volume already recorded |

The 2025-03-28 exclusion is the only one that changes the scored rows: a halted session sets the
official close at 14:07, so its gap is zero by construction and would flatter `B0_NO_CHANGE`
on a horizon the contract does not describe.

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

**Frozen 2026-09-10: `T1_GAP` for both symbols** (`registries/target_manifest.json`). No
challenger passed the 2% gate; `T1`, `T2` and `T3` fell inside the 0.1 percentage point tie
band, so the pre-registered tie-break took the simplest inverse. Their price predictions agree
at `r = 1.00000` with a mean absolute difference under one twenty-fifth of a tick, so `T2` and
`T3` are recorded as indistinguishable rather than beaten. `T0_RAW_CLOSE` is rejected on merit:
a level target on a trending series costs 5% (Ridge) to 868% (ExtraTrees, ADVANC) in pooled RMSE.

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
    features: F0_V5_MINIMAL          # revision 5.2 runs this on F0_V52_SCALE_FREE;
                                    # the config is the machine-read source of truth
                                    # (configs/phase0_v52.yaml), see 06_V52_REVISION.md §1.1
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

Phase 0 cannot close until `PRICE_BASIS`, `TIMESTAMP_SEMANTICS`, `DATA_READINESS`,
`SCORABLE_START`, `EXACT_FOLD_MANIFEST`, `FINAL_TEST_ISOLATION`, `COMPARISON_POPULATION` and
`RIDGE_TRAIN_ONLY_SCALING` all pass. The runner derives `status` from the gates and raises on
any failure, so a run that reports `PASS` has actually evaluated every gate. Any gate failure
invalidates the target-selection run; it is never evidence for `REJECT`.

## 9. Known limitations carried into Phase 1

1. `realized_volatility` is an unnormalised sum of squared 1-minute log returns, so it scales
   with the number of eligible bars, which ranges from 120 to 279 across sessions. Phase 3 must
   decide whether to normalise it before treating it as a volatility feature.
2. The MetaTrader real-volume field is all zero on 13 symbol-days and implausibly small on 28
   more, all in 2021-2022. `F0_V5_MINIMAL` uses no volume feature, so Phase 0 is unaffected, but
   the `F3` liquidity family in Phase 3 must gate on this field before using it.
3. Daily history before the 2021-01-01 seam comes from `yahoo_chart` rather than SETSMART. The
   seam is continuous in level and on the SET tick grid, so the raw-unadjusted basis holds
   across it, but the earliest 2021 sessions build `volatility_20d` and `return_5d` from
   pre-seam rows.
4. `zero_move_accuracy` requires a prediction to equal the cutoff price exactly, which a
   continuous model never does. It is meaningful only after tick rounding and is reported as a
   diagnostic, not used in any gate.

## 10. M4 amendment — model comparison (revision 5.2)

Added 2026-09-10, before the first M4 fit, under the approval recorded in
`experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md`. It amends nothing that an earlier
accepted run relied on; Phase 0, M1, M2 and M3 keep the text they were run against.

### 10.1 Anchors may be candidates in M4

§6 says Ridge and ExtraTrees are "target-selection anchors, not candidates in the later
model-family decision". For M4 that restriction is lifted with one separation kept: the
frozen anchor procedures `A0_RIDGE` and `A1_EXTRATREES` continue to run unchanged as
references (`ANCHOR_A0_RIDGE`, `ANCHOR_A1_EXTRATREES`) and cannot be finalists, while
`A01_RIDGE`, `A03_ET` and `A04_RF` are separately registered M4 candidates fitted on
standardized targets. A reference and a candidate that share an estimator are two
different procedures and are reported as such.

### 10.2 Target standardization for candidates

Every M4 candidate regressor learns `y_std = (r - mu_train) / sd_train` where `r` is
`T3_LOG_RETURN` and both statistics come from permitted training rows only, using the
population standard deviation. The transform is undone before the §4 price inverse.
A zero training standard deviation is a technical failure, not a result. Reference and
anchor reproduction keep their original, unstandardized procedure.

### 10.3 Track B lagged representation

Track B candidates read the last 20 **eligible sessions** of the same 11 point-in-time
features, in date order, as a `(20, 11)` window ending on the scored session. A timestep
is an eligible session, not a calendar day, and no padded, imputed or newly acquired
pre-development row is introduced. The first 19 sessions are context-only and cannot be
supervised endpoints, so Track B trains on 359/545/730/915 endpoints against Track A's
378/564/749/934 rows. All 741 scoring rows keep a full window, so the scoring population
is unchanged. This is a representation and training-procedure change; an A-versus-B score
difference is a difference between complete procedures, not an architecture effect.

Track B feature statistics are fitted from each distinct training context row once, never
from repeated overlapping windows and never from validation context. Target statistics
use supervised training endpoints only.

### 10.4 Hurdle auxiliary label

`A10_HURDLE` adds the auxiliary label `z_t = 1[C_t != L_t]`, taken from raw prices with
no rounding and no tuned near-zero band. It is a training label for the classifier stage
only. It never selects a validation route, never filters scoring rows and never enters a
gate. The procedure needs both classes and at least 32 moving training rows in a fold; if
that preflight fails the procedure is ineligible for that cell and the counts are
reported, with no silent substitution of a one-stage model. Inference undoes target
scaling before mixing: `r_hat = sigmoid(logit) * unscaled(m_hat)`.

### 10.5 M4 finalist rule

The Phase 0 and M3 gates do not carry into M4. A candidate is eligible only if, against
`B0_NO_CHANGE` on identical rows, it has strictly lower pooled price RMSE, strictly lower
fold RMSE in at least 3 of 4 folds, no fold RMSE degradation above 5%, and pooled MAE
degradation no greater than 1%. Sequence candidates additionally require pooled RMSE
strictly below the matched flattened-history MLP. Ties within `0.001 * r_min` break by the
predeclared simplicity order in `configs/phase4_v52.yaml`; a second finalist must come
from a different registered family and satisfy `RMSE <= 1.01 * r_min`. At most two
finalists per symbol in total. No eligible candidate means no advancement to M5.

### 10.6 Execution environment

All M4 fits run on CPU with one execution thread. `OMP_NUM_THREADS=1` is set before any
OpenMP-linked import, both because the plan asks for single-threaded execution and
because this environment cannot hold two OpenMP runtimes in one process without a
segfault or a deadlock. Torch runs with deterministic algorithms enabled and one thread.
Reproducibility is claimed only within the pinned environment recorded in each run manifest.

## 11. M5 amendment — constrained tuning after no finalists (revision 5.2)

Approved by the owner on 2026-09-11 before the first M5 fit. The plan of record is
`14_M5_TUNING_PLAN.md`, with preregistration
`experiment_specs/EXP_M5_CONSTRAINED_TUNING_V52.md` and machine values in
`configs/phase5_v52.yaml`.

### 11.1 Provisional research entrants

M4 remains closed with no finalists. For this bounded continuation only,
`A01_RIDGE` and `A03_ET` enter as provisional research procedures for each symbol;
they are not retrospectively relabelled M4 finalists. This is an explicit exception
to the ordinary M5 entry gate and was motivated by already-observed development
results. M5 evidence is therefore adaptive development evidence, not a fresh
confirmation of the family choice.

### 11.2 Tuned procedure and search

The complete prediction procedure is
`p_final = L_t + lambda * (p_base - L_t)`, where `p_base` is the price reconstructed
from the fitted T3 model. `lambda` is selected from
`[0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00]`. Zero is an explicit B0-only selection
outcome rather than a fallback for a technical failure.

Ridge searches seven fixed alpha values; ExtraTrees searches the twelve fixed
combinations of leaf size, depth and feature fraction recorded in the config.
No feature, target, scoring row, imputation, rounding, clipping, sample weight,
new model family or adaptive trial extension is permitted.

### 11.3 Nested chronological selection

Each original outer training prefix receives three expanding inner validation
blocks after an initial 189-session training prefix. Hyperparameters and lambda
are selected using inner OOF predictions only. The selected base model is refit on
the full outer training prefix and evaluated once on that fold's outer validation
block. Outer labels cannot change the fold's selected settings or predictions.

A nonzero inner setting is feasible only when it beats inner B0 in pooled price
RMSE, wins at least two of three inner blocks, has no inner-block RMSE degradation
above 5%, and has pooled MAE degradation no greater than 1%. If none is feasible,
the outer fold selects B0. Full-development calibration applies the identical
selection algorithm after outer eligibility is established.

### 11.4 Outer decision and terminal outcomes

The four M4 outer gates remain unchanged: strict pooled price-RMSE improvement
against B0, wins in at least three of four folds, no fold degradation above 5%,
and pooled price-MAE degradation no greater than 1%. An eligible procedure may
be proposed as champion per symbol, with a 0.1% practical tie and Ridge before
ExtraTrees. If neither procedure passes, record `NO_ELIGIBLE_CHAMPION` and do not
advance that symbol to M6. If full-development calibration selects B0, record
`NO_NONZERO_CALIBRATED_MODEL` and withhold M6 readiness.

The final test remains locked. Trial history, selection records, predictions,
fit counts, failures and deterministic reproduction are mandatory evidence.

## 12. M6 amendment — ablation, sensitivity and robustness (revision 5.2)

Approved by the owner on 2026-09-11 before the first M6 fit. The plan of record is
`16_M6_ROBUSTNESS_PLAN.md`, with preregistration
`experiment_specs/EXP_M6_ROBUSTNESS_V52.md` and machine values in
`configs/phase6_v52.yaml`.

### 12.1 Complete-procedure variations

M6 evaluates the accepted nested `M5_RIDGE` procedure, separately per symbol. Eight
variations rerun the entire inner-selection and outer-refit procedure: T0, T1 and T2
with full F0+F1, plus T3 with all F1 removed and with each of the four F1 variables
removed individually. Pinned M5 T3/F0+F1 predictions remain the reference. Full-
development calibration values may not be used to reconstruct historical outer
predictions.

Four local policies perturb each outer fold's inner-selected setting by one registered
alpha or lambda grid step. Alpha policies refit on that fold's outer training prefix;
lambda policies reuse its base prediction. They are diagnostics and cannot be promoted.

### 12.2 Freeze gates

The pinned candidate must retain all four M5 B0 gates. It must beat the F0-only
procedure in pooled RMSE and in at least three of four outer folds. Freeze is withheld
when any individual feature removal, alternate target, or local hyperparameter policy
both passes the four B0 gates and improves pooled RMSE by at least 1% over pinned M5.
This is a project materiality threshold, not a literature constant.

Volatility regimes use Q25/Q75 learned only from each outer training prefix. The
cutoff-price regimes are below 200 THB and at least 200 THB. A point-in-time regime
with at least 50 pooled validation rows blocks freeze when candidate RMSE exceeds B0
by more than 5%. Calendar-year and label-defined zero/move-direction slices are report
only. Slice definitions and support rules cannot change after results are read.

### 12.3 Technical and operational gates

Every variation must cover the same 741 outer rows per symbol with finite predictions.
All target inverses, train-only scaling, label/feature perturbation boundaries,
chronology, pinned inputs, serialization within `1e-12`, fit accounting, provenance,
final-test isolation and deterministic reproduction must pass. Thirty evenly spaced
local two-symbol replays must each complete feature-to-prediction work within five
seconds; provider network arrival is outside this local gate. Operational failures
fail closed and cannot silently use B0.

The maximum is 1,424 physical fits per pass and 2,848 across primary plus reproduction.
No adaptive retry or extension is permitted. Passing M6 creates a freeze-eligible
candidate only; MF approval and the single final-test opening remain separate decisions.

## 13. MF implementation contract — final freeze (revision 5.2)

Approved for implementation and development-only verification on 2026-09-11. The
plan of record is `18_MF_FINAL_FREEZE_PLAN.md`; sealed access remains prohibited.

The proposed final system loads the exact M5 full-development calibrated Ridge states:
KBANK alpha 10 and ADVANC alpha 100, both with price-space lambda 0.10. It uses T3,
D0 and the registered F0+F1 order. The fitted state, scalers and settings remain static
through the final period. Earlier final-period observations may enter later dates'
point-in-time feature history, but no final label may refit or alter the model.

Prediction and evaluation are separate stages. Predictions for the complete frozen
population are persisted and hashed before official-close labels are joined. The final
report uses the metrics and slices frozen in the MF plan, has no performance pass gate,
and cannot initiate tuning or a retry. A technical failure is retained and reported;
there is no silent B0 fallback.

MF implementation and dry runs must reject sealed paths. M7 additionally requires a
`FROZEN` final-system manifest and a single-use authorization whose run ID and manifest
SHA-256 match the exact command. MF acceptance and M7 opening are separate owner actions.
