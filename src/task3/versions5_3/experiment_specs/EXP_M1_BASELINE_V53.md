# EXP M1 — v5.3 Reference Baseline

## Frozen inputs

- Target: `T1_GAP` per the frozen v5.3 target manifest.
- Population: 1,118 next-session origin/target pairs from the v5.3 scoring manifest.
- Folds: the four fixed validation blocks and availability-purged training keys from MD.
- Features: ordered seven-column `F0_V52_SCALE_FREE`.
- Data access: development partition only; final/sealed prices are prohibited.

The runner verifies the byte digest of every input manifest and re-derives the population rather
than trusting copied row counts.

## Baselines

| ID | Procedure |
|---|---|
| `B0_NO_CHANGE` | Predict `L_t`; no fit |
| `B1_TRAIN_MEAN` | Mean transformed target on permitted fold training rows, then inverse |
| `B2_OLS_F0` | OLS with intercept and pseudoinverse on F0; no scaling or regularization |

B1 and B2 are fitted independently in every fold. Validation labels never enter a fit. A learned
baseline may lose to B0 without failing M1; M1 is a correctness and reference-freeze milestone.

## Pass gates

- Frozen target/data/fold manifests match their pinned SHA-256 digests.
- Every symbol/model/fold produces every expected prediction on the common population.
- Predictions are finite; no fallback or candidate-specific row deletion is allowed.
- Target inverse, train-label timing, metric fixtures and JSON state replay pass.
- An independent rerun reproduces predictions, metrics, coverage and fitted states exactly.

## Command

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m1 \
  --config src/task3/versions5_3/configs/phase1_v53.yaml \
  --run-id <new-run-id>
```

Add `--publish-registry` only to the accepted evidence run after reproduction. Publication creates
an `AWAITING_OWNER_ACCEPTANCE` reference manifest; owner acceptance is a separate governance step.
