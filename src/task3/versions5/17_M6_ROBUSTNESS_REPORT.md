# Task 3 v5.2 — M6 robustness report

- Status: `ACCEPTED` — owner accepted both freeze-eligible candidates on `2026-09-11`.
  Report date `2026-09-11`.
- Plan: [16_M6_ROBUSTNESS_PLAN.md](16_M6_ROBUSTNESS_PLAN.md).
- Preregistration: [EXP_M6_ROBUSTNESS_V52.md](experiment_specs/EXP_M6_ROBUSTNESS_V52.md).
- Runs: primary `m6-robustness-run-a-20260911`, reproduction
  `m6-robustness-run-b-20260911`.
- Run validity: both `PASS`; all deterministic evidence is bit-identical.
- Proposed outcome: `FREEZE_ELIGIBLE` for KBANK and ADVANC.
- Final test: `LOCKED_NOT_READ`.

## 1. Headline

The accepted nested Ridge procedure passes every registered M6 freeze-eligibility
gate for both symbols. Removing all F1 features makes pooled RMSE worse and the full
procedure wins all four paired outer folds. No individual feature removal, alternate
target, or one-step alpha/lambda policy meets the registered unresolved-design rule.
No supported point-in-time regime exceeds the 5% B0-harm limit.

This remains adaptive development evidence. M6 establishes robustness under a bounded,
predeclared audit; it does not provide an independent estimate of future performance.
The owner accepted both symbols for the separate final-freeze checkpoint on
2026-09-11. This acceptance does not freeze a system or authorize final-test access.

## 2. Primary freeze gates

| Symbol | Pinned M5 vs B0 | Full vs F0-only RMSE | Full fold wins vs F0-only | Feature unresolved | Target unresolved | HP unresolved | Regime harm | Proposed outcome |
|---|---|---:|---:|---|---|---|---|---|
| KBANK | PASS | +0.365% | 4/4 | None | None | None | None | **FREEZE_ELIGIBLE** |
| ADVANC | PASS | +0.538% | 4/4 | None | None | None | None | **FREEZE_ELIGIBLE** |

Positive percentages mean the pinned full procedure has lower RMSE than F0-only.
The pinned M5 B0 results remain unchanged: KBANK improves RMSE by 0.328% with 4/4
fold wins and 0.691% MAE harm; ADVANC improves RMSE by 0.540% with 4/4 fold wins
and 0.532% MAE harm.

## 3. Target sensitivity

| Symbol | Target procedure | RMSE vs B0 | Fold wins | MAE harm | vs pinned M5 | Outcome |
|---|---|---:|---:|---:|---:|---|
| KBANK | T0 | +0.000% | 0/4 | +0.000% | −0.329% | B0 selected in 4/4 folds |
| KBANK | T1 | +0.000% | 0/4 | +0.000% | −0.329% | B0 selected in 4/4 folds |
| KBANK | T2 | +0.327% | 4/4 | +0.694% | −0.001% | Stable; not unresolved |
| ADVANC | T0 | +0.000% | 0/4 | +0.000% | −0.543% | B0 selected in 4/4 folds |
| ADVANC | T1 | +0.000% | 0/4 | +0.000% | −0.543% | B0 selected in 4/4 folds |
| ADVANC | T2 | +0.542% | 4/4 | +0.535% | +0.002% | Stable; not unresolved |

The complete nested selector chooses B0 for T0 and T1 rather than producing a
technical failure. T2 and pinned T3 are practically indistinguishable under this
procedure. No alternate target both passes the B0 gates and improves at least 1%
over T3, so `TARGET_CHOICE_UNRESOLVED` is not raised.

## 4. Feature ablations

| Symbol | Ablation | RMSE vs pinned M5 | Original B0 gate | Unresolved |
|---|---|---:|---|---|
| KBANK | Remove all F1 | −0.367% | FAIL | No |
| KBANK | Remove opening 30m | −0.024% | PASS | No |
| KBANK | Remove last 30m | −0.051% | PASS | No |
| KBANK | Remove close position | +0.001% | PASS | No |
| KBANK | Remove cutoff position | −0.311% | FAIL | No |
| ADVANC | Remove all F1 | −0.541% | FAIL | No |
| ADVANC | Remove opening 30m | −0.031% | PASS | No |
| ADVANC | Remove last 30m | −0.094% | PASS | No |
| ADVANC | Remove close position | −0.213% | PASS | No |
| ADVANC | Remove cutoff position | −0.208% | PASS | No |

Positive means the ablation lowers RMSE relative to pinned M5. KBANK without
`close_position_20d` is numerically better by only 0.001%, far below the registered
1% unresolved threshold. M6 therefore does not rewrite the accepted feature pool.

## 5. Local hyperparameter neighborhood

The lower-alpha policy improves pinned RMSE by 0.018% for KBANK and 0.087% for
ADVANC. The higher-lambda policy improves it by 0.385% and 0.538%, respectively,
but fails the original pooled-MAE gate: harm versus B0 is 1.728% for KBANK and
1.085% for ADVANC. All other policies are worse than pinned M5.

No policy both passes all B0 gates and improves pinned RMSE by at least 1%, so
`HYPERPARAMETER_CHOICE_UNRESOLVED` is not raised. These policies remain diagnostics
and are not promotion candidates.

## 6. Regime and error diagnostics

Every supported point-in-time regime passes. Candidate RMSE is lower than B0 in all
supported cells:

| Symbol | Supported regimes | Candidate RMSE improvement range vs B0 |
|---|---|---:|
| KBANK | volatility low/middle; cutoff price below 200 | +0.268% to +0.424% |
| ADVANC | volatility low/middle/high; cutoff below/at-least 200 | +0.432% to +0.823% |

KBANK's high-volatility cell has only 23 rows and is retained as
`INSUFFICIENT_SUPPORT`; it is numerically 0.325% better than B0 but cannot pass or fail.
Calendar-year, zero-move and direction cells remain report-only as preregistered.

Pinned M5 has slightly higher MAE and mean absolute tick error than B0, consistent
with M5's documented squared-error/absolute-error trade-off. Its P95 absolute error
is 0.9999 THB for KBANK and 2.0092 THB for ADVANC.

## 7. Integrity, budget and reproduction

Both runs pass all 25 technical gates:

- All M5 inputs, predictions, selections, calibration, uncertainty and manifest
  match their pinned SHA-256 values; pinned metrics and uncertainty recompute exactly.
- The population, 15:59 cutoff, feature registries, chronology, train-only scalers,
  target inverses, label perturbation boundaries and final-test lock pass.
- All 28 symbol/variation output cells contain the same 741 finite rows.
- Serialization reproduces predictions exactly within the `1e-12` tolerance.
- Thirty cold/warm local two-symbol replays pass the five-second limit. The observed
  maximum was 0.00155 seconds in the primary run and 0.00120 seconds in reproduction;
  this excludes provider network arrival as declared.
- Each pass used 1,402 physical fits, below the 1,424 maximum. Twenty-two nested
  symbol/fold cells selected the registered B0-only outcome and omitted their outer
  Ridge refit; every fit is accounted for.
- Predictions, inner predictions, metrics, comparisons, trial ledger, selections,
  neighborhood records, regimes, error diagnostics, uncertainty, serialization,
  leakage checks, coverage, failures and decisions have identical hashes across runs.

The Arrow cache-size `sysctlbyname` warnings printed by the sandbox do not affect
the run: both processes exited zero, all artifacts were written, and every gate passed.

## 8. Owner decision — accepted 2026-09-11

The owner accepted KBANK and ADVANC as `M6 DONE + READY + PROMOTE_TO_MF`, preserving
the following:

1. Gains over B0 remain small and come from reused development history.
2. F1 is supported as a family; individual leave-one-out results are predictive
   reliance diagnostics, not causal feature importance.
3. T2 and T3 remain practically equivalent; M6 supplies no reason to change T3.
4. Higher lambda lowers RMSE but violates the frozen MAE gate, so calibration is not changed.
5. Passing M6 does not authorize final freeze or reading the final test.

The next work is MF: pin the existing M5 full-development calibration,
code/config/data/environment digests, execution command, failure policy and final-test
report template under a separately approved plan. Only after owner approval of that
immutable manifest and a separate opening authorization may the one final test be read.

## 9. Artifacts

Primary: `artifacts/task3/v5_2/m6-robustness-run-a-20260911/`.
Reproduction: `artifacts/task3/v5_2/m6-robustness-run-b-20260911/`.

Each immutable directory contains complete variation and inner predictions, metrics,
comparisons, trial/selection ledgers, target/feature/hyperparameter decisions, regime
and error diagnostics, conditional uncertainty, replay timing, serialization/leakage/
coverage verification, failures and a run manifest.
