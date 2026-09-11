# Task 3 v5.2 — MF final-freeze and one-test plan

- Status: `APPROVED_FOR_IMPLEMENTATION`; written and approved by `big` on `2026-09-11`;
  **not authorized to open the final test**.
- Parent: accepted [M6 robustness result](17_M6_ROBUSTNESS_REPORT.md).
- Milestone: `MF`; implementation and development-only verification authorized.
- Candidate: accepted static `M5_RIDGE` procedure for KBANK and ADVANC.
- Final test: `LOCKED_NOT_READ`.

## 1. Purpose and decision boundary

MF freezes one executable prediction and evaluation system. It performs no model,
feature, target, threshold, regime or metric search and reads no sealed contents.
Its output is an immutable manifest plus a runner that has passed development/fixture
dry runs. Owner approval of that manifest is separate from authorization to open the
final test.

The final test is a one-time report, not another promotion gate. Its performance is
reported whether good or bad. No final-test result may change the frozen procedure or
be reused while still described as untouched evidence.

## 2. Candidate to freeze

| Contract | KBANK | ADVANC |
|---|---|---|
| Target | `T3_LOG_RETURN` | `T3_LOG_RETURN` |
| Information | D0 target-stock-only | D0 target-stock-only |
| Features | Seven F0 then four F1 columns in registered order | Same |
| Model | Ridge, intercept, `solver="svd"` | Same |
| Alpha | `10` | `100` |
| Price shrinkage lambda | `0.10` | `0.10` |
| Model state | Full-development M5 calibration | Full-development M5 calibration |
| Output | Raw official close in THB | Raw official close in THB |

The model bundle is
`artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib`, SHA-256
`1e06d2912fd769c7f82c981d38e3063866f23f82688e40c448e6c553e8ecc728`.
M6 verified exact deserialization and local replay. MF must copy or reference these
exact fitted states; it cannot recalibrate them.

The ordered feature list is:

```text
overnight_gap
previous_day_return
return_5d
volatility_20d
open_to_cutoff_return
intraday_range
realized_volatility_per_bar
opening30_return
last30m_return
close_position_20d
cutoff_position_in_session_range
```

Prediction remains
`p_final = L_t + 0.10 * (L_t * exp(r_hat) - L_t)`. There is no clipping,
rounding, imputation or technical B0 fallback.

## 3. Static fit and sequential information policy

Use the accepted full-development fitted model unchanged for the entire final period.
Do not refit or update scalers, Ridge coefficients, alpha or lambda using any final-test
label. This choice makes the final estimate a clean test of the system accepted at M6.

Feature construction walks final dates chronologically. A date may use development
history and earlier final-period observations only when those observations would have
been public before that date's 15:59 cutoff. The current date's official close and all
future rows are unavailable to feature construction and prediction.

The runner must separate prediction from evaluation:

1. Build and persist all predictions without joining the current/future official-close label.
2. Hash and close the prediction artifact.
3. Join frozen official-close labels only in the evaluation stage.
4. Produce the predeclared report without model or configuration changes.

## 4. Final-test population

The metadata-frozen interval is `2025-08-26` through `2026-09-04`, inclusive. Apply
the existing DQ01–DQ10, symbol intersection, 15:59 cutoff and missing-row rules exactly.
The exact eligible-date digest is unknowable without opening sealed contents; derive it
once during the authorized run and retain every included/excluded date with the frozen
reason code. Candidate and B0 must use the identical population, separately per symbol.

Pin the already recorded sealed source hashes from
`registries/pit_snapshot_manifest.json` in the MF manifest:

| Input | Recorded sealed SHA-256 |
|---|---|
| KBANK intraday | `9ea23fb847cd1fe3862178b2116feb840a79fc5e20cc239ec902503685200fbf` |
| ADVANC intraday | `4705f82ebc1dfec2dabfdd1a7f2fba531d5231edbb6e5ebd52684e6c9939804e` |
| Official daily | `b0479b8b129d5f1b262d77ac72d072afa2078889943d0685aaa91bf43e261f31` |

MF copies these metadata values without hashing or decoding sealed files. The authorized
M7 runner verifies the physical hashes immediately before semantic decoding.

## 5. Metrics and immutable report template

The primary result is row-level price RMSE in THB, reported separately for KBANK and
ADVANC against `B0_NO_CHANGE`. Also report MAE, OOS R² versus B0, median and P95 absolute
error, mean signed error, directional accuracy, zero-move accuracy and mean absolute
error in cutoff-price SET ticks. Cross-symbol pooling is diagnostic only.

Predeclare these report-only slices; none can change or route predictions:

- calendar year;
- cutoff price below 200 versus at least 200 THB;
- volatility low/middle/high using full-development `volatility_20d` thresholds:
  KBANK Q25 `0.0099387329019376`, Q75 `0.016593564971262607`;
  ADVANC Q25 `0.008917263053718451`, Q75 `0.014459998659416131`;
- retrospective zero/moving close and negative/zero/positive move direction.

Every slice includes its row count. Empty and small slices remain visible and receive
no pass/fail interpretation. There is no final-performance threshold and no post-test
selection.

## 6. Environment and executable freeze

The model-producing environment of record is Python `3.11.15`, NumPy `2.4.6`, pandas
`3.0.5`, scikit-learn `1.9.0` and PyArrow `23.0.1` on arm64 macOS. MF must verify that
the final runner can load the model and reproduce the frozen development probe in the
pinned environment. Exact package and platform values belong in the immutable manifest.

After implementation and all checks, pin:

- Git commit and clean-worktree status;
- every imported v5 pipeline module SHA-256;
- final config, model, target, feature, data-contract, scoring and snapshot manifests;
- Python/package/platform values;
- exact CLI command, output path and permitted input paths;
- report-template digest and authorization-record schema.

The proposed command shape is:

```text
python -m src.task3.versions5.pipeline.phase7_v52 \
  --manifest src/task3/versions5/registries/final_system_manifest_v52.json \
  --authorization src/task3/versions5/registries/final_test_authorization_v52.json \
  --output-dir artifacts/task3/v5_2/final-test-<authorized-run-id>
```

The exact command cannot be approved until those files exist and their hashes are
inserted into the final manifest.

## 7. MF implementation and dry-run scope

After approval, implement:

- `configs/final_freeze_v52.yaml` — all frozen values and permitted paths;
- `pipeline/phase7_v52.py` — sealed reader, static inference, prediction-first label join,
  metrics and immutable evidence;
- `registries/final_system_manifest_v52.json` — generated only after code/tests are final;
- `registries/final_test_authorization_v52.json.example` — schema only, never an approval;
- `templates/M7_FINAL_REPORT_TEMPLATE.md` — headings/tables fixed before results;
- focused tests for path isolation, label separation, PIT history, hashes, model loading,
  exact feature order, population equality, metrics and single-use authorization.

Run the full repository CI suite plus a development/fixture dry run. The dry run must
exercise the same code path while rejecting every `sealed` path. It must reproduce a
predeclared development probe and never create or inspect an authorization record.

MF performs zero research fits. Loading the already calibrated model and scoring
development fixtures are verification work, not additional selection.

## 8. Readiness gates

MF can become `DONE + READY + FREEZE` only when:

1. M6 acceptance and every frozen candidate value agree across protocol, config and manifest.
2. All target/data/feature/model/code/environment/template hashes match.
3. No search value, acceptance threshold, report slice or fallback decision remains open.
4. The static-model and chronological-information policies are enforced by tests.
5. Development/fixture dry run passes with exact coverage, label separation and serialization.
6. The worktree is clean at the pinned commit and the sealed test is still unread.
7. The owner approves the complete immutable manifest.

Passing MF does not open the test. `M7` becomes ready only after a second, explicit owner
authorization record names the exact manifest SHA-256 and one run ID.

## 9. Failure and deviation policy

Before sealed access, any failure returns MF to `NOT_READY`; fix, retest and generate a
new manifest revision. After sealed access begins, there is no automatic retry. Any
re-execution requires an owner-signed deviation record, unchanged frozen hashes and a
reported reason. A performance result can never justify a rerun or configuration change.

If prediction or evaluation fails, retain partial artifacts, access timestamps and the
failure report. Do not fall back to B0 silently. If research continues after results are
seen, this holdout becomes development information and a new future holdout is required.

## 10. Approval boundary

Approval of this plan authorizes MF implementation, development/fixture tests and
commits only. It does not authorize reading, hashing, decoding or evaluating the sealed
files. After implementation, the owner reviews the concrete manifest and separately
decides whether to freeze it. Opening M7 then requires another explicit authorization.
