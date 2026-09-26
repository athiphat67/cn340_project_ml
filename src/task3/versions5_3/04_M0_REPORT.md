# Task 3 v5.3 — M0 Target Screen Report

- Protocol: `5.3-next-trading-day`
- Evidence run: `v53-m0-20260917-f`
- Reproduction run: `v53-m0-20260917-e`
- MD: `DONE + READY + FREEZE`
- M0: `DONE + READY + FREEZE`
- Final-test access: `SEALED_NOT_LOADED`; historical exposure: `PREVIOUSLY_EXPOSED`

## Frozen development population

The calendar was mapped before feature eligibility. Development contains 1,118 common
origin/target pairs from `2021-01-04` through origin `2025-08-22`; origin `2025-08-25` is
`HORIZON_OUT_OF_WINDOW` because its next SET session is outside the development partition.

- Origin/target pair SHA-256: `03118e8c0add17eec50e45496de6ac2a1413450cb70fb001ef83afb1eb2fcefe`
- DQ01–DQ10: all PASS
- Missing in-window labels: none
- Sealed paths loaded: none
- Exposure record: `PREVIOUSLY_EXPOSED`, because changing horizon does not restore the final
  period used by v5.2 to untouched status

| Fold | Train after purge | Purged | Validation |
|---:|---:|---:|---:|
| 1 | 377 | 1 | 186 |
| 2 | 563 | 1 | 185 |
| 3 | 748 | 1 | 185 |
| 4 | 933 | 1 | 184 |

Each purged origin has `target_trade_date` equal to the validation block start, so its label was
not available for that fold's fit. Validation boundaries remain unchanged from the pinned parent
method.

## Target-screen result

Pooled OOF price-space metrics on the same 740 validation origin/target pairs per cell:

| Symbol | Target | Ridge RMSE | Ridge MAE | ExtraTrees RMSE | ExtraTrees MAE |
|---|---|---:|---:|---:|---:|
| KBANK | T0 raw close | 11.218781 | 9.485752 | 11.286516 | 9.536936 |
| KBANK | T1 gap | 1.774595 | 1.306127 | 1.780656 | 1.332326 |
| KBANK | T2 simple return | 1.776812 | 1.310094 | 1.780369 | 1.328386 |
| KBANK | T3 log return | 1.777273 | 1.311206 | 1.781353 | 1.329919 |
| ADVANC | T0 raw close | 41.736591 | 30.776499 | 40.114501 | 27.618341 |
| ADVANC | T1 gap | 3.153614 | 2.187897 | 3.153901 | 2.203942 |
| ADVANC | T2 simple return | 3.153667 | 2.189591 | 3.161178 | 2.212264 |
| ADVANC | T3 log return | 3.153212 | 2.189761 | 3.160234 | 2.213367 |

No T0/T2/T3 challenger clears the predeclared 2% improvement and stability gates against T1 for
both anchors. The registered recommendation is therefore:

| Symbol | Recommendation | Configured proposal | Frozen decision |
|---|---|---|---|
| KBANK | `T1_GAP` | `T3_LOG_RETURN` | `T1_GAP` accepted `2026-09-17` |
| ADVANC | `T1_GAP` | `T3_LOG_RETURN` | `T1_GAP` accepted `2026-09-17` |

The owner accepted the screen recommendation rather than retaining T3 as a structural choice.
The target manifest is `FROZEN`; downstream stages must read `T1_GAP` from that manifest rather
than the screen-time proposal in the config.

## Verification

- Runs `e` and `f` produced exactly equal 29,600 prediction rows, metrics, recommendations and
  verification payloads; timestamps and run-specific manifests are intentionally different.
- Calendar/weekend/holiday mapping, horizon containment, next-label join, fold purge, four target
  inverses, metric reference and target tie-break have fixture coverage.
- Full-vs-truncated, future-bar, same-day-close and next-session-label perturbation gates passed
  for both symbols.
- Canonical registries were published from run `f`; the target manifest pins the byte SHA-256 of
  its scoring manifest.
- Python 3.11 compile check passed; Task 3 v5/v5.3 tests passed (`118 passed`). The repository-wide
  suite could not collect two unrelated 30m test modules because
  `src.data_ingestion.normalize_itick_30m` is absent from the current working tree.

Runs `a`–`d` are retained with `INVALIDATED` records because the first implementation omitted the
required historical exposure field. They were superseded before target freeze and are not evidence.
