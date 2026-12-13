# WB3 Development Handoff — Operational Reliability & Recovery

**Status: WB3 COMPLETE / READY FOR WB4 (Local Development Acceptance)**
**Environment:** Local dashboard + existing Local PostgreSQL volume, verified 10 Nov 2026 (Asia/Bangkok)

## Delivered

- Durable backend startup recovery for queued/running Prediction and Fetch jobs. Interrupted predictions resume only slots with no stored attempt.
- Same-process scheduling guard plus an atomic PostgreSQL claim (`QUEUED` → `RUNNING`) to keep a second backend from executing a job already claimed by another process. A unique `(run, round, task, symbol)` index prevents duplicate attempt writes.
- Durable cancellation at safe worker boundaries; cancelled prediction jobs can retry under the same run ID and retain completed attempts.
- Dashboard service/database health, active job state, recovery/failure reasons, cancellation, same-request fetch retry, and JSON/CSV history exports.
- Additive local-only workbench columns and indexes. No model contract, cutoff, adapter, canonical table, hosted schema, or Docker volume changes.

The local schema adds selection/cancellation/recovery metadata to `workbench_runs` and `workbench_data_jobs`, plus the unique workbench-attempt slot index. `ensure_schema()` applies these additive changes against the existing Local PostgreSQL database; the existing volume was retained.

## Acceptance Evidence

| Scenario | Evidence |
|---|---|
| Dashboard Prediction recovery after backend restart | Dashboard-created Historical Replay run `14f0e511-c980-4ee0-b953-7317ff158f8f` had 2 stored attempts when the old backend stopped. The current backend reported `Resumed after backend restart`; the same run completed with 8 unique slots and 8 attempts. Browser Refresh displayed all morning/afternoon results and Bangkok submit/finish times. |
| Fetch recovery after backend restart | Local Experimental Fetch job `fce8e671-7eb2-4f66-b663-c65a0de46e3c` was seeded in persisted `RUNNING` state to represent a stopped worker, then recovered on backend startup. It completed Yahoo validation with 584 accepted rows, 584 local readback rows, and six rejected rows explained by the existing validator. Pi MT5 was not selected. |
| Cancellation and retry | Dashboard run `7a1f1c56-a0fd-49b5-8048-610b7157a395` selected Task 2 / ADVANC + KBANK / Morning. Dashboard cancellation persisted `CANCELLED` with one completed attempt. **Retry same request** resumed the missing slot and completed with 2 distinct slots / 2 attempts under the same ID. Browser history showed `Retry requested`. |
| Database connection failure | Paused (not stopped or removed) `cn340-m2-durable-db`; Dashboard health reported `Backend AVAILABLE · Local database UNAVAILABLE` with the Docker paused-container reason. Unpause restored `AVAILABLE`. |
| PostgreSQL restart persistence | Confirmed the existing `cn340-m2-durable-data` volume was mounted, restarted only its container, and read back the same 12 runs / 76 attempts / 2 fetch jobs recorded before restart. The later Fetch recovery smoke added one Experimental Fetch job; no rows were removed. |
| History and exports | Dashboard refreshed durable history after backend and DB restarts. JSON export returned 9 runs for 2026-11-09; the recovered 8-slot run read back as COMPLETE. JSON retained attempt results and provenance. CSV export returned HTTP 200 (`text/csv`, 411,654 bytes) with model release, snapshot, outputs, warnings, source provenance, required inputs, and result JSON. Browser displayed successful JSON/CSV export confirmations. |
| Experimental/canonical isolation | All acceptance prediction runs used `HISTORICAL_REPLAY`; DB/export readback confirmed `verified_live_eligible=false` for every attempt in the recovery and retry runs. Existing adapter diagnostics remained `DEGRADED` and visible in the Dashboard. No Workbench write path was directed to Canonical LIVE. |

The Dashboard run recovery row and the cancelled-then-retried two-slot table were visibly checked in Chrome at `http://127.0.0.1:7860/#/predictions`. The verified predictions were Task 2 `Not Up` / `Up`; the Dashboard retained `DEGRADED` readiness from source diagnostics. This is development acceptance only, not on-time/live-market verification.

## Verification

Passed:

```sh
.venv/bin/python -m pytest tests/test_workbench.py tests/test_live_fetcher.py tests/test_local_data_handoff.py tests/test_local_fallback.py tests/test_batch_e_adapters.py tests/test_rounds_api.py tests/test_yahoo_external_daily.py -q -p no:cacheprovider
# 147 passed
.venv/bin/python -m py_compile src/live_fetcher/operations/workbench.py src/live_fetcher/operations/server.py
node --check public/dashboard/app.js
git diff --check
```

The recovery/idempotency tests cover a second worker finding a job already claimed, single-process duplicate scheduling, run/fetch startup recovery, partial fetch failure, stable retry identity, exports, and local dashboard GET-only health/export routes.

## Operating the Local Workbench

1. Start the existing local service with `./scripts/run_live_fetcher_local.sh`.
2. Open `http://127.0.0.1:7860/#/predictions` and use the Prediction Workbench.
3. Use **Check service health** after a restart or connection issue. Runs and Fetch jobs are read from Local PostgreSQL; recovery is automatic at startup and on health refresh.
4. Cancel a queued/running job from its history row. Retry a cancelled/failed run with **Retry same request**; use **Rerun as new run** only to create a separate experiment.
5. Export the selected trade date as JSON or CSV.

## Boundaries / Known Limitations

- Development acceptance used historical inputs. No live/on-time eligibility is implied; WB5 remains responsible for that verification.
- The Fetch restart proof used a persisted `RUNNING` test state and the real Yahoo validation/persistence path. A hard `SIGKILL` during an external Pi MT5 Fetch was not forced; recovery code and regression coverage include that durable state transition.
- Atomic job claiming is covered by SQL-claim behavior tests and duplicate-scheduling tests, but no sustained multi-process load/stress test was run.
- Existing diagnostics can yield `DEGRADED`; recovery does not change adapter readiness, fallback approval, cutoffs, or model contracts.
- One pre-existing failed Fetch remains visible in History (`Pi fetch failed`; Yahoo `yfinance` unavailable for that older job). The later successful Fetch and independent Fetch recovery smoke show partial/failure reporting and local readback; this historical failure was not erased.
- WB4 can proceed to Outcomes/Metrics using these durable Experimental Runs. Keep those metrics separate from Canonical LIVE and do not reinterpret `verified_live_eligible=false` as a live signal.
