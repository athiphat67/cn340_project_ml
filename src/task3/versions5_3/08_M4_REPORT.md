# Task 3 v5.3 — M4 Model Comparison Report

- Protocol: `5.3-next-trading-day`; target `T1_GAP` for KBANK and ADVANC.
- Evidence run: `v53-m4-20260927-c`; deterministic replay: `v53-m4-20260927-d`.
- State: `DONE + NOT_READY + REJECT`; owner accepted `NO_ELIGIBLE_FINALIST` on `2026-09-27`.
- Inputs: M3's frozen seven-feature F0 registry; M2's frozen `D0_TARGET_STOCK_ONLY`; 1,118 common origin/target pairs, four purged folds, 740 OOF rows per model/symbol.
- Final test: `SEALED_NOT_LOADED`; historical exposure: `PREVIOUSLY_EXPOSED`.

## Development comparison

The thirteen preregistered candidates and five references were fitted afresh on
next-session training labels. Pooled row-level price RMSE is THB per share;
fold wins count strict RMSE wins against B0 among four folds.

| Procedure | KBANK RMSE | KBANK wins | ADVANC RMSE | ADVANC wins |
|---|---:|---:|---:|---:|
| B0 no change | 1.751544 | — | 3.167402 | — |
| A01 Ridge | 1.774595 | 0 | 3.153614 | 2 |
| A02 Decision Tree | 1.789241 | 1 | 3.220908 | 0 |
| A03 ExtraTrees | 1.780973 | 0 | 3.154680 | 2 |
| A04 Random Forest | 1.813548 | 0 | 3.203715 | 1 |
| A05 XGBoost | 1.820390 | 0 | 3.219822 | 1 |
| A06 LightGBM | 1.843395 | 0 | 3.224228 | 0 |
| A07 CatBoost | 1.786611 | 1 | 3.181765 | 1 |
| A08 ANN1 | 1.841433 | 0 | 3.245902 | 1 |
| A09 ANN2 | 2.124729 | 0 | 3.671468 | 0 |
| A10 Hurdle | 1.863450 | 0 | 3.246467 | 1 |
| B01 Flat MLP | 2.395125 | 0 | 4.103638 | 0 |
| B02 GRU | 2.170503 | 0 | 4.360609 | 0 |
| B03 TCN | 2.804124 | 0 | 4.507012 | 0 |

No KBANK candidate beats B0's pooled RMSE. ADVANC Ridge and ExtraTrees narrowly
beat B0's pooled RMSE, but each wins only two folds; the preregistered rule
requires at least three. The M4 finalist list is therefore empty for both stocks.
This is the accepted terminal scientific outcome, not a technical failure or a
reason to relax the gates. These next-session scores must not be compared as
same-target improvements or regressions against v5.2 scores.

## Integrity and replay

- Both runs passed all 15 recorded hard gates. Each produced 740 predictions
  for every model/symbol cell, with 144 physical fits per pass and no support
  failures. The M3 F0 parent Ridge and ExtraTrees predictions reproduced on
  exact origin/target/fold keys with zero maximum price difference across 1,480
  rows per anchor.
- Frozen M3/M2 manifests, pair digest, F0 feature order, purged training-label
  timing, train-only X/y scalers, 20-session context, finite outputs, expected
  neural parameter counts, and sealed isolation passed the recorded checks.
- Predictions, metrics, comparisons, coverage, support failures, verification
  and candidate registry are byte-identical between runs A and B. Training
  evidence matches after excluding measured fit seconds; run IDs, timestamps
  and elapsed time are expected to differ.
- The evidence artifacts and hashes are under
  `artifacts/task3/v5_3/v53-m4-20260927-c/m4_model_comparison/` (ignored by Git).
  Earlier A/B runs are superseded because their config carried an inherited
  v5.2 cumulative-cell count and their manifests omitted hashes for reused fit
  helpers. Their scores were unchanged, but they are not the accepted evidence.

## Acceptance boundary

The immutable run artifact's candidate registry retains its original
`AWAITING_OWNER_ACCEPTANCE` state. The separate
[M4 decision record](registries/m4_decision_v53.json) records owner acceptance
of `NO_ELIGIBLE_FINALIST` and closes M4 as `DONE + NOT_READY + REJECT`.
Normal M5 cannot start with no eligible finalist. Any M5-R exception
requires a separate v5.3 record approved before its first fit under protocol
§12; this report neither grants that exception nor opens the final test.

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m4 \
  --config src/task3/versions5_3/configs/phase4_v53.yaml \
  --run-id <new-run-id>
```
