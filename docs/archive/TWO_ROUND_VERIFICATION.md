# Two-round database and deployment verification

## November 9 market-data preparation

With user authorization, migration 014 was applied to project
`rnarovfalprbrnbjfgbo` after isolated PostgreSQL 18 verification. Its SHA-256 is
`126112c30f7ec0428c3326fa55116e6890213e9c1ce936abcc746187f5fc2c00`.
It extends the Yahoo M1 symbol constraint for KKP and TISCO. A validated
Yahoo run appended 4,809 KKP and 4,165 TISCO bars; readback for November 6
returned 299 and 268 bars respectively. Yahoo bars are degraded, and are not
automatically qualified as live prediction input.

Migration 015 was applied after isolated PostgreSQL 18 verification. Its
SHA-256 is `78d87193d54fd1f2021c075b3f6f4f109cb4901af0288c2249abed18b161a626`.
It creates `yahoo_external_daily` with RLS and source-specific storage. The
validated run `data/raw/yahoo_external_daily/20261108T190412969361Z/manifest.json`
inserted and read back 477 rows: GSPC 69, IXIC 69, VIX 70, THD 69, THB=X 68,
N225 64 and HSI 68. Three invalid THB=X rows were quarantined. Fetch receipt is
the current download time; it is not proof of historical availability or of
equivalence with FRED/Cboe training inputs. The migrations were executed via
SQL Editor; the project's migration ledger remains absent. Do not replay them
blindly.

The source data is not yet a complete Batch E input: S50 front-month mapping,
XD, approved auction/official-close evidence, Task 3 weights, historical
point-in-time availability, model-adapter compatibility and live gap handling
remain unresolved. This record does not authorize a prediction worker.

This records the November 8, 2026 cloud preflight, approved database change,
protected Preview deployment, and local checks. Production promotion and
prediction-worker activation were not performed.

## Verified remote state

The Supabase dashboard session reached project `rnarovfalprbrnbjfgbo`
(`CN340_stock`, production). Catalog and baseline reads used `BEGIN READ ONLY`;
the migration and readiness-probe writes ran separately under the approved
workflow described below.

- `daily_market_history` has the expected source/symbol/date identity, OHLCV,
  retrieval time/source hash, and now has `recorded_at` from migration 013.
- Migration 013 is applied; all three `prediction_round_*` tables and both
  round RPCs are present.
- `supabase_migrations.schema_migrations` is absent. The dashboard's "No migrations"
  means there is no migration ledger, not that the database is empty. Migration
  013 was applied manually through SQL Editor. Do not replay migrations 001–011
  over existing objects or treat this project as migration-ledger clean.
- Legacy counts remain 168 predictions, 168 prediction audits, and 50 daily
  outcomes. These counts are a comparison, not a substitute for a backup.
- Legacy Task 1 constraints remain. Migration 012 has not been established as
  applied and remains a separate draft requiring its own review.
- Supabase cron job **1**, `cn340-predictions`, with schedule
  `* 8,10 * * mon-fri`, is now **inactive**. Its definition remains intact and
  its command calls the legacy feature-branch `/api/predict`. No credentials or
  Vault values were read.
- `pg_cron` 1.6.4 and `pg_net` 0.20.4 are installed.

The previous production deployment `cn340-project-f4u6van8k-richgithub.vercel.app`
still advertises Task 1 and legacy `intraday`/`next_day` releases. The new
protected Preview and its observed capabilities are recorded below.

Render service `srv-dbapg0cs728c7395pceg` (`cn340-stock-collector`) runs commit
`7671e9cecae4ee2e2a28373c007ee619541063e8` on Docker Free. Its Dockerfile is
`Dockerfile.collector`, command is
`python -m src.live_fetcher.operations.collector_host --collector hybrid --apply`,
and health path is `/livez`. This is a collector, not the new prediction worker;
do not replace its command to activate predictions.

The inspected cron-job.org account contains two jobs, both inactive:
`8423734` (`CN340-live-fetcher`, old `/api/fetch`) and `8682651`
(`Market collector keep-alive (SET weekdays)`, Render `/livez`).

## Repeatable local SQL verification

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest \
  tests/test_round_postgres.py tests/test_live_worker.py -q -p no:cacheprovider
```

`test_round_postgres.py` starts a fresh PostgreSQL cluster with TCP disabled,
applies 001–013, uses separate connections and real `SET ROLE` checks, and stops
and removes the cluster. It accepts `CN340_TEST_PG_BIN` for installed binaries;
if none exist, it explicitly skips and SQL verification is unavailable.
It never accepts a remote connection URL. Applying draft 012 in this disposable
test does not approve it for a project database.

Coverage includes eight slots, null pending outputs, valid Task 2/3 results in
both rounds, successful-result prerequisites, atomic rollback including slot
readiness, audit/snapshot identity, concurrent same-key retries, concurrent
revision allocation, recovery through new connections, final outcome conflicts,
approved-reference checks, role permissions, RLS and storage SELECT fields.

The strengthened migration rejects successful outputs unless release/input are
READY, release/snapshot identifiers are present, the audit names the same
snapshot, and issuance is within the inference/deadline window. Inference date
must equal trade date. These enforce the existing contract rather than changing
targets or cutoffs. `/api/clock`, like `/api/predict`, rejects round dispatch;
the persistent worker owns it.

## Approved cloud changes completed

The user explicitly approved these four changes on November 8, 2026:

1. Disabled only Supabase cron job **1** (`cn340-predictions`) using
   `cron.alter_job(1, active := false)`. A follow-up query confirmed it is
   inactive and its definition/schedule remain present.
2. Applied [migration 013](../../supabase/migrations/013_two_round_contract.sql)
   with SHA-256
   `e68ef489cc906a0140e7c0c3f682cf631814a56c20a99b97f06efa3569bfdb89` through
   SQL Editor. It returned success. Catalog checks confirmed the three tables
   have RLS enabled and 34 constraints total (7 slots, 17 attempts, 10
   outcomes); the expected RPC signatures exist; `service_role` can select the
   tables and execute both RPCs; and `anon`/`authenticated` have neither table
   read/write grants nor RPC execute. `recorded_at` is `timestamp with time
   zone`. Legacy row counts are unchanged.
3. Appended and read back one pending readiness probe for
   `ADVANC/task2/morning`, trade date `2026-11-09`, using
   `MANUAL_RECOVERY`, `PENDING_HANDOFF`, `input_state=UNKNOWN`, and
   `execution_status=SCHEDULED`. Request key
   `87c077db-2519-46e2-bdc3-620be3a51a82` returned the same attempt ID
   `73afcc49-d05d-4a14-a436-ec7b98c308ad` on exact retry. There is one row, no
   release/snapshot, and all three prediction fields are null. The audit reason
   is `approved_database_readiness_probe`. Preserve this append-only record.
4. Created protected Vercel Preview deployment
   `dpl_J5CQj4B9urShP4zBwy214XJs6wHW`
   (`cn340-project-lyjedhpdl-richgithub.vercel.app`), target `preview`,
   `READY`. It was built from the 93-file allowlisted export with source-manifest
   SHA-256 `ebc8f6203eda02f42aa6a00cd20dfabbafca5ef2edd0ad2dee3500ceae1c9947`.
   Vercel protection requires login for all deployments; unauthenticated access
   redirected to Vercel SSO. The deployment used the runtime override
   `CN340_TWO_ROUND_RUNTIME=1` to guard legacy prediction dispatch. That
   deployment-scoped flag is a known policy mismatch: the runtime flag is
   intended only for the persistent prediction worker. The Preview remains
   protected; do not change its environment without separate approval.
   `vercel.json` defines no Vercel cron jobs. No production alias/promotion or
   prediction worker was created.

Authenticated Preview reads returned the new two-round capabilities and the
`2026-11-09` readiness view. The Predictions dashboard rendered all eight slots
as `PENDING_HANDOFF`, with no fabricated prediction; the approved probe appears
as `SCHEDULED` and still has no prediction. The dashboard's separate feed-health
indicator reports an error/no price data, so this does not verify live market
data collection. The aggregate capabilities response still includes a legacy
`intraday`/`next_day` release catalog for archive compatibility; the explicit
round contract remains `PENDING_HANDOFF` and did not substitute those releases.
The final authenticated Preview smoke reads of `/api/rounds` and
`/api/predictions` for the probe returned the `cn340-two-round-v1` slot and its
null prediction fields. `/api/metrics?contract_version=cn340-two-round-v1`
returned the explicit `no_final_round_outcomes` unavailable state with zero
attempts/outcomes in its metrics window; it did not fabricate scores.

Vercel Preview inherits encrypted production `SUPABASE_URL`,
`SUPABASE_SERVICE_ROLE_KEY`, and `FETCH_ENDPOINT_SECRET` variables at project
level. Only variable names were inspected; values were not read. Treat this
Preview as connected to production data and keep access restricted. Do not add
a shareable bypass or expose its protected deployment.

## Remaining verification and activation gates

Migration 013 was applied without a complete pre-apply schema dump; the dashboard
did not expose a migration ledger or snapshot workflow. Migration 013 is
additive, its SQL transaction returned success, and the catalog now matches
the expected contract. A full legacy backup is not a condition for closing
Batch B. Before any future destructive or uncertain database operation, agree a
recoverable backup/snapshot path and reconcile manually applied 013 with the
absent Supabase migration ledger. Do not replay 013 blindly, apply 012, or
replay 001–011.

The following remain **UNVERIFIED on the remote project**, despite passing
against isolated PostgreSQL locally: actual PostgREST writes under
`service_role`, direct HTTP denial for anon/authenticated roles, concurrent
request-key retries/revision allocation, remote outcome RPC writes, and remote
audit behavior under failures. Catalog table grants, RLS policies, and RPC
privileges were inspected; one manual probe write/retry succeeded as the SQL
Editor role. These checks do not substitute for remote PostgREST and concurrency
tests. Do not describe the remote database as fully integration-tested.

Before production activation:

1. Reconcile manually applied 013 with the project's missing migration ledger,
   after an owner-approved recoverable backup and schema snapshot.
2. Run explicit remote role/RLS and PostgREST RPC checks, including concurrent
   retries and outcome writes, on an approved isolated project or controlled
   window. Preserve the readiness probe and audit record.
3. Obtain genuine compatible Task 2/3 Morning/Afternoon releases and verify
   production input freshness/cutoffs. Current readiness remains
   `PENDING_HANDOFF`; the Preview has no model inference.
4. Keep the legacy cron inactive. Re-enabling it would invoke an older
   application still exposing Task 1 and is a separate decision.
5. Keep this Preview protected. Its deployment-scoped
   `CN340_TWO_ROUND_RUNTIME=1` override is a known policy mismatch because this
   flag is reserved for the intended persistent worker; correcting the Preview
   environment requires separate approval. Production was not promoted or
   redeployed. Any promotion, environment change, or persistent worker
   activation requires separate explicit approval and an agreed rollback
   window. The production Vercel project has no `CN340_TWO_ROUND_RUNTIME`
   variable configured, and no prediction worker is active.
6. Keep the collector separate. Docker was not started; no collector or
   prediction-worker command was changed.

Migration 013 is committed remotely. Operational rollback means keep the legacy
cron inactive and keep the Preview/worker runtime gated. Preserve all round and
legacy records. Do not drop tables, delete the probe, or reset the database.
Old scheduler reactivation is a separate decision because its deployment still
exposes Task 1.

## Final local results

- Focused runtime, SQL, storage/API, metrics, dashboard and packaging suite:
  **317 tests and 8 subtests passed**, including real PostgreSQL 18 tests.
- Full CI collection was attempted but **did not complete**: two unrelated
  30-minute ingestion tests import the missing
  `src.data_ingestion.intraday_30m.normalize_itick_30m` module. This is outside
  Batch B/D scope and was not changed.
- Fresh Vercel CLI 54.14.5 production-target build: **PASS**, using uv 0.13.7
  installed only in temporary tooling. The subsequent protected Preview build
  also completed remotely and is `READY`.
- The initial API manifest exceeded the 245 MiB Lambda limit (424.78 MiB after
  fallback packaging). Excluding unused Pandas/PyArrow from API dependencies
  fixed the fresh build. Root/worker dependencies and model pins are unchanged.
- All ten local-build function manifests target Linux x86_64 / Python 3.12, include
  both policy JSON files via `filePathMap`, and exclude Task 1 source/artifacts.
- A separate clean native Python 3.12 environment without Pandas/PyArrow passed
  every API import, round capabilities, eight-slot enumeration and exact Task 2
  fixture-output parity against the Python 3.11 environment. This is not a claim
  that Linux cloud inference or a live model session ran.
- Build from a fresh isolated export. A generated `api/uv.lock` and
  `api/pyproject.toml` left by an earlier build can take precedence over a changed
  requirements file; do not delete user-owned manifests to work around that.
- Python 3.11 syntax: PASS. `git diff --check` is run as part of this closure.
- Docker daemon is stopped. No Linux container image build ran; starting the
  daemon could restart existing collectors, so it was not used to cause implicit
  database writes. Actual remote role/RLS/concurrency/outcome checks and
  worker-host checks remain external activation gates.

Batch B implementation and local PostgreSQL verification are complete; the
remote additive schema, catalog grants/policies, and labelled probe are also
verified. Batch D packaging and protected Preview are verified, but deployment
readiness is conditional: its runtime override conflicts with the worker-only
flag policy, the production alias remains on legacy Task 1 code, Docker image
build is unavailable, and no prediction worker is active. Remote PostgREST,
concurrency, genuine inference, production promotion, and worker activation
remain unverified or intentionally gated. These database verification limits
do not block starting Batch F against the documented contract; they remain
separate before-production-activation gates.


## Stabilization rehearsal, November 9

The supported command is `python -m src.live_fetcher.operations.dispatch`.
A frozen November 6 MT5 rehearsal passed all eight model slots using real fitted
artifacts and feature builders. Evidence is under
`scratch/incident-20261109-rehearsal/` (ignored local artifacts). The input manifest
pins the dataset id and SHA-256. Its explicit `--event-time-replay` mode uses
synthetic receipt proxies; this is not historical LIVE availability evidence.
No production attempts or outcomes were written by the rehearsal.

New focused checks cover native MT5 source conversion, receipt/ingestion bounds,
sub-tick floating-point comparisons, independent slot completion, owner locking,
request-key/result readback, and real child-process termination after enqueue.
See [the incident report](CN340_INCIDENT_2026_11_09.md) for operational gates and
exact start/check/recover/stop commands. Deployment and LaunchAgent activation
remain separate actions requiring authorization.


The final focused reliability run passed 369 tests. Both primary MT5 and explicit
Yahoo fallback event-time rehearsals passed 8/8 slots on November 6. The MT5
outputs matched the prior frozen handoff outputs after both the bounded peer
window and owner-approved two-clock admission changes. Neither rehearsal
establishes next-day timely availability or cloud write performance.

The broader runtime run passed 525 tests and 18 subtests with two failures in
unchanged legacy SET daily-outcome tests. Three vendored CNN test files also
fail collection with their original research namespace. These are reported
limitations, not a green full-CI claim.
