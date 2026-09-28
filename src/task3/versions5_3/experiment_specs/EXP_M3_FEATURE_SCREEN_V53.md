# M3 v5.3 — Next-session feature-family screen

Status: FROZEN_FOR_DEVELOPMENT_RUN. Owner: big; authorized 2026-09-26.
No M3 metrics were read before this spec and config were written.

## Question and input contract

For next-SET-session official close, do the unchanged F1, F2 or F3 families add
information beyond seven ordered F0 features and M2's frozen
`D0_TARGET_STOCK_ONLY` for KBANK and ADVANC? Use each symbol's frozen `T1_GAP`,
1,118 common origin/target pairs, four availability-purged folds, 740 OOF rows
per model/cell, and 15:59 Bangkok cutoff. The M2 D0 predictions and metrics are
the common saved parent. B0 is the origin cutoff price. Sealed test stays closed.

All confirmatory families are independent siblings: F0 plus exactly that family.
`FX_ALL` combines all ten features for reporting only; it cannot be promoted.
The four ADVANC M2 PARK items remain outside the accepted matrix and pass to M6.

## Registered experiments

| Experiment | Role | Added ordered features |
|---|---|---|
| `EXP_M3_F1_MOMENTUM_REVERSAL` | CONFIRMATORY | `opening30_return`, `last30m_return`, `close_position_20d`, `cutoff_position_in_session_range` |
| `EXP_M3_F2_VOLATILITY_STRUCTURE` | CONFIRMATORY | `rv_ratio_20d`, `late_vol_share`, `session_move_z` |
| `EXP_M3_F3_ACTIVITY_MICROSTRUCTURE` | CONFIRMATORY | `price_signed_tick_volume_imbalance`, `zero_tick_share`, `origin_staleness_minutes` |
| `EXP_M3_FX_ALL` | REPORT_ONLY | All ten features in F1/F2/F3 order |

Use the formulas in [features_m3.py](../../versions5/pipeline/features_m3.py)
without a horizon-dependent shift. Complete target-stock 1-minute SET trading
bars with `bar_end <= 15:59` are eligible. Opening 30 minutes start at the first
eligible timestamp; last-30 anchor ends at 15:29. Daily close position and 20-day
volatility use strictly prior official closes. F2 log returns reset at the lunch
break. Range-zero position is 0.5; nonpositive volatility/variation/tick-volume
denominators are missing and therefore a technical failure on a required row.
No imputation, clipping, fallback or candidate-specific row removal is allowed.

## Folds, models and decisions

Ridge (train-only StandardScaler, alpha 1) and ExtraTrees (300 trees,
min leaf 5, fold seeds 340–343) fit afresh on each purged training fold.
Training labels must predate the validation boundary. Price metrics are pooled
row-level RMSE/MAE and per-fold metrics. Gate A: >=2% pooled RMSE improvement
against frozen D0 for both anchors, >=3/4 fold wins for both, no fold >5% worse,
pooled MAE no >1% worse. Gate B: at least one anchor beats B0 pooled RMSE.
Both = PROMOTE, one = PARK, neither = REJECT; integrity failure = FAIL.

If multiple families PROMOTE, select by geometric mean of the two anchor RMSE
improvements, with a tie within 0.1 percentage point resolved by fewer features.
Do not construct a post-hoc union. If none PROMOTE, retain ordered F0. Supporting
10-session within-fold block bootstrap (2,000 repetitions, seed 340, 90% interval)
and DM-HAC lag 10 do not override gates. Zero/moving-label decomposition is
descriptive only.

## Required verification and artifacts

Check pinned M2 input hashes/status, exact origin/target pair digest, target,
parent row keys and metric reproduction, feature/config name equality, 1,118
finite aligned rows, no duplicate columns, warm-up/denominator behavior,
FULL-vs-TRUNCATED and future-bar perturbation equality, same-day official-close
perturbation, train-label timing, train-only scaling, exactly 740 OOF rows per
cell with exact validation pair keys, finite predictions, 16 fitted cells and
sealed isolation. Run twice into new immutable output directories and compare
deterministic artifacts byte-for-byte. Save predictions, metrics, comparisons,
supporting/zero-move diagnostics, coverage, verification and run manifest.
Publish only an `AWAITING_OWNER_ACCEPTANCE` candidate registry. Owner acceptance
is required before M3 becomes READY for M4.
