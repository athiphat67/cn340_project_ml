# Task 3 v5.2 — M5 constrained tuning report

- Status: `ACCEPTED` — owner accepted `M5_RIDGE` for both symbols on `2026-09-11`.
  Report date `2026-09-11`.
- Plan: [14_M5_TUNING_PLAN.md](14_M5_TUNING_PLAN.md).
- Preregistration: [EXP_M5_CONSTRAINED_TUNING_V52.md](experiment_specs/EXP_M5_CONSTRAINED_TUNING_V52.md).
- Runs: primary `m5-tuning-run-a-20260911`, reproduction `m5-tuning-run-b-20260911`.
- Run validity: both `PASS`; reproduction evidence is bit-identical.
- Final test: `LOCKED_NOT_READ`.

## 1. Headline

The complete nested selection procedure proposes `M5_RIDGE` as champion for both
KBANK and ADVANC. It passes the unchanged four outer gates on both symbols. The
selected procedure gives up most of the unshrunk M4 Ridge RMSE gain in exchange
for bringing pooled MAE harm below the original 1% limit.

This is adaptive development evidence. M4 results motivated both the provisional
families and benchmark shrinkage; nested inner selection prevents outer labels from
selecting each outer fold's settings, but it does not erase the earlier use of these
development dates. The owner accepted both proposed champions on 2026-09-11.
M6 may be planned, but its scope and gates require approval before any robustness fit.

## 2. Outer results and gates

Positive RMSE percentages are improvements over `B0_NO_CHANGE`. MAE percentages
are degradation, so smaller is better.

| Symbol | Procedure | Price RMSE | vs B0 | Fold wins | Worst fold | Price MAE | MAE harm | Eligible |
|---|---|---:|---:|---:|---:|---:|---:|---|
| KBANK | `M5_RIDGE` | 0.491590 | +0.328% | 4/4 | −0.117% | 0.343111 | +0.691% | **Yes** |
| KBANK | `M5_ET` | 0.492089 | +0.227% | 2/4 | +0.124% | 0.342702 | +0.571% | No: fold wins |
| ADVANC | `M5_RIDGE` | 1.024028 | +0.540% | 4/4 | −0.374% | 0.721767 | +0.532% | **Yes** |
| ADVANC | `M5_ET` | 1.021418 | +0.794% | 3/4 | +0.169% | 0.733831 | +2.212% | No: MAE |

The predeclared outer rule requires strict pooled RMSE improvement, at least 3/4
fold wins, no fold degradation above 5%, and pooled MAE degradation at most 1%.
Only `M5_RIDGE` clears all four for each symbol.

### Fold price RMSE

| Symbol / procedure | Fold 1 | Fold 2 | Fold 3 | Fold 4 |
|---|---:|---:|---:|---:|
| KBANK B0 | 0.505348 | 0.402694 | 0.495929 | 0.556291 |
| KBANK `M5_RIDGE` | **0.504755** | **0.400588** | **0.493079** | **0.555155** |
| ADVANC B0 | 0.722153 | 0.857400 | 1.094211 | 1.337606 |
| ADVANC `M5_RIDGE` | **0.714900** | **0.854198** | **1.090090** | **1.329816** |

## 3. What shrinkage changed

| Symbol | Procedure | RMSE | MAE | OOS R² vs B0 |
|---|---|---:|---:|---:|
| KBANK | B0 | 0.493206 | 0.340756 | 0.0000 |
| KBANK | unshrunk M4 Ridge | 0.490863 | 0.365902 | 0.0095 |
| KBANK | nested tuned/shrunk Ridge | 0.491590 | 0.343111 | 0.0065 |
| ADVANC | B0 | 1.029589 | 0.717949 | 0.0000 |
| ADVANC | unshrunk M4 Ridge | 1.008408 | 0.760473 | 0.0407 |
| ADVANC | nested tuned/shrunk Ridge | 1.024028 | 0.721767 | 0.0108 |

This trade-off is the intended question of M5-R. The procedure retains a small
positive squared-error gain while reducing the observed MAE harm from 7.38% to
0.69% for KBANK and from 5.92% to 0.53% for ADVANC. The result does not imply that
shrinkage dominates the unshrunk model under every loss function.

## 4. Settings selected without outer labels

Each outer fold selected hyperparameters and lambda from three expanding inner
validation blocks inside that fold's training prefix.

| Symbol | Outer fold | Ridge alpha | Lambda |
|---|---:|---:|---:|
| KBANK | 1 | 10 | 0.10 |
| KBANK | 2 | 10 | 0.10 |
| KBANK | 3 | 10 | 0.10 |
| KBANK | 4 | 10 | 0.10 |
| ADVANC | 1 | 100 | 0.25 |
| ADVANC | 2 | 10 | 0.05 |
| ADVANC | 3 | 100 | 0.05 |
| ADVANC | 4 | 100 | 0.10 |

The KBANK Ridge selection is stable across all outer folds. ADVANC consistently
chooses strong shrinkage but its selected alpha and lambda vary, so M6 should treat
hyperparameter sensitivity as material rather than claim a single stable optimum.

KBANK ExtraTrees selected B0 in outer fold 2 because no nonzero inner setting met
all feasibility gates. This is the registered B0-only selection outcome, not a
technical fallback. Every other outer family/fold selected a nonzero setting.

## 5. Full-development calibration

After outer eligibility was fixed, the same three-inner-fold algorithm calibrated
the proposed full-development procedure:

| Symbol | Family | Selected setting | Lambda | Calibration outcome |
|---|---|---|---:|---|
| KBANK | Ridge | alpha 10 | 0.10 | `NONZERO_MODEL` |
| ADVANC | Ridge | alpha 100 | 0.10 | `NONZERO_MODEL` |

Both calibration selections meet the registered inner gates. The serialized models
are proposals for M6/MF evidence; they are not final deployed models and the final
test remains locked.

## 6. Conditional uncertainty diagnostics

The paired circular block bootstrap preserves candidate/B0 pairing inside each
outer fold. Across block lengths 5, 10 and 20 sessions, all descriptive 95% intervals
for Ridge RMSE improvement are positive:

| Symbol | RMSE-improvement interval range across block choices | MAE-harm interval range |
|---|---:|---:|
| KBANK | +0.149% to +0.537% | +0.427% to +0.976% |
| ADVANC | +0.282% to +0.795% | +0.208% to +0.893% |

These intervals are conditional on the selected predictions. They do not correct
for the full adaptive M0–M5 research history, establish post-selection significance,
or override the four gates.

## 7. Integrity, budget and reproduction

Both runs pass every registered verification gate:

- Frozen feature and information registries match their pinned SHA-256 values.
- The 1,119-session population and exact 11-column F0+F1 input are unchanged and finite.
- Full-vs-truncated, future-bar perturbation and same-day-label perturbation checks pass.
- Inner blocks match 63/63/63, 125/125/125, 187/187/186 and 249/248/248;
  calibration uses 310/310/310.
- Every outer procedure/reference has 741 finite predictions; no imputation,
  rounding, clipping, candidate-specific row deletion or technical failure occurred.
- The pinned M4 reference artifact and its locked-final-test manifest match.
- Each pass used 515 physical fits, below the approved maximum of 546.
- Predictions, inner predictions, metrics, comparisons, trial ledger, selections,
  calibration and uncertainty artifacts are bit-identical across the two runs.
- Loaded paths contain only the three physically separated development snapshot files.

Same-seed reproduction establishes determinism in the pinned environment. It is
not independent evidence of statistical stability. M6 reviews local alpha/lambda
sensitivity; a multi-seed sweep is inapplicable to deterministic Ridge `solver="svd"`.

## 8. Owner decision — accepted 2026-09-11

The owner accepted `M5_RIDGE` as the proposed champion for KBANK and ADVANC and
authorized preparation of an M6 robustness, target-sensitivity and ablation plan.
The M6 entry record preserves these qualifications:

1. Family admission and the shrinkage question were informed by M4 development results.
2. Gains over B0 are positive and consistent by fold, but small: 0.33% and 0.54% RMSE.
3. The procedure deliberately accepts a measured MAE harm below the frozen 1% limit.
4. ADVANC's inner-selected hyperparameters vary across outer folds.

M5 is `DONE + READY + PROMOTE`. This acceptance does not approve M6 experiment
values or open the final test; both remain later decisions.

## 9. Artifacts

Primary: `artifacts/task3/v5_2/m5-tuning-run-a-20260911/`.
Reproduction: `artifacts/task3/v5_2/m5-tuning-run-b-20260911/`.
Each immutable directory contains outer and inner predictions, full trial ledger,
selection records, metrics, comparisons, calibration, serialized calibrated models,
uncertainty diagnostics, coverage, verification, candidate registry and run manifest.
