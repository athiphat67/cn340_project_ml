# EXP_M6_ROBUSTNESS_V52 — Preregistration

- Milestone: `M6`, ablation, target sensitivity and robustness.
- Written and approved before the first M6 fit on `2026-09-11`.
- Plan: [16_M6_ROBUSTNESS_PLAN.md](../16_M6_ROBUSTNESS_PLAN.md).
- Research basis: [M6_METHODS_RESEARCH.md](../studies/M6_METHODS_RESEARCH.md).
- Machine config: [phase6_v52.yaml](../configs/phase6_v52.yaml).
- Parent: `EXP_V52_M5_OWNER_ACCEPTANCE`.
- Candidate: complete nested `M5_RIDGE` procedure, separately per symbol.
- Final test: `LOCKED_NOT_READ`.

## Registered work

Rerun the complete M5 nested procedure for three alternate targets with F0+F1 and
five T3 feature ablations: F0 only and four leave-one-F1-column-out variants. Retain
pinned T3/F0+F1 M5 predictions as the reference. Evaluate four one-step local policies
around each outer fold's inner-selected alpha/lambda. Do not select or promote a
variation inside M6.

Report overall/fold errors; predeclared volatility and cutoff-price regimes; calendar,
zero-move and direction slices; conditional circular-block intervals; SET-tick errors;
serialization; local replay; coverage; provenance and leakage checks.

## Decision rule

The pinned procedure must retain the four M5 B0 gates and beat F0-only in pooled RMSE
and at least three folds. Freeze is unresolved if a feature, target or neighborhood
variation passes those B0 gates and improves at least 1% over pinned M5. Any supported
point-in-time regime with over 5% RMSE harm versus B0 blocks freeze; support is at least
50 pooled rows. All technical and operational gates must pass.

Decisions are separate for KBANK and ADVANC. Passing produces `FREEZE_ELIGIBLE`; a
failure produces a terminal M6 outcome and keeps the final test locked. MF and final-
test access require later approvals.

## Budget and invalidation

Maximum 1,424 physical fits per pass and 2,848 across primary plus reproduction.
Every trial, selection, variation and failure is retained. Any frozen-input mismatch,
row drift, leakage, nonfinite value, serialization error, budget excess, operational
failure, sealed access or reproduction mismatch invalidates the run. No adaptive retry,
variant, threshold or slice change is allowed.

Required artifacts are variation and inner predictions, metrics/comparisons, selection
records, trial ledger, diagnostics, decisions, operational replay, verification and run
manifest.
