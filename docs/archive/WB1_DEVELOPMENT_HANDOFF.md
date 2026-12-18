# WB1 — Development Handoff

Status: **WB1 COMPLETE / READY FOR WB2.** Browser acceptance completed on 2026-11-10 ICT against the existing local PostgreSQL volume.

Read this with [WB0 baseline](WB0_WORKBENCH_HANDOFF.md), [M1/M2 handoff](M1_M2_FINAL_HANDOFF.md), and [training/inference baseline](M1_TRAINING_INFERENCE_BASELINE.md). WB1 uses the accepted local inputs and adapters; it does not establish live on-time readiness.

## What is delivered

- The existing local dashboard now has a Local experimental workbench under Predictions. Select a date, Morning/Afternoon/Both, Preview/Historical Replay, either or both Tasks, and ADVANC/KBANK; submit and inspect durable run history after refresh. Each persisted run offers **Retry same request** (same idempotency UUID) and **Rerun as new run** (new UUID).
- `POST /api/workbench` creates a stable run ID and queues the existing persisted-input `local_data preview` CLI for each selected slot. `GET /api/workbench?date=YYYY-MM-DD` reads the run and append-only per-slot attempts from local PostgreSQL.
- The backend creates only `public.workbench_runs` and `public.workbench_attempts` in the existing local database. It enforces the approved loopback database URL and binds the service to loopback. Existing M1/M2 snapshots, registry, adapters, cutoff, and model contracts remain the inference path.
- Each attempt retains the CLI result JSON, including snapshot/release identifiers, output, readiness/input quality, warnings, and source provenance. A repeated request using the same UUID returns the existing run and does not enqueue work; a new Run creates a separate run and attempts.
- When `.venv/bin/python` exists, the backend invokes the CLI with that repository environment so model-only dependencies such as Task 2 Torch are available.

## Run it

Start the existing local services without recreating the database volume, then run:

```bash
./scripts/run_live_fetcher_local.sh
```

Open `http://127.0.0.1:7860/`, choose **Predictions → Local experimental workbench**, select a date/mode/round/tasks/symbols, then press **Run selected slots**. Use **Refresh runs** or refresh the page to read the persisted history. For on-time validation, use a current `PREVIEW` only within the accepted market windows; `HISTORICAL_REPLAY` is development evidence only.

The local API accepts only the loopback dashboard Origin for browser submissions (or the existing local fetch secret). The server binds to `127.0.0.1`.

## Development acceptance evidence

On 2026-11-10 ICT, the dashboard page and backend were exercised against the existing `cn340-m2-durable-db` container using the repository's `.venv` and `2026-11-09` historical replay:

| Evidence | Result |
|---|---|
| Dashboard page | `GET /` returned HTTP 200 and served date, round, mode, task, symbol, Run, and Refresh controls. |
| Dashboard workbench API | Same-origin `POST /api/workbench` returned HTTP 202 and a stable run ID; `GET /api/workbench?date=2026-11-09` returned persisted rows. |
| Browser interaction | In Chrome at `http://127.0.0.1:7860/#/predictions`, selected 2026-11-09 / Both / Historical Replay / Task 2+3 / ADVANC+KBANK, submitted the run, observed RUNNING progress, then COMPLETE, expanded warnings, refreshed the page, and confirmed run history remained. |
| All eight registered slots | Run `2e5971ea-1f78-4dee-a904-18f1307fb5ff`: **COMPLETE, 8 attempts, 8 inference PASS** across Task 2/3 × ADVANC/KBANK × Morning/Afternoon. All eight report `readiness=DEGRADED` and `verified_live_eligible=false`; the stored source quality/provenance and adapter warnings explain the degraded inputs. |
| Idempotent retry | Browser **Retry same request** on run `1edb9ff3-8965-4599-ae98-b2b56c32828b` returned the same `COMPLETE` run. SQL confirmed the six-run / 48-attempt total did not increase. |
| Separate reruns | Browser **Rerun as new run** completed with run `b05985d4-97dd-416a-85d3-6fbf9ea3f2cd` (8/8 PASS). Its progress reached COMPLETE in the Dashboard. A second browser rerun, `1edb9ff3-8965-4599-ae98-b2b56c32828b`, also completed 8/8 PASS. Each has a distinct run ID and eight attempts. |
| PostgreSQL restart | Restarted `cn340-m2-durable-db` without deleting or recreating its named volume. Afterwards, the successful run and its 8 attempts remained readable through both API and SQL. Totals: 3 runs / 24 attempts. |
| Local input table | `public.mt5_batch_e_bars` was 39,397 rows with maximum `recorded_at=2026-11-09 19:40:21+00` immediately before and after the database restart. |
| Local schema boundary | The non-system local tables are `public.mt5_batch_e_bars`, `public.workbench_runs`, and `public.workbench_attempts`; no local canonical prediction, outcome, or verified-metrics tables were present or written. No hosted database or production endpoint was used for persistence. |
| Final readback | Six runs / 48 attempts; 40 PASS and 8 BLOCKED. All 48 attempts explicitly store `verified_live_eligible=false`. The two early runs preserve four Task 2 Torch blockers each; the four later runs each have 8/8 PASS. |

The earlier Torch-blocked runs were useful failure evidence: before the repository-environment fix, the server process launched under system Python and Task 2 could not import Torch. The successful run was made after restarting the server with the fix and using `.venv/bin/python`; the blocked attempts remain visible in history.

Historical replay proves adapter execution against persisted inputs, **not** current freshness, on-time receipts, or scheduled delivery. Live on-time verification remains a WB5 gate.

## Verification

```text
.venv/bin/python -m pytest tests/test_workbench.py tests/test_local_data_handoff.py tests/test_local_fallback.py tests/test_batch_e_adapters.py tests/test_rounds_api.py -q -p no:cacheprovider
96 passed (final acceptance rerun: 0.55s)

.venv/bin/python -m py_compile src/live_fetcher/operations/workbench.py src/live_fetcher/operations/server.py src/live_fetcher/operations/local_data.py
node --check public/dashboard/app.js
git diff --check
```

All listed checks completed successfully. No hosted migration, deploy, push, or commit was performed.

## WB2 handoff

WB1 is development-accepted and ready for WB2. The next milestone should focus on readiness detail and slot diagnostics against the existing per-source provenance, including representative mandatory-missing and fallback cases. Keep the frozen model/cutoff behavior. The `DEGRADED` replay results above are not LIVE evidence. Backend crash recovery/cancellation and experimental outcomes/metrics remain later milestones.
