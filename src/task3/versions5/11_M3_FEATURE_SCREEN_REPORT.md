# Task 3 v5.2 — M3 Feature Family Screening Results

- Status: `ACCEPTED` — owner accepted and froze F0+F1 for both symbols on 2026-09-10
- Valid runs: `m3-feature-run-a-20260910`, `m3-feature-run-b-20260910`
- Parent: frozen `EXP_V52_M2_E01_D0` / `F0_V52_SCALE_FREE`
- Target: `T3_LOG_RETURN`
- Development population: 741 OOF rows per cell
- Final test: `LOCKED_NOT_READ`

## Decision

Promote `F1_MOMENTUM_REVERSAL` for both KBANK and ADVANC. It passes the
predeclared incremental gate with both anchor models and every fitted F1 cell has
lower price RMSE than `B0_NO_CHANGE`. Reject `F2_VOLATILITY_STRUCTURE` and
`F3_ACTIVITY_MICROSTRUCTURE` as delivered. Keep `FX_ALL` as report-only evidence;
it cannot select or promote a feature set.

This is the first v5 result in which learned models beat B0 for both symbols and
both anchors. The admissible claim is family-level and development-only: the four
F1 variables add useful information jointly under this procedure. M3 does not
identify which individual variable carries the gain and does not establish the
same result on the untouched final test.

## F1 result: lower RMSE than both parent and B0

Positive percentages are RMSE improvements. Parent comparisons use the frozen F0
anchor with the same folds and scoring rows.

| Symbol | Anchor | Parent F0 RMSE | F0 + F1 RMSE | vs parent | vs B0 | Fold wins | Decision |
|---|---|---:|---:|---:|---:|---:|---|
| KBANK | Ridge | 0.502515 | **0.490863** | +2.32% | +0.48% | 4/4 | PROMOTE |
| KBANK | ExtraTrees | 0.504754 | **0.488126** | +3.29% | +1.03% | 4/4 | PROMOTE |
| ADVANC | Ridge | 1.033758 | **1.008408** | +2.45% | +2.06% | 4/4 | PROMOTE |
| ADVANC | ExtraTrees | 1.050271 | **1.012498** | +3.60% | +1.66% | 3/4 | PROMOTE |

`B0_NO_CHANGE` RMSE is 0.493206 for KBANK and 1.029589 for ADVANC. The
KBANK margin over B0 is modest, but it is positive under both materially different
anchors; the promotion gate is met through the larger 2.32–3.29% incremental gain
over the frozen F0 parent, fold stability, and a strict win over B0.

Supporting block-bootstrap intervals also point in the same direction. The 90%
intervals for mean parent-minus-child squared loss are `[0.00659, 0.01639]` and
`[0.01132, 0.02219]` for KBANK Ridge/ExtraTrees, and `[0.01252, 0.09537]` and
`[0.04310, 0.11554]` for ADVANC. These diagnostics support the primary gate and
do not replace it.

The promoted family is exactly four variables:

- `opening30_return`
- `last30m_return`
- `close_position_20d`
- `cutoff_position_in_session_range`

They must remain together entering M4. Selecting among them now would spend the
same validation results a second time; individual contribution belongs in the
predeclared M6 ablation.

## Rejected families and report-only union

| Symbol | Family | Ridge vs parent / B0 | ExtraTrees vs parent / B0 | Decision |
|---|---|---:|---:|---|
| KBANK | F2 Volatility structure | -1.87% / -3.79% | -0.33% / -2.68% | REJECT |
| KBANK | F3 Activity/microstructure | -0.47% / -2.37% | +0.43% / -1.90% | REJECT |
| ADVANC | F2 Volatility structure | -0.83% / -1.24% | -0.05% / -2.06% | REJECT |
| ADVANC | F3 Activity/microstructure | -0.23% / -0.63% | +0.03% / -1.97% | REJECT |

F2 and F3 fail the incremental and B0 gates for both symbols. This rejects the
delivered representations; it is not evidence that volatility, activity, or feed
freshness can never be predictive.

`FX_ALL` combines all ten M3 variables and is `REPORT_ONLY`. ExtraTrees beats B0
for both symbols, but KBANK Ridge loses to B0 by 3.62%, and the union fails its
incremental gate. Adding every available feature therefore does not improve the
selected F1 result and supplies no basis to expand the frozen pool.

## Where the F1 gain comes from

The zero-move decomposition uses the validation label only for reporting and does
not alter selection. Positive loss sums mean the model saved squared error versus
B0; negative sums mean it paid error where B0 was exact.

| Symbol | Anchor | Zero-move rows: loss saved | Moving rows: loss saved | Net |
|---|---|---:|---:|---:|
| KBANK | Ridge | -4.97 | +6.68 | **+1.71** |
| KBANK | ExtraTrees | -5.93 | +9.62 | **+3.69** |
| ADVANC | Ridge | -30.77 | +62.76 | **+31.99** |
| ADVANC | ExtraTrees | -32.95 | +58.81 | **+25.86** |

F1 still pays a penalty on the 320 KBANK and 291 ADVANC sessions where the close
does not move from the cutoff price. Unlike the rejected M2 representations, its
gain on moving sessions is large enough to cover that penalty under both anchors.
This decomposition describes how the net win arises; it is not a separate gate.

## Integrity and reproducibility

Both runs pass all 15 verification gates: config/code feature equality, pinned
input and parent hashes, unchanged 1,119-session population, finite exact-column
matrices, full-vs-truncated equality, post-cutoff perturbation invariance, same-day
label perturbation invariance, no label feature, sealed isolation, 741 scoring rows,
finite predictions, and the 16-cell budget. The only loaded data paths are the
three development snapshot files.

Runs A and B have identical SHA-256 hashes for predictions, metrics, comparisons,
supporting diagnostics, zero-move diagnostics, coverage, verification, and the
candidate registry. Their run manifests differ only in run identity and timestamp.
The shared prediction hash is
`2a671a31b7fa1741de80c606fd95b874cab3c4da649bdade5675147f23b4d036`.

M3 adds 16 fitted anchor×symbol×experiment cells, bringing the disclosed count on
the repeatedly used 741-row development population from 116 to 132. These results
are therefore evidence for freezing a pool for M4, not an estimate of untouched
generalization performance.

## Accepted freeze

The owner accepted the following feature pool for both symbols entering M4 on
2026-09-10: "รับผล M3 และ freeze F0+F1 ทั้งสองหุ้น"

```text
F0_V52_SCALE_FREE
+ F1_MOMENTUM_REVERSAL
```

`registries/feature_registry_v52.json` is now `ACCEPTED`, M3 is `DONE + READY`,
and M4 is open for model-comparison design. The final test remains locked.
