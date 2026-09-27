# Task 3 v5.2 — M6 Ablation, Target Sensitivity and Robustness Plan

- Status: `DRAFT_FOR_OWNER_REVIEW`; written `2026-09-11`; **not authorized to run**.
- Parent: accepted [M5 tuning result](15_M5_TUNING_REPORT.md).
- Proposed revision: `m6-robustness-v52`; not yet an experiment-registry entry.
- Candidate: the complete nested `M5_RIDGE` selection-and-refit procedure, separately per symbol.
- Final calibrated deployment proposal: KBANK alpha 10 / lambda 0.10;
  ADVANC alpha 100 / lambda 0.10.
- Final test: `LOCKED_NOT_READ`. No sealed data or embargoed v1–v3 result is used.
- Research basis: [M6 methods research](studies/M6_METHODS_RESEARCH.md).

## 1. Purpose and decision boundary

M6 asks whether the small M5 gain is explainable, survives predeclared perturbations,
and is operationally reproducible enough to enter the final-freeze checkpoint.
It does not search for another champion, add a feature, switch target, relax a gate,
or optimize a reported slice.

The evaluated candidate is the **whole nested procedure**: within every outer
training prefix, three inner expanding folds select Ridge alpha and price-space
shrinkage lambda, then Ridge is refit on the full outer training prefix. M6 must
rerun that procedure for each permitted variation. It must not apply the alpha and
lambda calibrated on all 1,119 development rows retrospectively to earlier outer
folds; that would use later development labels in an earlier decision.

M5 family admission and shrinkage were informed by M4 outcomes. M6 remains adaptive
development evidence even with correct nesting. It can qualify a fixed procedure
for one untouched final test; it cannot turn reused development evidence into an
independent confirmation.

## 2. Frozen contracts

The following cannot change during M6:

| Contract | Frozen value |
|---|---|
| Symbols | KBANK and ADVANC, fit and decide separately |
| Working target | `T3_LOG_RETURN`; alternatives are sensitivity diagnostics only |
| Output | Same-day official raw close in THB |
| Cutoff / deadline | 15:59 inclusive / before 16:00, Asia/Bangkok |
| Information | D0 target-stock-only; existing physical development snapshots |
| Full feature pool | Frozen 7 F0 + 4 F1 columns in their registered order |
| Population | 1,119 eligible sessions; 741 original outer scoring rows per symbol |
| Outer folds | Training 378/564/749/934; validation 186/185/185/185 |
| Inner selector | Initial 189 sessions; three expanding validation blocks |
| Ridge search | alpha `[0.001, 0.01, 0.1, 1, 10, 100, 1000]` |
| Shrinkage | price mixture; lambda `[0, .05, .10, .25, .50, .75, 1]` |
| Base comparator | `B0_NO_CHANGE` on identical rows |
| Primary metric | Pooled row-level price RMSE, separately per symbol |
| Missing/output policy | Fail closed; no imputation, rounding, clipping or silent fallback |

Pin the M5 primary predictions, metrics, selections, verification and manifest by
SHA-256 in the future M6 config. Recompute their metrics from rows before using them
as the full-model reference. Do not refit T3/F0+F1 merely to create a new result.

## 3. Registered M6 questions

| ID | Question | Role |
|---|---|---|
| Q1 | Does accepted F1 add value to the complete M5 procedure? | Freeze gate |
| Q2 | Is the result driven by one F1 variable whose removal improves it materially? | Unresolved-design gate |
| Q3 | Would another retained target produce a materially stronger eligible procedure? | Unresolved-target gate |
| Q4 | Is the inner-selected Ridge/shrinkage choice locally fragile? | Unresolved-hyperparameter gate |
| Q5 | Does the accepted procedure show large harm in a predeclared point-in-time regime? | Robustness-harm gate |
| Q6 | Are error, serialization, cutoff replay and provenance checks clean? | Technical/operational gate |

There is no interaction experiment. M2 and M3 left no approved `PARK` family;
every unused data/feature family was `REJECT` or `DATA_UNAVAILABLE`. Adding an
interaction would reopen the research tree and needs a separate revision.

## 4. Feature ablations

All feature ablations use T3 and repeat the complete M5 nested Ridge procedure.

| ID | Input |
|---|---|
| `ABL_F1_ALL` | F0 only: remove all four F1 variables |
| `ABL_F1_OPENING30` | Remove `opening30_return` only |
| `ABL_F1_LAST30` | Remove `last30m_return` only |
| `ABL_F1_CLOSE_POSITION` | Remove `close_position_20d` only |
| `ABL_F1_CUTOFF_POSITION` | Remove `cutoff_position_in_session_range` only |

`ABL_F1_ALL` tests whether the accepted family adds incremental value to the final
procedure. Individual removals diagnose redundancy and fragility; they do not select
a smaller feature set or establish causal feature importance.

### Feature gates

1. `F1_INCREMENTAL_VALUE`: the pinned full procedure has strictly lower pooled
   price RMSE than `ABL_F1_ALL` and lower RMSE in at least 3 of 4 outer folds,
   separately per symbol. Failure blocks final freeze for that symbol.
2. `FEATURE_SET_UNRESOLVED`: block freeze if an individual-removal procedure both
   passes the original four B0 gates and lowers pooled RMSE by at least 1% relative
   to the pinned full procedure. The threshold is a project materiality rule;
   meeting it does not automatically promote the ablation.
3. All other individual-ablation comparisons are report-only. Do not remove a
   feature because its ablation ranks first inside a sub-1% band.

## 5. Target sensitivity required by policy

Use the full F0+F1 pool and rerun the complete nested Ridge procedure for:

- `T0_RAW_CLOSE`
- `T1_GAP`
- `T2_SIMPLE_RETURN`

Use pinned M5 predictions for `T3_LOG_RETURN`. Every target uses its registered
deterministic price inverse before the common shrinkage formula
`p_final = L + lambda * (p_base - L)` and price-space scoring. Keep identical rows,
folds, search values and gates. T0 remains a required negative-control sensitivity
despite its known mismatch with scale-free inputs.

`TARGET_CHOICE_UNRESOLVED` blocks final freeze if an alternate target both passes
the original four B0 gates and improves pooled price RMSE by at least 1% relative
to pinned T3, separately per symbol. It does not switch the working target.
Sub-1% differences and failures are retained and reported. Any target change after
this diagnostic requires a new approved revision and repetition of affected stages.

## 6. Local hyperparameter neighborhood

For pinned T3/F0+F1 only, evaluate four one-factor-at-a-time perturbation policies
around the setting selected inside each M5 outer fold:

- `HP_ALPHA_LO` and `HP_ALPHA_HI`: move alpha down or up one registered grid value,
  refit on that outer training prefix, and retain the fold's selected lambda;
- `HP_LAMBDA_LO` and `HP_LAMBDA_HI`: retain the fold's selected-alpha base prediction
  and move lambda down or up one registered grid value without another model fit.

All accepted M5 settings have both neighbors. Do not score a cross-product grid,
search farther away, choose a neighbor, or alter full-development calibration. Pool
each relative policy across the four outer folds and report the original four B0
gates plus its difference from pinned M5.

`HYPERPARAMETER_CHOICE_UNRESOLVED` blocks freeze if a neighbor policy both passes the
original B0 gates and lowers pooled RMSE by at least 1% relative to pinned M5. This
uses outer labels only as a prespecified robustness diagnostic; it cannot promote
the neighbor. Other neighborhood results are report-only.

## 7. Error and regime diagnostics

Use pinned M5 outer predictions. No diagnostic may alter rows, predictions,
hyperparameters or the champion decision.

Report overall and per outer fold: RMSE, MAE, OOS R², median/P95 absolute error,
mean signed error, directional accuracy, zero-move accuracy and error in SET ticks.
Implement the tick table locally in v5 from its approved source; do not import v3 code.

Predeclare these slices:

| Slice | Construction | Gate role |
|---|---|---|
| Volatility | Low `<=Q25`, middle, high `>=Q75`; thresholds fitted on each outer training prefix from point-in-time `volatility_20d` | Harm gate |
| Cutoff price band | `<200` and `>=200`, using cutoff price known at prediction time | Harm gate when supported |
| Calendar year | Validation trade year | Report only |
| Zero/moving close | `C_t == L_t` versus moving; retrospective label | Report only |
| Move direction | negative, zero, positive official gap; retrospective label | Report only |

For a point-in-time regime with at least 50 pooled validation rows, set
`REGIME_HARM` if candidate RMSE exceeds B0 RMSE by more than 5%. Any such flag blocks
freeze pending interpretation; no threshold or slice may be changed after results.
Slices below 50 rows remain visible with `INSUFFICIENT_SUPPORT` and cannot pass or fail.
If B0's slice RMSE is zero, report absolute errors and mark the ratio undefined.

The regime threshold is diagnostic and deliberately coarse. Four outer folds are
not four independent replications, and label-defined slices cannot justify live routing.

## 8. Conditional uncertainty and search-history disclosure

Reuse or exactly reproduce the paired circular moving-block bootstrap from M5 for
the pinned champion: 2,000 replicates, block lengths 5/10/20 within each outer fold,
seed 5340. Report 95% percentile intervals for RMSE improvement, MAE harm and mean
paired squared-loss gain. Hash equality with M5 is required if no prediction changed.

These are conditional intervals for fixed stored predictions. They do not adjust
for adaptive M0–M6 selection or supply a new promotion gate. Maintain a research
ledger counting all prior and M6 alternatives. Do not add Deflated Sharpe Ratio,
PBO, SPA or Reality Check as a price-regression pass criterion without a separately
specified trading return or loss-panel question.

Ridge with the `svd` solver and the deterministic selector has no stochastic model
seed. A multi-seed study would repeat identical arithmetic and is marked
`NOT_APPLICABLE_BY_CONSTRUCTION`. Same-environment bit-identical reproduction is
still required; it tests implementation determinism rather than statistical stability.

## 9. Operational and leakage audit

The future M6 runner must repeat every M5 integrity check and add:

- Outer-label perturbation: changing an outer validation label cannot change that
  fold's selected alpha, lambda or prediction.
- Inner-validation feature perturbation cannot change any fitted train scaler.
- Target and inverse round-trip checks for all T0–T3 runs.
- Serialization round-trip: loading the calibrated Ridge/scalers reproduces the
  original full-development prediction within `1e-12`.
- Exact lambda endpoints and price-space mixture semantics.
- No timestamp after 15:59, final-test path or embargoed result enters the process.
- Every variation produces 741 finite outer predictions on identical dates.
- Full trial/failure ledger and fit accounting; no adaptive retry.

Run 30 local two-symbol cutoff replays on predeclared evenly spaced development
dates using the calibrated model and normal feature path. Record cold and warm
wall time on the pinned machine. `LOCAL_REPLAY_LATENCY` passes when the maximum
feature-to-prediction time is at most 5 seconds for the joint two-symbol replay.
This leaves operational margin inside the 60-second deadline but excludes provider
network arrival time, so it is not a guarantee of live end-to-end latency.

The operational failure policy remains fail closed. M6 cannot introduce B0 as a
technical fallback because that would change production and evaluation behavior.
Any desired fallback needs a separate approved policy before final freeze.

## 10. Freeze-eligibility rule

A symbol is eligible to enter `MF` only when all of the following hold:

1. Pinned M5 Ridge still satisfies the original four B0 gates on 741 rows.
2. `F1_INCREMENTAL_VALUE` passes.
3. None of `FEATURE_SET_UNRESOLVED`, `TARGET_CHOICE_UNRESOLVED` or
   `HYPERPARAMETER_CHOICE_UNRESOLVED` is raised.
4. No supported point-in-time slice raises `REGIME_HARM`.
5. Every data, leakage, chronology, coverage, numerical, serialization,
   provenance, budget, reproduction and local-replay gate passes.
6. No unresolved issue could change the final procedure or final-test interpretation.

Individual ablation rankings, retrospective slices, conditional intervals and
alternate-target values cannot override these rules. Failure produces a terminal
M6 outcome for that symbol and keeps the final test locked. Continuing development
requires a new preregistered revision; do not extend this M6 budget.

Passing produces a **freeze-eligible candidate**, not an automatic freeze or test
authorization. MF must separately pin the final calibration, code/config/data/
environment hashes, execution command, failure policy and report template. The
owner must then approve both the immutable manifest and one final-test opening.

## 11. Experiment budget

One base Ridge setting fitted on three inner folds plus one possible outer refit
uses at most 22 fits per outer fold. B0-only inner outcomes omit the outer refit.

| Work per pass | Maximum fits |
|---|---:|
| Three alternate targets × 2 symbols × 4 outer folds × (7×3 inner + 1 outer) | 528 |
| Five feature ablations × 2 symbols × 4 outer folds × (7×3 inner + 1 outer) | 880 |
| Two adjacent-alpha policies × 2 symbols × 4 outer folds × 1 outer refit | 16 |
| Pinned T3/F0+F1 reference, diagnostics, bootstrap and replay | 0 research fits |
| Maximum per pass | **1,424** |
| Primary + identical reproduction | **2,848** |

M6 adds 24 variation×symbol cells to the disclosed 162 cells through M5: 16 from
the eight nested target/ablation variants and eight from the four neighborhood
policies, producing 186 cumulative cells under the project's existing convention.
Separately disclose 672 inner fits and at most 40 outer refits per symbol per pass
(1,344 inner fits plus at most 80 outer refits across both symbols), 2,848 maximum
physical fits across both passes, every scored lambda alternative, and the complete
M0–M6 research history. Cached base predictions may score all lambda values without
extra fits.

No calibration fit is allowed for an alternate target or ablated feature set because
none can be promoted inside M6. Final calibrated T3/F0+F1 models remain the accepted
M5 proposals and are only audited here.

## 12. Proposed artifacts and implementation

After approval, create a preregistration, machine config, callable robustness runner
and focused tests. Reuse the audited M5 nested selector, estimators, target transforms,
features and metric functions. Generated evidence goes to two new immutable ignored
directories and includes:

- predictions for every target/ablation variation;
- metrics and comparisons against B0 and the pinned full procedure;
- inner selections and complete trial ledger;
- feature/target decisions and regime diagnostics with support counts;
- error/tick metrics, uncertainty, replay timing and serialization checks;
- technical failures, coverage, verification and environment/code/input hashes;
- a final-candidate registry and draft final-test read/evaluation plan.

Tests must cover gate boundaries, no-promotion semantics, outer-label invariance,
train-only scaling, target round trips, exact rows, slice construction/support,
tick conversion, serialization and deterministic reproduction. Run targeted tests,
the repository CI suite, `git diff --check` and full working-tree review before fitting.

## 13. Approval scope

Owner approval must cover the eight exact nested variants, four neighborhood policies,
the nested rerun policy, the
1% unresolved-design/target/hyperparameter thresholds, F1 incremental gate, regime definitions
and 5%/50-row harm rule, operational replay gate, terminal outcomes, and maximum
2,848-fit budget. Protocol/config/spec must be frozen consistently before the first fit.

Approval of M5 does not supply this authorization. Until M6 scope is accepted,
M6 remains `NOT_STARTED / NOT_READY` and final test remains `LOCKED_NOT_READ`.
