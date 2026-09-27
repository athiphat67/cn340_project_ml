# Task 3 v5.2 — MF final-freeze readiness report

- Status: `AWAITING_OWNER_FREEZE`
- Implementation commit: `b5d709e1665be7155438b512789d350d2fe59c56`
- Candidate manifest: `registries/final_system_manifest_v52.json`
- Candidate manifest SHA-256: `afa682b5412862ea396c357d8bcc76d9bccfca9b0e29a3e3a28e177c745c459d`
- Final test: `LOCKED_NOT_READ`

## 1. Frozen candidate

MF implements the accepted static M5 Ridge system for both symbols. KBANK uses alpha
10 and ADVANC uses alpha 100; both use price-space lambda 0.10, target
`T3_LOG_RETURN`, information set `D0_TARGET_STOCK_ONLY`, and the registered eleven
F0+F1 features in exact order. The full-development fitted states remain unchanged
through the final period. There is no refit, clipping, rounding, imputation or technical
B0 fallback.

The prediction stage accepts feature-only frames. It writes and hashes the complete
prediction artifact before the evaluation stage receives official-close labels. Metrics,
report-only slices, cutoff, period and failure behavior are fixed in
`configs/final_freeze_v52.yaml` and `templates/M7_FINAL_REPORT_TEMPLATE.md`.

## 2. Access and authorization controls

The runner rejects any path component named `sealed` in development mode. Final mode
requires all of the following before source hashing or decoding:

1. a manifest with status `FROZEN` and final-test status `LOCKED_NOT_READ`;
2. matching hashes for all frozen non-sealed files, model and calibration artifacts;
3. the pinned runtime environment and a clean worktree;
4. one authorization record that names the exact manifest SHA-256 and final run ID;
5. proof that the authorization has never appeared in a prior access or run record.

After these checks, the runner persists `access_record.json` before attempting sealed
source hashes. An interrupted or failed attempt therefore consumes the authorization.
The CLI retains a technical-failure and failure manifest and prohibits an automatic
retry. The checked-in `.json.example` has status `EXAMPLE_NOT_AUTHORIZATION` and cannot
authorize final mode.

## 3. Manifest evidence

The candidate manifest was generated from a clean worktree at the implementation commit.
It pins 23 non-sealed files and artifacts, the exact candidate, environment, periods,
metrics, slices, final output path and command. Every frozen-file hash was rechecked after
generation.

An earlier generated candidate was superseded before owner freeze because its displayed
command depended on an unavailable `python` executable and its frozen-file set omitted
the protocol and authorization schema. The generator was corrected, committed and rerun
from a clean worktree. No sealed source was accessed by either candidate generation.

The three sealed source path/hash pairs were copied from the already recorded snapshot
metadata as required by the MF plan. Manifest generation did not open, hash or decode any
physical sealed file. The candidate manifest remains `AWAITING_OWNER_FREEZE`; changing it
to `FROZEN` requires a separate owner decision.

## 4. Development-only verification

Two independent development runs used the same candidate manifest:

| Run | Status | Gates | Rows per symbol | Final-test status |
|---|---|---:|---:|---|
| `mf-freeze-dry-run-a-20260911` | `PASS` | 17/17 | 36 | `LOCKED_NOT_READ` |
| `mf-freeze-dry-run-b-20260911` | `PASS` | 17/17 | 36 | `LOCKED_NOT_READ` |

Both runs loaded only:

- `development/official_daily.parquet`
- `development/intraday_KBANK.parquet`
- `development/intraday_ADVANC.parquet`

The eligible-date digest was
`4b6b081233e4b9d04bd85bdbc48d8cdabf404df97562586992531fac1eae4647`.
Predictions, evaluated predictions, metrics, slices, population and technical-failure
artifacts matched byte-for-byte across the two runs. The prediction SHA-256 was
`0c00134ad1e3d57932904545133da00efeb9b429f355aa2e1a8e9d5b4768fcfc`.

Repository verification also passed:

- focused MF tests: 10 passed;
- full suite: 885 passed, 1 skipped, 217 subtests passed;
- Python compilation and `git diff --check`: passed;
- experiment registry: 16 columns and unique experiment IDs.

## 5. Readiness decision

Implementation, hash, isolation, serialization, deterministic replay and report-template
gates are complete. One MF exit gate remains: the owner must review and accept the exact
candidate manifest. Until that happens, MF remains `AWAITING_OWNER_FREEZE / NOT_READY`,
M7 remains locked, and no authorization record exists.

Accepting this manifest would freeze the executable system only. It would not authorize
opening M7. A later, separate authorization must name the SHA-256 of the resulting
`FROZEN` manifest and the exact one-time run ID.
