# EXP_M5_CONSTRAINED_TUNING_V52 — Preregistration

- Milestone: `M5-R`, constrained tuning research continuation.
- Written and approved before the first M5 fit on `2026-09-11`.
- Plan: [14_M5_TUNING_PLAN.md](../14_M5_TUNING_PLAN.md).
- Machine config: [phase5_v52.yaml](../configs/phase5_v52.yaml).
- Parent: `EXP_V52_M4_OWNER_ACCEPTANCE`; M4 verdict remains no finalist.
- Final test: `LOCKED_NOT_READ`.

## Question and registered procedures

Can nested tuning of Ridge or ExtraTrees plus a constant price-space shrinkage
weight toward B0 satisfy the unchanged four M4 outer gates? Decisions are separate
for KBANK and ADVANC. These are provisional research entrants, not relabelled M4
finalists, and the family choice is development-informed.

`M5_RIDGE` searches the seven alpha values in the config. `M5_ET` searches the
twelve Cartesian combinations in the config. Each base prediction is mixed as
`L + lambda * (p_base - L)` for seven registered lambda values including B0 and
the unshrunk base.

## Selection and evaluation

Within each frozen outer training prefix, create three chronological expanding
inner validation blocks after 189 initial sessions. Select settings from pooled
inner predictions using strict RMSE improvement over B0, at least 2/3 block wins,
maximum block degradation 5%, and pooled MAE degradation at most 1%. Refit the
selected base on the full outer training prefix and evaluate the outer block once.
Select B0 when no nonzero setting is feasible.

Outer eligibility uses the original M4 four gates without relaxation. A practical
tie within 0.1% goes to Ridge. No passing procedure means no champion and no M6
advancement. A passing family receives full-development calibration using the
same selector; B0-only calibration withholds M6 readiness.

## Budget and invalidation

Maximum 546 physical fits per pass and 1,092 across primary plus same-seed
reproduction. Every trial and selection alternative is retained. Any population,
feature, cutoff, target, outer-fold, prediction-formula, train-only-preprocessing,
coverage, finiteness, fit-budget, sealed-isolation or reproduction failure
invalidates the run. No adaptive retry, extra trial or threshold change is allowed.

Required artifacts are `predictions.parquet`, `metrics.json`, `comparisons.json`,
`trial_ledger.jsonl`, `selection_records.json`, `calibration.json`, `coverage.json`,
`verification.json`, `candidate_model_registry.json` and `run_manifest.json`.
