# Task 3 v5.3 — M1 Baseline Report

- Protocol: `5.3-next-trading-day`
- Evidence run: `v53-m1-20260917-d`
- Reproduction run: `v53-m1-20260917-c`
- M0 / MD: `DONE + READY + FREEZE`
- M1: `DONE + READY + FREEZE`
- Target: `T1_GAP` for KBANK and ADVANC
- Final-test access: `SEALED_NOT_LOADED`; historical exposure: `PREVIOUSLY_EXPOSED`

## Frozen inputs and coverage

M1 re-derived the 1,118-origin development population and verified the frozen M0/MD manifest
digests before fitting. Each baseline produced all 740 OOF validation predictions per symbol with
no missing, non-finite, fallback or candidate-specific row deletion.

| Symbol | Baseline | Pooled RMSE | MAE | RMSE skill vs B0 |
|---|---|---:|---:|---:|
| KBANK | B0 no change | 1.751544 | 1.266892 | 0.000% |
| KBANK | B1 train mean | 1.754293 | 1.272108 | -0.157% |
| KBANK | B2 OLS F0 | 1.774849 | 1.306280 | -1.331% |
| ADVANC | B0 no change | 3.167402 | 2.178378 | 0.000% |
| ADVANC | B1 train mean | 3.163747 | 2.197883 | +0.115% |
| ADVANC | B2 OLS F0 | 3.153845 | 2.188148 | +0.428% |

KBANK retains B0 as the strongest baseline on pooled RMSE and MAE. ADVANC's B1 and B2 have small
pooled RMSE gains over B0 but both have worse MAE. M1 has no performance promotion gate, so these
figures define reference difficulty only and are not evidence of a stable predictive signal.

## Verification

- `TARGET_FROZEN`, `DATA_READINESS`, `EXACT_FOLD_MANIFEST`, `FINAL_TEST_ISOLATION`,
  `COMPARISON_POPULATION`, `FULL_COVERAGE_NO_FALLBACK`, `TRAIN_LABEL_AVAILABILITY`,
  `TARGET_INVERSE` and `SERIALIZATION_REPLAY`: PASS.
- Runs C and D produced exactly equal predictions, metrics, coverage, fitted states and
  verification payloads.
- JSON state replay maximum absolute prediction difference: `0.0` with tolerance `1e-12`.
- B1/B2 were refitted independently in every purged fold; each training target date is strictly
  before its validation boundary.
- Canonical baseline reference manifest was published from run D with status `FROZEN`.

Runs A and B are retained with `INVALIDATED` records because their final-isolation gate checked
sealed paths but did not also assert that the latest scoring date precedes the final-test start.
They were superseded before owner acceptance and are not M1 evidence.

## Owner decision

Owner `big` accepted the M1 baseline reference on `2026-09-17`. This freezes the procedures and
measured reference values for future M2 comparisons only. It does not claim that B1/B2 beat B0
consistently, authorize M2 execution, open final-test data, authorize a commit, or authorize a push.
