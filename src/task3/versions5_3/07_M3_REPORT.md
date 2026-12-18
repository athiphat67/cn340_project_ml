# Task 3 v5.3 — M3 Feature-Family Screen Report

- Protocol: `5.3-next-trading-day`
- Evidence run: `v53-m3-20260926-a`; deterministic replay: `v53-m3-20260926-b`
- State: `DONE + READY + FREEZE`; owner accepted the F0-only registry and PARK ledger on `2026-09-27`
- Frozen inputs: M2 `D0_TARGET_STOCK_ONLY` for both symbols; `T1_GAP`; 1,118 common origin/target pairs; 740 OOF rows per model/cell
- Final test: `SEALED_NOT_LOADED`; historical exposure: `PREVIOUSLY_EXPOSED`

## Development screen

Each confirmatory matrix is F0's same seven ordered columns plus one predeclared
family. All compare with the **same saved M2 D0 parent** on four availability-purged
folds. `FX_ALL` was run only as a report-only diagnostic. Pooled price RMSE is THB
per share:

| Symbol | Candidate | Ridge | ExtraTrees | Decision |
|---|---|---:|---:|---|
| KBANK | D0 / F0 parent | 1.774595 | 1.780656 | reference |
| KBANK | F1 momentum/reversal | 1.785918 | 1.783055 | REJECT |
| KBANK | F2 volatility structure | 1.781077 | 1.789648 | REJECT |
| KBANK | F3 activity/microstructure | 1.777312 | 1.775897 | REJECT |
| KBANK | FX_ALL | 1.797578 | 1.776455 | REPORT_ONLY |
| ADVANC | D0 / F0 parent | 3.153614 | 3.153901 | reference |
| ADVANC | F1 momentum/reversal | 3.139799 | 3.133800 | PARK |
| ADVANC | F2 volatility structure | 3.178983 | 3.165892 | PARK |
| ADVANC | F3 activity/microstructure | 3.156002 | 3.162487 | PARK |
| ADVANC | FX_ALL | 3.168716 | 3.157682 | REPORT_ONLY |

B0 RMSE is 1.751544 for KBANK and 3.167402 for ADVANC. No family meets Gate A's
minimum 2% pooled improvement in **both** anchors together with fold and MAE
requirements. All KBANK families fail Gate B as well and are `REJECT`. Each ADVANC
family has at least one anchor beating B0, so is `PARK`. F1 improves ADVANC pooled
RMSE by 0.44% (Ridge) and 0.64% (ExtraTrees) over D0, below the predeclared 2%
minimum. These are next-session results, not comparable RMSE claims for v5.2's
same-day target.

The proposed ordered registry therefore remains **F0's seven features** for both
stocks, with zero accepted M2 source-derived columns because the accepted
information set is D0. No cumulative family union was constructed. ADVANC's
M3 F1/F2/F3 PARK records join the M2 D1D/D2D/D3/E02 PARK ledger for later M6
review under its existing policy; none enters the accepted M3 matrix. FX_ALL
cannot be promoted regardless of its metrics.

## Integrity and reproducibility

- Both runs pass all 16 recorded hard gates: pinned inputs, exact pair digest,
  saved-parent row keys/prices, 1,118 finite aligned feature rows for all eight
  symbol/experiment matrices, exact 740-row validation coverage, purged training
  labels, train-only Ridge scaling and sealed isolation.
- The unchanged feature builder's cutoff filter passes FULL-vs-TRUNCATED and
  future-bar perturbation checks. Five same-day official-close perturbations per
  symbol leave those origin rows unchanged. Warm-up has 20 prior official closes
  before the first scoring origin. Tests also cover a future official-close
  perturbation and zero-denominator fail-closed behavior.
- `predictions.parquet`, `metrics.json`, `comparisons.json`, supporting diagnostics,
  zero/moving diagnostics, coverage, feature availability and verification are
  byte-identical between runs A and B. Timing and run manifests are intentionally
  run-specific. The candidate registry points to run A's hashed artifacts.
- No fitting used M2's four ADVANC PARK sources, v5.2 fitted states or sealed
  data. The inherited feature builder is pinned by SHA-256 in the M3 config.

## Acceptance boundary and reproduction

The [feature registry](registries/feature_registry_v53.json) has status `FROZEN`.
Owner `big` accepted the F0-only feature order for both stocks and the M3 PARK
decisions on `2026-09-27`. The evidence artifact hashes and byte-identical replay
were rechecked before acceptance. Final-test access, commit and push remain separate.

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m3 \
  --config src/task3/versions5_3/configs/phase3_v53.yaml \
  --run-id <new-run-id>
```

The exact gates and artifact hashes are under
`artifacts/task3/v5_3/v53-m3-20260926-a/m3_feature_screen/` (ignored by Git).
