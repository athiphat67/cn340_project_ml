# M4 v5.3 — Next-session model comparison

- Status: `FROZEN_FOR_DEVELOPMENT_RUN`; owner `big` authorized continuation on `2026-09-27`.
- Protocol: [03_PROTOCOL.md](../03_PROTOCOL.md) §11; machine values: [phase4_v53.yaml](../configs/phase4_v53.yaml).
- Parent method: [v5.2 M4 spec](../../versions5/experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md). Only the v5.3 changes below supersede its fixed-input and shape statements.

## Question and fixed inputs

Can any of the thirteen unchanged, fixed-budget model procedures beat the origin-price
`B0_NO_CHANGE` baseline for next-session official close? Use `T1_GAP` for both
symbols, the frozen M2 `D0_TARGET_STOCK_ONLY` information set, and exactly seven
ordered F0 features per symbol from the owner-accepted M3 registry. There are
1,118 development origin/target pairs and four availability-purged outer folds
with 740 OOF rows per candidate. Final-test contents remain sealed.

The references are `B0_NO_CHANGE`, `B1_TRAIN_MEAN`, `B2_OLS_F0`, and M3's F0
Ridge/ExtraTrees anchors. Fit all references anew on the permitted next-session
training labels. Reproduce the saved M2 D0 parent anchor predictions on exact
origin/target/fold keys within `1e-12`. References are report-only.

## Registered procedures and shapes

Track A: `A01_RIDGE`, `A02_DT`, `A03_ET`, `A04_RF`, `A05_XGB`, `A06_LGBM`,
`A07_CAT`, `A08_ANN1`, `A09_ANN2`, `A10_HURDLE`. Track B: `B01_FLAT_MLP`,
`B02_GRU`, `B03_TCN`. Optional `AX_ANN3` and `BX_PATCHTST` are off. Keep the
parent architecture, optimizer, seed, tree, scaling and 300-epoch settings.
Input dimension is seven: ANN1 and each hurdle network have 289 parameters,
ANN2 has 801, and the 20-session flat MLP has 4,545. GRU/TCN use seven channels
at each step; their counts are derived from the existing implementations.

The hurdle auxiliary label is `1[C_n(t) != L_t]` from training rows only. For
Track B, context is the last 20 eligible origin sessions ending at the scored
origin; the first 19 rows are context-only. X/y scalers fit permitted training
rows only. A validation label or a target-date feature must never enter fitting.

## Decision and budget

Use the unchanged v5.2 M4 four gates versus B0, the sequence comparator gate,
the 0.1% practical tie rule, simplicity order and different-family second
finalist rule from the pinned config. At most two finalists per symbol. No
eligible finalist means `NO_ELIGIBLE_FINALIST`, with no automatic M5 entry.
The budget is 144 physical fits per pass, two deterministic passes, 288 total.
Support failures consume no replacement fits and block affected candidates.

Save predictions, metrics, comparisons, fit/support evidence, coverage,
verification and a hashed run manifest in new immutable run directories. Check
the pinned M3 registry, exact pair digest and fold keys, label availability,
feature order and finite matrices, train-only scaling, sequence chronology,
reference reproduction, parameter counts, coverage and sealed isolation.
The run is only candidate evidence until owner acceptance after review.
