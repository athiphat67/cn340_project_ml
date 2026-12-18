# WB2 — Development Handoff

Status: **WB2 DEVELOPMENT ACCEPTED / READY FOR WB3.** This handoff records local development acceptance on 2026-11-10 ICT. It does not certify live on-time delivery.

Read this with [WB0 baseline](WB0_WORKBENCH_HANDOFF.md), [WB1 handoff](WB1_DEVELOPMENT_HANDOFF.md), [M1/M2 handoff](M1_M2_FINAL_HANDOFF.md), and [training/inference baseline](M1_TRAINING_INFERENCE_BASELINE.md). WB2 wraps the accepted pipeline, local database, registry, and adapters; it does not replace them.

## Delivered

- The existing **Predictions** dashboard now controls local Pi MT5 and Yahoo daily refresh, existing adapter readiness checks, and WB1 prediction runs for any selection across Task 2/3 × ADVANC/KBANK × Morning/Afternoon.
- Fetch uses the existing `local_data fetch` Pi path and the Yahoo fetch → manifest → validator path. Pi persistence is guarded to the loopback PostgreSQL. Validated Yahoo rows are written and read back in the new local-only `workbench_yahoo_daily` table; no Yahoo cache `--apply` or Hosted write is used.
- Prediction reads the existing local Pi store plus the local Yahoo overlay through `SupabaseStorage.read_daily_references`; hosted storage remains read-only for legacy cached data. M1/M2 snapshots, event/receipt bounds, adapters, registry, model weights, and fallbacks stay authoritative.
- Durable fetch jobs live in `workbench_data_jobs`; each source reports its own queued/running/pass/blocked state and persistence/readback details. A failure in one source does not cancel the other. Fetch retries use a UUID idempotency key, and reusing it with a different selection is rejected. The UI disables the Fetch button while a request is in flight and retains the key across a transient submission/polling error.
- Readiness runs the actual persisted-input adapter preflight per selected slot. It reports adapter/snapshot/freshness status, release-required input contracts, actual blocker/fallback warnings, observed source row counts, quality, and source event/receipt times. `verified_live_eligible` is always false for this experiment.
- The existing compact result tables, run history, status badges, and Asia/Bangkok timestamps remain the presentation. No new runtime dependency was added.

## Run locally

Keep the existing `cn340-m2-durable-data` named volume and local services. Do not run a reset or volume recreate command.

```bash
./scripts/run_live_fetcher_local.sh
```

Open `http://127.0.0.1:7860/#/predictions`, select the trade date, round, input mode, tasks, symbols, and sources, then use **Fetch / refresh inputs → Check input readiness → Run selected slots**. Historical Replay is for development only. `Current receipt window` preserves the normal model cutoff and receipt gates. On-time market-window verification remains WB5.

The data preparation API is local/same-origin and the server remains loopback-bound. The external Yahoo store is read-only during this flow. Only local experimental tables receive workbench writes.

## Browser and database acceptance

Browser-tested in Chrome on `http://127.0.0.1:7860/#/predictions`:

| Check | Evidence |
|---|---|
| Fetch both sources | Job `b3a44de7-7a3a-4361-843a-d1bac2f7ee49` completed. Pi stage fetch ID `1f5270c064d156c8d12a3a736324e9bc016be62e387079e494f6acc514765671`: 2,385 submitted and read back. Yahoo: 585 validated and read back locally; validator quarantined five invalid/missing-ohlc rows. |
| Fetch request retry | Same-origin POST using the same job UUID returned the existing `COMPLETE` job. Database job count remained 2; no fetch was enqueued again. |
| Historical replay readiness | Dashboard returned all 8 selected slots: 8 `DEGRADED`, 0 `GOOD`, 0 `BLOCKED`; snapshots/adapters/freshness passed, required contracts and observed source counts/timestamps were visible, Task 3 displayed its actual authorized fallback and XD-ledger warnings, and Live eligible was NO. |
| Mandatory missing / not ready | A current-window preview for 2026-11-10 returned 4 Morning `DEGRADED` and 4 Afternoon `BLOCKED`. The actual Task 2 Afternoon blocker was `target_final_expected_m1_unobserved` for the required 12:29–12:30 ICT bar. It was not overridden. |
| Prediction after persisted-input refresh | Dashboard run `81afd076-c33c-4ed5-a2c6-713a67a39cdd` completed and displayed all 8 rows (8 inference PASS, all 8 DEGRADED, none Live eligible). SQL confirmed 8 durable attempts. The latest Yahoo input receipt was 2026-11-10 04:15:42 ICT, matching the local refresh, proving the adapter consumed the persisted local Yahoo overlay. |
| Retry and refresh | Dashboard Retry same request returned the same run ID. Refreshing the run list and reloading the page, then selecting 2026-11-09, read back the latest run and its 8 results. |
| Local experimental readback | Final local counts: 8 runs / 64 attempts, 2 fetch jobs, 585 Yahoo rows, and 46,552 rows in the existing Pi MT5 table. Local public tables were `mt5_batch_e_bars`, `workbench_runs`, `workbench_attempts`, `workbench_data_jobs`, and `workbench_yahoo_daily`. No canonical prediction/outcome/metrics table exists in this local database and no such write was made. |

The earlier fetch job `2e81aa2c-c559-4713-b065-23b13b79c44e` failed before the server subprocess was switched to the repository `.venv` (`yfinance` was unavailable under system Python; the UI also initially misclassified a downstream Pi preview failure as a Pi persistence failure). The subsequent `.venv` fetch above passed with database readback. The failed job remains visible as an honest failure record.

## Verification

```text
.venv/bin/python -m pytest tests/test_workbench.py tests/test_local_data_handoff.py tests/test_local_fallback.py tests/test_batch_e_adapters.py tests/test_rounds_api.py tests/test_yahoo_external_daily.py -q -p no:cacheprovider
105 passed

.venv/bin/python -m py_compile src/live_fetcher/operations/workbench.py src/live_fetcher/operations/server.py src/live_fetcher/operations/local_data.py src/live_fetcher/operations/local_fallback.py
node --check public/dashboard/app.js
git diff --check
```

Tests cover local Yahoo overlay/adapter read-through, fetch idempotency and request-key mismatch, one-source failure with other-source success, and existing M1/M2 adapter/round regressions. A direct Task 3 persisted preview after the overlay fix showed local Yahoo receipt timestamps in its snapshot provenance and the existing authorized degraded fallback warning. Browser E2E then completed all eight slots from those inputs.

No hosted migration, remote write, production/canonical write, deploy, commit, or push was performed. The existing Docker volume was retained.

## Limits carried into WB3

- No coverage percentage is displayed: current release contracts mix bar and daily-reference requirements with different symbol sets, lookbacks, optional inputs, and minimum record rules; there is no reviewed common denominator. The UI shows the adapter-defined minimum and observed counts rather than inventing a percentage.
- `DEGRADED` can still produce a valid experimental prediction; it does not mean Live-ready. Historical Replay relaxes receipt admission only as the existing implementation allows; it does not move the event cutoff or prove data was on time.
- Readiness is calculated on demand and is not persisted as a separate immutable readiness-run artifact. Fetch jobs and prediction attempts are durable.
- Browser/development acceptance does not verify live session freshness, scheduled delivery, production endpoints, hosted persistence, or deployment. Those remain explicitly outside WB2 and live on-time evidence belongs to WB5.

## WB3 handoff

Proceed with WB3 reliability/history work using the current job/run APIs and local tables. Focus on backend restart recovery/reconciliation of jobs left `RUNNING`, cancellation boundaries, and safe status behavior when PostgreSQL or PostgREST is unavailable. Reuse current source workers, idempotency keys, attempt records, and selection validation. Do not re-audit M1/M2 or alter model inputs/cutoffs. Keep outcomes and scoring deferred to WB4 and on-time verification deferred to WB5.
