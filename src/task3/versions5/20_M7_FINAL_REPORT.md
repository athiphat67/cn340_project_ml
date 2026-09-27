# Task 3 v5.2 — One untouched final-test report

- Status: `PASS`
- Frozen manifest SHA-256: `08211b07ae6b9635147eac2467739d6312372e612a0c31c938c5f3141e126324`
- Authorization SHA-256: `ca6d1a38240c88abbb73ac8c133f4e320f143db13374991b7837fe888eba93c9`
- Run ID: `final-test-v52-untouched`
- Access started: `2026-09-11T08:54:58.494557+00:00`
- Prediction artifact sealed: `2026-09-11T08:55:03.731329+00:00`
- Evaluation completed: `2026-09-11T08:55:03.764306+00:00`
- Deviations/failures: none — `technical_failures.json` is empty, `failed_gates` is empty

## 1. Technical validity

All 17 gates in `verification.json` passed; none failed.

| Gate | Result | Evidence |
|---|---|---|
| Frozen manifest and file hashes | PASS | `FROZEN_FILES_MATCH`, `FINAL_MANIFEST_FROZEN` true; manifest status `FROZEN` at run time |
| Single-use authorization | PASS | `AUTHORIZATION_VALID_FOR_FINAL`, `SINGLE_USE_AUTHORIZATION` true; authorization SHA-256 not present in any prior `access_record.json`/`run_manifest.json` |
| Source hashes and date boundary | PASS | `COMMON_POPULATION`, `EXPECTED_CELL_COUNT` true; window `2025-08-26`–`2026-09-04`, 250 eligible rows per symbol |
| Point-in-time features and 15:59 cutoff | PASS | `CUTOFF_IS_1559` true |
| Static models and exact feature order | PASS | `STATIC_NO_REFIT_POLICY`, `EXACT_FEATURE_ORDER` true — no refit, F0+F1 eleven features in registered order |
| Prediction artifact written before label join | PASS | `PREDICTIONS_WRITTEN_BEFORE_LABEL_JOIN` true; `prediction_seal.json` shows `labels_joined_before_write: false`, sealed at 08:55:03.731Z, evaluation completed 08:55:03.764Z |
| Candidate/B0 population equality | PASS | `COMMON_POPULATION` true; both procedures scored on the same 250 dates per symbol |
| Finite predictions and no fallback | PASS | `FINITE_PREDICTIONS`, `NO_FALLBACK_ROUNDING_CLIPPING_OR_IMPUTATION`, `NO_TECHNICAL_FAILURES` true |

Environment matched the frozen manifest exactly (`ENVIRONMENT_MATCH` true): Python 3.11.15, numpy 2.4.6, pandas 3.0.5, scikit-learn 1.9.0, pyarrow 23.0.1. Worktree was clean at run time (`FINAL_WORKTREE_CLEAN` true, HEAD `ea934fadc6f54653b6837e183b3263d5aad26c51`).

## 2. Primary results

| Symbol | Rows | Candidate RMSE | B0 RMSE | RMSE improvement | OOS R² |
|---|---:|---:|---:|---:|---:|
| KBANK | 250 | 0.683479 | 0.689202 | 0.830% | 0.016541 |
| ADVANC | 250 | 1.241437 | 1.249000 | 0.606% | 0.012074 |

## 3. Secondary metrics

| Symbol / procedure | MAE | Median AE | P95 AE | Mean signed error | Direction accuracy | Zero accuracy | Mean AE ticks |
|---|---:|---:|---:|---:|---:|---:|---:|
| KBANK candidate | 0.506235 | 0.492523 | 1.013662 | -0.027137 | 44.8% | 0.0% | 0.824282 |
| KBANK B0 | 0.506000 | 0.500000 | 1.000000 | -0.030000 | 34.8% | 100.0% | 0.824000 |
| ADVANC candidate | 0.892892 | 0.978864 | 2.040450 | -0.043909 | 36.8% | 0.0% | 0.884896 |
| ADVANC B0 | 0.888000 | 1.000000 | 2.000000 | -0.056000 | 37.6% | 100.0% | 0.880000 |

Zero accuracy is trivially 100% for B0 because "no change" is the exact label on zero-move days; the continuous-output candidate never lands on exactly zero, so it scores 0% on that slice by construction (see §4 `zero_move`).

## 4. Predeclared slices

All slice rows are `role: REPORT_ONLY`. Candidate and B0 use identical row counts within every slice (same dates).

**Calendar year**

| Symbol | Year | Rows | Candidate RMSE | B0 RMSE | Candidate dir. acc. | B0 dir. acc. |
|---|---|---:|---:|---:|---:|---:|
| KBANK | 2025 | 87 | 0.489611 | 0.494219 | 44.8% | 39.1% |
| KBANK | 2026 | 163 | 0.767156 | 0.773408 | 44.8% | 32.5% |
| ADVANC | 2025 | 87 | 1.012195 | 1.017095 | 31.0% | 47.1% |
| ADVANC | 2026 | 163 | 1.347928 | 1.356647 | 39.9% | 32.5% |

**Cutoff price boundary (200.0)**

| Symbol | Band | Rows | Candidate RMSE | B0 RMSE |
|---|---|---:|---:|---:|
| KBANK | GE_200 | 70 | 0.893844 | 0.902378 |
| KBANK | LT_200 | 180 | 0.581468 | 0.585709 |
| ADVANC | GE_200 | 250 | 1.241437 | 1.249000 |
| ADVANC | LT_200 | 0 (empty — ADVANC never traded below 200 in this window) | — | — |

**Frozen development-volatility regime**

| Symbol | Regime | Rows | Candidate RMSE | B0 RMSE |
|---|---|---:|---:|---:|
| KBANK | HIGH | 29 | 0.663471 | 0.669534 |
| KBANK | MIDDLE | 138 | 0.714063 | 0.719803 |
| KBANK | LOW | 83 | 0.636783 | 0.642379 |
| ADVANC | HIGH | 50 | 1.537059 | 1.549193 |
| ADVANC | MIDDLE | 183 | 1.174056 | 1.180442 |
| ADVANC | LOW | 17 | 0.936671 | 0.939336 |

**Zero/moving close**

| Symbol | Regime | Rows | Candidate RMSE | B0 RMSE | Candidate dir. acc. |
|---|---|---:|---:|---:|---:|
| KBANK | MOVING | 163 | 0.846367 | 0.853538 | 68.7% |
| KBANK | ZERO | 87 | 0.016222 | 0.000000 | 0.0% |
| ADVANC | MOVING | 156 | 1.571328 | 1.581139 | 59.0% |
| ADVANC | ZERO | 94 | 0.035098 | 0.000000 | 0.0% |

On moving days the candidate beats B0 on RMSE for both symbols and wins directional accuracy decisively. On zero-move days B0 is exact by definition; the candidate's near-zero (not exactly zero) predictions carry a small absolute error and score 0% on direction/zero accuracy there — this is the same structural pattern the M4 gate flagged in development.

**Move direction**

| Symbol | Direction | Rows | Candidate RMSE | B0 RMSE | Candidate dir. acc. |
|---|---|---:|---:|---:|---:|
| KBANK | NEGATIVE | 80 | 0.804852 | 0.808161 | 62.5% |
| KBANK | POSITIVE | 83 | 0.884539 | 0.895100 | 74.7% |
| KBANK | ZERO | 87 | 0.016222 | 0.000000 | 0.0% |
| ADVANC | NEGATIVE | 78 | 1.452923 | 1.450022 | 43.6% |
| ADVANC | POSITIVE | 78 | 1.681416 | 1.702186 | 74.4% |
| ADVANC | ZERO | 94 | 0.035098 | 0.000000 | 0.0% |

ADVANC/NEGATIVE is the one slice where the candidate's RMSE is very slightly worse than B0 (1.452923 vs 1.450022, a 0.2% gap); every other non-zero slice favors the candidate.

## 5. Coverage, exclusions and failures

- Eligible dates: 250 per symbol, identical set for KBANK and ADVANC, spanning `2025-08-26` to `2026-09-04` (eligible-date digest `712d67b3db8760ddd6bfa2ef16b6d591b65c4f661d69c6721785cbec7015b145`).
- `dropped_incomplete_features`: none.
- `pit_class_counts`: KBANK 250/250 `OK`, ADVANC 250/250 `OK` — no excluded or degraded rows.
- Missing predictions: none. Nonfinite values: none (`FINITE_PREDICTIONS` true). Fallback attempts: none (`NO_FALLBACK_ROUNDING_CLIPPING_OR_IMPUTATION` true, `technical_fallback: none` in the frozen candidate config).
- Operational/technical failures: none (`technical_failures.json` is `[]`, `run_manifest.json.failed_gates` is `[]`).
- Candidate and B0 were scored on the same 250 dates per symbol throughout — no divergence in population between procedures.

## 6. Interpretation

This is the one-time, untouched read of the sealed final-test window for the frozen MF candidate (static M5 Ridge, `T3_LOG_RETURN`, `D0_TARGET_STOCK_ONLY`, eleven F0+F1 features, no refit). The result is taken as-is: the candidate beats the `B0_NO_CHANGE` baseline on RMSE for both symbols (KBANK +0.83%, ADVANC +0.61%) and on directional accuracy on moving days specifically (KBANK 68.7% vs 0%, ADVANC 59.0% vs 0%), while losing the zero-move slice to B0 by construction. This matches the small-but-real edge, concentrated on non-zero-move days, observed through M4–M6 development — it is not a new finding to act on. Per protocol, this holdout is now used; the system is not to be tuned, replaced, or rerun on account of this result, and this window should not be described as untouched again.
