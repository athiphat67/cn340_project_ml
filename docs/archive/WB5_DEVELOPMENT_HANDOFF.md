# WB5 Development Handoff — Manual Local-to-Supabase Prediction

Latest repair baseline: [10 November incident and practical preview](PREDICTION_INCIDENT_2026_11_10.md). Local Morning inference now passes 4/4; the failed on-time run is preserved and explained there. Hosted/Official LIVE acceptance remains pending.

**Status: WB5 LIVE acceptance pending.** Migration 020 is now applied to the policy-pinned project with explicit user approval. The Dashboard is wired to stage a real current-window LIVE request in the durable local outbox when first-write approval is still off. Hosted/canonical writes remain disabled, and `VERIFIED LIVE` has not been established.

The notes below that describe missing migration/RPCs are the pre-approval snapshot. The **Urgent WB5 Continuation** section at the end records the superseding state and evidence.

## Existing Development Acceptance (WB1–WB5 local slice)

The prior handoff browser evidence remains valid for local experimental behavior only:

- Chrome ran one-click Fetch → persisted inputs/readback → readiness → inference → Local PostgreSQL for Morning and Afternoon on historical replay date `2026-11-09`.
- Morning job `e6c6cd51-9ff4-485a-abb3-13c2bf1b8b9c`, fetch `7d2dbad7-fe3c-4191-87ae-1a9c7c4de2f1`, run `3235d0f7-ef73-4918-8da0-9e7080d9b781`: four inference PASS, all readiness DEGRADED.
- Afternoon job `2e3bd387-b03f-422c-b7b2-f57da0874645`, fetch `b2407846-9197-45e7-aea3-38fac680f59a`, run `99f92f7c-25d9-4f09-8caf-dd32ded727ed`: four inference PASS, all readiness DEGRADED.
- Refresh, same-request retry, Local backend restart readback, and mock delivery hash idempotency were previously browser/DB verified. Eight mock hashes matched, zero mismatches; no mock data was written to Supabase.
- These remain `HISTORICAL_REPLAY` with `verified_live_eligible=false`; they do not prove the live schedule or Hosted delivery.

The browser currently open on the Mac was inspected during this continuation. It showed the Local prediction page and a completed Fetch activity, but no new prediction job for the selected date. No new Dashboard click-through or Hosted delivery is claimed for this continuation.

## Implementation Added in This Continuation

- `src/live_fetcher/operations/workbench_delivery.py` validates LIVE-only canonical envelopes against the accepted round contract, current trade date, inference/deadline times, snapshot identity, source revisions, event/receipt cutoffs, and task output shape. Replay/Experimental entries are always held.
- The dispatcher uses the existing fenced `DatabaseExecutionLease` and `record_round_request` implementation, stable canonical `request_key`, and reads back both `prediction_round_attempts` and the matching `prediction_round_slots` before reporting `DELIVERED`. Readback compares the exact immutable `request_payload`, persisted attempt fields, and timestamps by instant; database-assigned revision fields are validated separately.
- Local delivery attempts now have one durable row per retry. The transition from `DELIVERING` to terminal status updates the same attempt row rather than creating a second row. Errors and remote readback are retained in the local history.
- The read-only Hosted contract endpoint checks the policy-pinned project host, the full canonical table projection, the lease table projection, and publication of the four fenced RPC endpoints. It uses GET only and reports that write permission was not exercised.
- The local service was restarted after confirming both saved one-click jobs were complete; the read-only probe route returned HTTP 200 with the same pinned project and missing-contract result. Before restart the running process returned 404, confirming it had loaded stale server code.
- Local schema changes are additive: request/status fields on the local `workbench_delivery_outbox` plus the local `workbench_delivery_attempts` history table. The existing Docker volume `cn340-m2-durable-data` was retained. Before/after counts were unchanged: 14 runs, 84 prediction attempts, 8 experimental outbox rows, 2 one-click jobs; the new delivery-attempt table contains 0 rows. No experimental outbox row was promoted.

## Read-only Hosted Contract Evidence

The client source policy pins project ref `rnarovfalprbrnbjfgbo`; the configured project host matched that ref. The read-only request inspected the Supabase OpenAPI document and queried canonical relations with `limit=0` using the full intended column projections.

| Check | Result |
|---|---|
| Target host matches policy | PASS — `rnarovfalprbrnbjfgbo.supabase.co` |
| `prediction_round_attempts` and `prediction_round_slots` projection | Readable |
| `prediction_execution_lease` table | Not readable / unavailable |
| `acquire_prediction_execution_lease` | Not published |
| `renew_prediction_execution_lease` | Not published |
| `release_prediction_execution_lease` | Not published |
| `record_prediction_round_attempt_owned` | Not published |
| Write permission | Not exercised |
| Dispatcher `write_ready` | `false` |

The required RPC names were absent from the target's published API surface; no POST was attempted to test them. The old canonical relation is readable, but it is not sufficient for the fenced write contract. Dispatcher writes remain disabled by default and must not be enabled until the Hosted migration and separate first-write approval are complete.

The required migration is `supabase/migrations/020_prediction_global_execution_lease.sql`. It creates `prediction_execution_lease`, defines acquire/renew/release and assertion functions, wraps canonical attempt/outcome writers with lease fencing, revokes direct access to unfenced writer RPCs from `service_role`, and grants the owned wrappers to `service_role`. Applying it changes Hosted schema and writer permissions; it has **not** been applied.

## Integration and Timing Gaps

- The current Dashboard one-click still invokes WB1/WB2 Experimental persistence. Its outbox rows use `source_mode=EXPERIMENTAL`, have no `canonical_request`, and remain `EXPERIMENTAL_HELD`. This is intentional. There is no code path that converts old experimental results into LIVE canonical requests.
- The new Dispatcher can send only an already-built LIVE envelope from the accepted runtime. The Dashboard one-click is not yet wired to execute the accepted `run_round_batch` LIVE runtime and stage its resulting canonical request for this Dispatcher. Therefore the user-facing one-click Local-to-Supabase flow is not end-to-end yet.
- Existing `run_round_batch` enforces the configured event/receipt cutoffs, inference start, and deadline. Dashboard pre-window waiting plus permitted refresh is not integrated into its one-click flow. No timing contract was changed.
- No production/locality writes to canonical Hosted tables were made, no Hosted migration was applied, and no real market window was used. There is no `DELIVERED` or `VERIFIED LIVE` evidence.

Accepted timing remains from `configs/prediction_rounds.json`: Morning receipt cutoff 09:20 ICT, inference start 09:22, deadline exclusive 09:30; Afternoon event cutoff 12:30, receipt cutoff 12:50, inference start 12:52, deadline exclusive 13:00. Only a real execution plus matching Hosted readback completed before the corresponding deadline can establish `VERIFIED LIVE`.

## Verification in This Continuation

- Targeted WB1–WB4 and two-round regression suite including delivery changes: **293 passed**.
- Python 3.11 `py_compile` for changed Python modules: passed.
- `node --check public/dashboard/app.js`: passed.
- `git diff --check`: passed at verification time.
- Read-only Hosted probe: passed as a probe; its result is `write_ready=false` for the missing lease table and fenced RPCs.
- Local backend route: `GET /api/workbench/delivery/contract` returned HTTP 200 after restart; GET only, no write permission exercised.
- Local schema application/readback: passed; existing run/attempt/outbox/job counts were preserved.
- Mocked dispatcher test confirms exact attempt + slot readback is required for `DELIVERED`. Separate tests prove Experimental/Replay cannot dispatch and the Hosted-off gate holds a LIVE-shaped request.
- Browser acceptance for new Hosted Dispatcher: **not run**. The open page was inspected but no dispatchable LIVE job exists, and the target contract gate blocks writes.

## Required Approvals and Remaining WB5 Work

1. **Hosted migration approval:** explicitly authorize applying only `supabase/migrations/020_prediction_global_execution_lease.sql` to project `rnarovfalprbrnbjfgbo`. This alters the lease schema and Hosted RPC grants as described above. Do not apply it until approved.
2. After migration, repeat read-only contract and permission-surface verification. Before any first Hosted write, present the exact table/RPC, target project, principal (`service_role`), impact, and concrete canonical payload generated by a current-day LIVE run, then obtain separate explicit approval for that write.
3. Wire Dashboard one-click to the accepted LIVE runtime and its durable Local outbox, retaining Local result/provenance readback, per-slot status, retry/recovery, and the strict no-promotion rule for Experimental/Replay data.
4. Complete browser E2E for Morning and Afternoon, including failure/restart/retry and actual Hosted readback equality after approval. Run both rounds in their real windows to prove timestamps and on-time eligibility; until then state `PENDING LIVE VERIFICATION`.

No commit, push, deploy, Hosted migration, or Hosted/Canonical write was performed.

## Urgent WB5 Continuation — 2026-11-10

### Hosted migration and contract

- The user approved only `supabase/migrations/020_prediction_global_execution_lease.sql` for project `rnarovfalprbrnbjfgbo`. It was applied through the Supabase SQL Editor after read-only catalog checks showed the lease table and fenced functions were absent. Migration execution returned **Success. No rows returned**.
- SQL readback confirmed `prediction_execution_lease`, acquire/renew/release, and owned attempt/outcome RPCs. `service_role` has execute on the acquire and owned attempt path; direct lease-table read is false as intended, direct unfenced attempt RPC execute is false, and owned attempt execute is true. The migration also grants renew/release/owned-outcome to `service_role`.
- The SQL Editor / API catalog exposes all five fenced RPCs. Local `GET /api/workbench/delivery/contract` now returns `write_ready=true`, target matches policy, prediction projections are readable, all five RPCs are published, and `write_permission_exercised=false`. The lease table returning 403 to PostgREST is expected: it is private and accessed through the fenced RPCs.
- Impact: `service_role` direct calls to `record_prediction_round_attempt(jsonb)` and `record_prediction_round_outcome(jsonb)` are revoked. Writers must use owned RPCs under a lease. The repository’s accepted LIVE runtime is wired to those owned RPCs; any outside/legacy writer should be confirmed to use them before it next submits.
- No Hosted prediction/outcome write, Hosted migration other than 020, or Hosted schema change beyond 020 was made.

### LIVE path and local-only approval behavior

- `run_round_batch` can now run the accepted LIVE contract with the real clock and persist the exact canonical request in the verified local SQLite outbox while `defer_delivery=true`; this path does not call a Hosted write RPC or acquire a Hosted lease.
- The Dashboard one-click retains the actual cutoffs and pre-window waits. It refreshes before receipt cutoff, runs the existing LIVE adapters at the contract inference time, writes results/request/provenance to local PostgreSQL, and reports `AWAITING_APPROVAL` if the first Hosted write gate remains off. Retrying after approval reuses the same durable request/idempotency key instead of inferring again.
- After a Hosted write is permitted, the existing runtime uses the fenced lease/owned writer, and the local flow performs exact attempt and slot readback. `DEGRADED`, `BLOCKED`, `DELIVERED`, and Verified-Live eligibility remain separate.
- The default local environment reports `hosted_writes_enabled=false`. The separate first Hosted write approval is **still outstanding**. A current-day payload must be reviewed and approved before enabling it. No real timestamp is synthesized.

### Browser and database evidence

- Browser checked the real Hosted contract from the local Dashboard: target `rnarovfalprbrnbjfgbo.supabase.co`, lease shown as “private; fenced RPC only,” 5/5 fenced RPCs published, prediction schema readable, write permission not exercised.
- Browser submitted a LIVE one-click request for today’s Morning round with writes disabled. At `09:06 ICT` the persisted job was `RUNNING / FETCH`, job `0bf4480c-4356-4a3c-804e-a37524530b36`, fetch `7829bd0c-0e08-4513-8a0c-3ad4552bcb94`, run `35478624-53f3-4cf2-b046-6562c747a9d9`. This began Local fetch/preparation only. It is scheduled to refresh before the 09:20 receipt cutoff and wait for the 09:22 inference window. No candidate or Hosted result is claimed yet.
- Local PostgreSQL readback during the active job: 14 runs, 84 prediction attempts, 8 outbox rows, 0 delivery-attempt rows, 3 one-click jobs, and 7 fetch jobs. The existing run/attempt/outbox counts remain unchanged; only the new in-progress one-click/fetch jobs were added. Docker volume `cn340-m2-durable-data` was retained.
- The Dashboard LIVE request does not create a prediction job until inference runs. Current GET readback reports Hosted writes disabled. No `DELIVERED` or `VERIFIED LIVE` is claimed.

### Code and verification

- LIVE one-click now connects to the existing `local_data.run_live_round` / `dispatch_slots` / `run_round_batch` runtime; no new model runtime or adapter was added.
- Delivery contract probing treats the private lease table as RPC-only and checks five fenced RPCs. Dashboard status and retry states include `AWAITING_APPROVAL` and show the exact canonical request for review.
- Targeted regression suite: **147 passed** (`test_workbench_live`, `test_workbench_delivery`, `test_workbench_one_click`, `test_workbench`, `test_global_lease`, and `test_two_round_runtime`). Python compile, JavaScript syntax check, and `git diff --check` passed.
- Browser verified the post-migration read-only contract and saw the LIVE job progress from Dashboard. The current real-window run is still in FETCH; end-to-end inference and local request readback have not yet completed.

### Remaining acceptance

1. Let the current Morning job reach receipt refresh and the 09:22 inference window; inspect real per-slot status, source provenance, local PostgreSQL request readback, and exact candidate payload. If it misses the deadline, keep it local and do not backdate.
2. Before the first Hosted write, present the exact target project, RPC/table, `service_role` rights, immutable current LIVE payload and impact, then obtain the user’s separate explicit approval. Until then, keep `CN340_CANONICAL_WRITES_ENABLED` off.
3. If Morning cannot be delivered before 09:30, preserve the local evidence and prepare Afternoon under its 12:30 event cutoff, 12:50 receipt cutoff, 12:52 inference start, and 13:00 deadline.
4. Real Morning and Afternoon Browser E2E, Hosted readback, duplicate/retry, and on-time evidence are still required before WB5 can be called complete. Current status: **PENDING LIVE VERIFICATION**.
