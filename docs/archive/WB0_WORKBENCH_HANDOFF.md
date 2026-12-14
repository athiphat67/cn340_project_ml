# WB0 — Local Prediction Workbench Baseline

Status: **WB0 documentation complete. Ready to start WB1.**
Baseline accepted: 2026-11-10 ICT. This is a development handoff, not approval to run a live prediction or write production data.

## Read these first

1. [M1/M2 Final Development Handoff](M1_M2_FINAL_HANDOFF.md) — accepted commands, local services, contracts, and outstanding live gates.
2. [M1 Training–Inference Baseline](M1_TRAINING_INFERENCE_BASELINE.md) — data parity, preprocessing, source limitations, and inference compatibility.
3. [Repository instructions](../../AGENTS.md) — preserve the uncommitted tree; keep production operations separately authorized.

Do not repeat M1/M2 or full-repository audits without contradictory evidence or a new failure. The handoff documents and current CLI are the source of truth for M1/M2 behavior. Recheck only that the documented local services, selected inputs, and source cache are available before a run.

## Accepted baseline

| Capability | Development evidence | Operational boundary |
|---|---|---|
| Pi MT5 ingestion | Existing Wine/Windows bridge; content-addressed fetch; incremental M1/D1 persistence and complete readback | Pi demo data is degraded; timed receipt windows remain unverified |
| Durable local store | PostgreSQL 16 and PostgREST, named volume retained across restart | Local-only containers; preserve `cn340-m2-durable-data`; never recreate the volume |
| Input selection | Stored M1/D1, same-fetch Pi D1 cross-check, configured Yahoo cache, frozen event cutoff and replay-only receipt relaxation | Historical receipt times cannot prove historical on-time availability |
| Training/inference alignment | Reference preprocessing parity; existing Task 2 and Task 3 adapters; M2 regression locked | Do not retrain, change features, targets, weights, cutoffs, or fallback semantics in WB1 |
| Adapter flow | Eight November 9 replay slots passed Snapshot → Adapter → Inference from persisted inputs after database restart | All eight were DEGRADED; inference pass is not live readiness |
| CLI | `local_data start`, `restart`, `status`, `serve`, `fetch`, `preview` | `fetch` writes only to the loopback-guarded local database; `preview` reads persisted inputs |
| Yahoo external history | Existing fetch → manifest review → validation → append/readback path; seven symbols cached | Refresh before asserting current freshness; malformed rows remain quarantined |

The 12:29-open / 12:30-end rule is accepted and regression-frozen: that observed M1 bar is admitted for the afternoon cutoff; the next bar ending 12:31 is excluded. M1/D1 derived daily values are admitted only when OHLCV agrees with Pi D1. Task 3 receives its training-compatible flagged session fills; Task 2 keeps its existing adapter policy.

Live on-time verification is a separate milestone. It requires actual in-window receipt/recorded clocks, cutoff-specific required inputs, inference after 09:22 or 12:52, and persistence before 09:30 or 13:00. Post-close previews, historical replay, parity, and adapter tests do not satisfy that milestone.

## WB1 architecture decision

Build a thin **local control plane around the accepted CLI**, not another ingestion pipeline. Keep the Dashboard as the control surface, the Python backend as the only execution host, and local PostgreSQL as the durable experimental store. Keep the existing adapters and feature builders as the only inference implementation.

The first vertical slice is **one selected slot: Task 2 Morning for ADVANC**. The backend validates a request, starts the existing persisted-input preview path, records stage/progress, and stores the result and its evidence as a new experimental attempt. The Dashboard submits the request and polls its job. The runner may read Pi data only through the existing local store; the Dashboard never connects to MT5 or Supabase directly.

WB1 must first confirm that the local API wrapper can call the accepted CLI with a loopback-only database URL. The current CLI lifecycle helper guards local URLs, while the prediction CLI has its own Supabase project identity check. Do not weaken either guard to make the integration pass. If the API cannot safely select the existing local database, stop at that boundary and add an explicit local-storage dependency-injection path before implementing job control.

### Integration boundaries

| Boundary | WB1 rule |
|---|---|
| Fetch and data persistence | Call the existing `operations.local_data` / `operations.local_fallback` code and current `SupabaseStorage` methods. No replacement collector, schema, or model-input provider. |
| Inference | Call the configured release registry, `LocalProvider`, `build_snapshot`, and existing adapter. Keep targets, weights, feature construction, fallback behavior, and cutoffs unchanged. |
| Dashboard/backend | Add a local-only workbench route to the Python server. Use validated JSON requests and asynchronous job IDs so an HTTP timeout cannot silently repeat inference. |
| Experimental persistence | Add local-only `workbench_runs` and append-only `workbench_attempts` tables to the existing local Postgres installation. Store snapshot, input lineage, release/config identity, quality, output, warnings, and timestamps. Use run/attempt IDs so repeated experiments produce distinct records. |
| Canonical persistence | No experimental request may call canonical prediction/outcome RPCs, populate canonical tables, or alter Verified-Live metrics. No production or hosted migration. |
| Outcomes and metrics | Defer experimental outcome writes and scoring until WB4. Keep the current canonical evaluator as the source for Verified-Live metrics. |

At WB1, `workbench_runs` records request and job state; `workbench_attempts` records each inference result and its immutable evidence. This is enough for the first slice. Add a separate outcome table only when WB4 is approved and its uniqueness, finality, and correction rules are specified. Keep migration changes local to the existing Postgres rehearsal.

### Temporal and readiness rules

- Normal previews continue to enforce actual event, receipt, and ingestion bounds. Historical replay retains real late receipts and relaxes receipt admission only under the existing replay flag; event cutoffs stay fixed.
- The Dashboard must label `preview`, `historical replay`, and any future `LIVE` evidence distinctly. It must not use replay or after-hours preview results as on-time proof.
- Present adapter state, input quality, execution, local persistence, and live eligibility as separate fields. A successful inference with demo or fallback inputs remains `DEGRADED`.
- For WB1, display readiness as the adapter's explainable `GOOD` / `DEGRADED` / `BLOCKED` decision plus its actual reasons and per-source coverage. Do not introduce a weighted readiness percentage until the manifest defines expected coverage units and that calculation has been reviewed.
- Show missing input/fallback warnings that the adapter already emits. Do not convert them to confidence or permit a UI override of a mandatory model gate.

## WB1 acceptance: one real persisted-input run

Development acceptance passes when, against the existing local Postgres volume:

1. User starts the existing local service and opens the Dashboard.
2. User selects a supported trade date and ADVANC / Task 2 / Morning.
3. Dashboard submits one request and receives a stable job ID; repeat-click/retry does not create duplicate inference for that job.
4. The backend reads persisted local inputs and returns the same snapshot/adapter decision as the existing CLI for the same date and mode.
5. One experimental run and attempt are stored locally with input snapshot ID, source receipts/ingestion, release ID, mode, output, quality, warnings, start/finish times, and database readback confirmation.
6. Dashboard reload reads the persisted run and shows the output and degraded/readiness reason.
7. A second explicit Run creates a separate attempt; a retry of the first job is idempotent.
8. Before and after local database checks show the canonical prediction slots, attempts, outcomes, and Verified-Live metrics have not changed.
9. Restarting Postgres against the existing named volume preserves both experimental records and their readback.

This proves **development end-to-end behavior**. It does not prove fresh ingestion, market-window readiness, production deployment, real Supabase writes, or on-time LIVE delivery. WB1 can be development-accepted while the separate live on-time gate remains pending.

## WB1–WB5 sequence and handoffs

| Workbench phase | Scope | Handoff evidence required before the next phase |
|---|---|---|
| **WB0 — Baseline alignment** | Record accepted M1/M2 foundation, integration decision, boundaries, and WB1 acceptance | This document plus the two M1/M2 source-of-truth documents. No source or pipeline re-audit. |
| **WB1 — Dashboard vertical slice** | Local backend job control, Dashboard run/progress/result, local experimental run/attempt persistence; one ADVANC Task 2 Morning slot | Demonstrate all nine WB1 acceptance points. Record exact command, selected date/mode, job/run IDs, local DB readback and unchanged canonical counts. |
| **WB2 — Full slot workspace and readiness** | Expand run selection to all eight registered slots; expose existing per-source coverage and adapter diagnostics | For each slot, compare Dashboard decisions against the persisted CLI preview for the same inputs; exercise mandatory-missing, optional/fallback, and degraded cases. No adapter contract changes. |
| **WB3 — Operational reliability and history** | Run history, retry/recovery semantics, export, job cancellation boundaries, service health and restart behavior | Show distinct reruns, idempotent transport retry, recoverable job state after backend restart, valid JSON/CSV, and safe failure during DB/API loss. |
| **WB4 — Experimental outcomes and metrics** | Experimental actual reconciliation, explicit cohort/attempt selection, experimental scoring and Dashboard evaluation | Persist and read back one validator-approved experimental outcome locally; recompute a known fixture by hand; demonstrate zero effect on canonical outcomes and Verified-Live metric responses. Approval required for shared metric/population definitions. |
| **WB5 — Live operational verification** | Scheduled/manual in-window run using current Pi and Yahoo receipts; assess local persistence and Mac reliability | Observe actual morning and afternoon cutoff windows and prove receipt/recorded times, required input gates, inference start, successful persistence and exclusive deadline. Keep results experimental unless canonical rollout receives separate authorization. |

WB2–WB5 reuse M1/M2 evidence and scripts. Reopen only the specific component whose contract or evidence fails. Live on-time verification is not inferred from any development acceptance above.

## First WB1 work session

1. Confirm the existing Docker containers/volume and local API proxy with `local_data status`; start the documented local service if needed. Do not create another database or reset the named volume.
2. Inspect the current local server routes and Dashboard entry points, then prepare a scoped WB1 diff. Keep it to the local API, workbench job/run persistence, one Dashboard view, and focused regression coverage.
3. Resolve the loopback storage-boundary question above without relaxing the existing project/URL guards.
4. Run the nine WB1 acceptance checks against existing persisted data. The user authorizes WB0 documentation only; WB1 edits and database writes require their own approval under repository workflow.
5. At handoff, report changed files, command and slot used, local run/attempt readback, canonical before/after counts, checks, and any live gate still pending.

## Explicitly deferred

Do not duplicate the MT5 bridge, Yahoo cache refresh, M1/D1 normalization, parity checks, Postgres lifecycle, snapshot selection, feature builders, model adapters, or two-round contract. Do not introduce cloud job hosting, a broker, a second database, model retraining, a new dependency, a hosted migration, production predictions, or production outcomes in WB1.
