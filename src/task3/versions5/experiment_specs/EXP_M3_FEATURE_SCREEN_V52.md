# M3 v5.2 — Feature-family screening

Status: APPROVED_FOR_DEVELOPMENT_RUN. Owner: big.
Approval: 2026-09-10, “อนุมัติแผน M3 ชุด 10 features และให้รัน”.
No M3 prediction or metric existed when this specification was frozen.

## Question and frozen contract

On the accepted target-stock information set, does one predeclared feature family
improve same-day official-close prediction relative to frozen `F0_V52_SCALE_FREE`
and `B0_NO_CHANGE`? Target `T3_LOG_RETURN`, cutoff 15:59 Bangkok, population digest,
four expanding folds, price-space metrics, Ridge/ExtraTrees anchors, seeds and gates
come unchanged from `configs/phase0_v52.yaml`. Final-test data remain locked.

All three confirmatory experiments are siblings compared with the same saved F0
parent. No sibling result changes a later sibling's matrix. `FX_ALL` is report-only
and cannot be promoted. If more than one family passes for a symbol, rank passing
families by geometric mean RMSE improvement across the two anchors; a tie within
0.1 percentage point goes to the family with fewer features. Do not create an
unregistered union. Decisions remain per symbol and require owner acceptance.

## Registered hypotheses

| Experiment | Added features | Rationale |
|---|---|---|
| `EXP_M3_F1_MOMENTUM_REVERSAL` | `opening30_return`, `last30m_return`, `close_position_20d`, `cutoff_position_in_session_range` | Opening information and the latest price's position/movement may carry continuation or reversal information into the remaining continuous session and closing auction. Gao et al. motivates the mechanism only; its previous-close formula, US ETF and horizon are not replicated. |
| `EXP_M3_F2_VOLATILITY_STRUCTURE` | `rv_ratio_20d`, `late_vol_share`, `session_move_z` | The magnitude and timing of observed-price variation may identify conditions in which the conditional close correction differs from zero. Realized variation is split by morning/afternoon and never spans lunch. |
| `EXP_M3_F3_ACTIVITY_MICROSTRUCTURE` | `price_signed_tick_volume_imbalance`, `zero_tick_share`, `origin_staleness_minutes` | Directional price-update activity, price stasis and anchor freshness may affect the conditional correction. Tick volume is an update count, not trade size; the signed feature is not limit-order-book OFI. |
| `EXP_M3_FX_ALL` | all ten features | Report-only diagnostic for joint representation; it cannot select or promote a family. |

`tick(L_t)/L_t`, explicit interactions, history-normalised intraday activity and a
new snapshot are excluded. Interactions may be registered in M6 only for PARK
families, with at most two pairs. There are 16 fitted anchor × symbol × experiment
cells; B0 is deterministic and is not counted as fitted.

## Fixed formulas and guards

Use complete target-stock 1-minute bars in the SET trading window with
`bar_end <= 15:59`. Opening 30 minutes are elapsed clock time from the first eligible
bar timestamp. The last-30-minute anchor is the last close with `bar_end <= 15:29`.
Price positions use 0.5 only when their declared range is zero.

Compute log-price differences within morning and afternoon separately. Never form a
return across lunch. `rv_ratio_20d` is the square root of their summed squares divided
by the sample standard deviation of log returns from the 20 strictly prior official
closes. `late_vol_share` assigns each within-session return to its ending bar and uses
15:30–15:59 inclusive. `session_move_z` divides the simple open-to-cutoff return by
the same session-split realized-variation scale. Every denominator must be positive.

For signed tick-volume imbalance, a zero price change maps to sign zero and the first
bar of each continuous session has sign zero. `zero_tick_share` is the fraction of
valid within-session consecutive close pairs with zero change. Origin staleness is
`15:59 - bar_end(L_t)` in minutes. No feature reads the same-day official close.

## Gates and diagnostics

Gate A requires at least 2% pooled price-RMSE improvement over F0 in both anchors,
at least three of four fold wins in both, no fold worse by more than 5%, and pooled
MAE no worse by more than 1%. Gate B requires beating B0 in at least one anchor.
Both pass is `PROMOTE`; exactly one is `PARK`; neither is `REJECT`. Technical or
integrity failure is `FAIL`, never scientific rejection.

Every experiment reports pooled and per-fold metrics. Supporting block bootstrap
uses 2,000 repetitions, 10-session blocks restricted within fold, seed 340 and a
90% interval; DM uses HAC lag 10. These do not override gates. Also report RMSE,
loss differential and moving-day directional accuracy split by `C_t = L_t`; because
that split uses the label, it is diagnostic only. The continuous/auction decomposition
already measured in the plan is descriptive and is not recomputed or used for selection.

## Integrity and artifacts

Required tests: feature-name/config equality, warm-up boundary, denominator guards,
FULL-versus-TRUNCATED equality, future-bar perturbation, same-day-label perturbation,
no sealed path, exact population digest, 1,119 finite feature rows, 741 OOF rows per
cell, saved-parent hashes, train-fold-only scaling, deterministic predictions/metrics/
comparisons/diagnostics across two runs, and no imputation or candidate-specific row
deletion. Write predictions, pooled/per-fold metrics, comparisons, diagnostics,
feature verification and a run manifest under a new immutable output directory.
