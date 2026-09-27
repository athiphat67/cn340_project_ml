# Task 3 v5.2 — One untouched final-test report

- Status: `PENDING_EXECUTION`
- Frozen manifest SHA-256: `{{MANIFEST_SHA256}}`
- Authorization SHA-256: `{{AUTHORIZATION_SHA256}}`
- Run ID: `{{RUN_ID}}`
- Access started: `{{ACCESS_STARTED_AT}}`
- Prediction artifact sealed: `{{PREDICTIONS_SEALED_AT}}`
- Evaluation completed: `{{EVALUATION_COMPLETED_AT}}`
- Deviations/failures: `{{DEVIATIONS}}`

## 1. Technical validity

| Gate | Result | Evidence |
|---|---|---|
| Frozen manifest and file hashes | {{VALUE}} | {{VALUE}} |
| Single-use authorization | {{VALUE}} | {{VALUE}} |
| Source hashes and date boundary | {{VALUE}} | {{VALUE}} |
| Point-in-time features and 15:59 cutoff | {{VALUE}} | {{VALUE}} |
| Static models and exact feature order | {{VALUE}} | {{VALUE}} |
| Prediction artifact written before label join | {{VALUE}} | {{VALUE}} |
| Candidate/B0 population equality | {{VALUE}} | {{VALUE}} |
| Finite predictions and no fallback | {{VALUE}} | {{VALUE}} |

## 2. Primary results

| Symbol | Rows | Candidate RMSE | B0 RMSE | RMSE improvement | OOS R² |
|---|---:|---:|---:|---:|---:|
| KBANK | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |
| ADVANC | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |

## 3. Secondary metrics

| Symbol / procedure | MAE | Median AE | P95 AE | Mean signed error | Direction accuracy | Zero accuracy | Mean AE ticks |
|---|---:|---:|---:|---:|---:|---:|---:|
| KBANK candidate | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |
| KBANK B0 | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |
| ADVANC candidate | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |
| ADVANC B0 | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} | {{VALUE}} |

## 4. Predeclared slices

Report row counts and the same candidate/B0 error metrics for calendar year, cutoff
price band, frozen development-volatility regime, zero/moving close and move direction.
Empty or small cells remain visible. All slices are report-only.

## 5. Coverage, exclusions and failures

List every included/excluded date, frozen reason code, missing prediction, nonfinite
value, fallback attempt, operational failure and deviation. Candidate and B0 must use
the same dates.

## 6. Interpretation

Interpret the frozen system as tested. Do not tune, replace, rerun because of performance,
or describe this holdout as untouched after using its result for a new decision.
