# Live stock fetcher deployment

## Hybrid collector deployment

The optional hybrid mode uses Yahoo Finance unadjusted 1-minute bars for
ADVANC, KBANK, BBL, KTB, SCB, TRUE and TTB, with the existing Playwright Settrade
adapter for per-symbol fallback. Run one persistent collector instance; Vercel
serves the dashboard/API. Both hosts must target the same reviewed Supabase
project. Existing Settrade-only mode remains the API default.

1. Migration 010 has already been applied to the existing Supabase project. Review
   [`011_collection_attempts.sql`](../../supabase/migrations/011_collection_attempts.sql)
   and apply it through the approved database path. The hybrid `--check` command
   includes `market_collection_attempts`, so readiness will fail until migration
   011 is present. Collection itself can continue without attempt logging, but
   that is not an accepted test-ready deployment.
2. Install `src/live_fetcher/requirements_collector.txt` in an isolated Python
   3.11 environment, install Playwright Chromium, and run
   `python -m src.live_fetcher.operations.collect_market --once`. This previews
   Yahoo counts with no database writes or browser requests.
3. Set the existing `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` privately on
   the collector host. Run
   `python -m src.live_fetcher.operations.collector_host --collector hybrid --check`
   to check read-only access to the collector tables and views. This does not
   prove SQL indexes, insert privileges, or actual data freshness.
4. After deployment/write approval, build `Dockerfile.collector` and run it on
   an always-running host. The image's default command starts
   `collector_host --collector hybrid --apply`, which writes data. Keep one
   replica. `/livez` reports HTTP liveness; `/health` reports worker state and
   per-symbol source/mode/counts. An idle worker waits until the next SET window.
5. Set `LIVE_MARKET_DATA_MODE=hybrid` on the Vercel/dashboard host and on the
   collector. Keep Supabase credentials server-side. Source choice occurs in
   the shared read policy; charts do not stitch Yahoo OHLC into snapshot bars.
6. Observe a real market session: all seven timestamps advance, missing-minute
   coverage is disclosed, restart does not duplicate bars, and an injected
   primary failure exercises browser fallback without mixing providers. Verify
   browser resource usage on the actual host. Local tests/builds do not replace
   this final operational acceptance.

The trial freshness threshold is 20 minutes, configured in
[`live_market_data.json`](../../configs/live_market_data.json). Yahoo bars and
derived candles remain degraded and are not automatically admitted to frozen
ML feature contracts. Yahoo is not a replacement for the verified SET outcome
importer. No migration, cloud configuration or database writes occur merely by
adding these source files. The legacy Settrade deployment details follow.

Local verification on 2026-10-19 passed 273 targeted tests and 28 subtests,
including [`test_hybrid_collector.py`](../../src/live_fetcher/test_hybrid_collector.py).
Collector dependencies installed and passed `pip check` in a new Python 3.11
environment, and the local Docker image built with Chromium. Migration 010
was tested in an isolated PostgreSQL 16 container for SQL syntax, latest-revision
selection, private-role access and append-only privileges. This was not an
application to Supabase. Chromium checks against synthetic API fixtures passed
Overview, Yahoo OHLC and fallback snapshot pages at 1440, 768 and 390px without
JavaScript errors or document overflow. A real Yahoo `--once` preview before
the SET opening returned zero current-day bars for all seven symbols; no live
market acceptance is claimed. Production migration, writes and deployment have
not been performed by these local checks.

### Approved rollout and resource follow-up (2026-10-19)

After separate approval, migration 010 was applied to the existing Supabase
project. Read-back confirmed the table and latest-revision view are accessible,
anonymous/authenticated SELECT is denied, and the service role has table SELECT
and INSERT without UPDATE or DELETE. The private hybrid dashboard Preview is
`https://cn340-project-mbazpbe8w-richgithub.vercel.app`; authenticated capabilities
and health reads succeeded, and unauthenticated access redirected to Vercel SSO.
The collector and dashboard are separate processes: publishing the Preview does
not start a cloud collector.

The local collector started at 09:55 Bangkok. Its first successful browser
fallback batch at 10:17 persisted all seven symbols, verified by reading their
source timestamps back from Supabase. The original seven persistent quote pages
later consumed approximately 7 GiB, and some batches took several minutes.

The follow-up changes keep Chromium running but create and close one page per
quote attempt, including error paths. Bounded retries and the latched source
circuit remain unchanged. Yahoo now polls every 180 seconds, requests from the
current trading-day start on a cold start, then resumes from the latest
successfully stored minute with a five-minute overlap. The cursor advances only
after storage confirms the append. This keeps recent revisions visible while
avoiding repeated five-day history requests. Symbols are requested sequentially;
a crumb or chart HTTP 429 ends the batch immediately and the router applies a
provider-wide cooldown, extended exponentially on repeated 429 responses.
Normalization still excludes other dates, forming bars and invalid OHLCV. A real read-only
preview found current-day bars for all seven symbols with zero rejected rows.
Some returned bars were older than the existing 20-minute freshness threshold;
they remain degraded/stale and do not disable the browser fallback or become
verified ML inputs.

The replacement local image is `cn340-collector:bounded-pages`, run with a 2 CPU /
2 GiB limit. Before replacing the old worker, its source circuit was confirmed
not latched; the old container and its logs were retained. Only one local writer
runs. This replacement does not repair observations missed by the earlier slow
worker or invent missing minutes.

The follow-up regression passed 279 tests and 31 subtests, including page cleanup
on success, navigation errors, transient retries, malformed/blocked responses,
and rejection of old-day-only Yahoo results. Python 3.11 imports/syntax and
`git diff --check` passed. The existing dashboard test escape-sequence warning
remains. The full multi-task training/research suite was not run for this
collector-only change.

Browser-only resource probes used live public pages without database writes:

| Local Docker limit | Observed result | One-minute cadence |
| --- | --- | --- |
| 0.1 CPU / 512 MiB | Stopped after 96 seconds without a completed seven-symbol batch; no OOM kill | FAIL |
| 0.5 CPU / 512 MiB | Seven symbols in 134.29 seconds; cgroup memory peak approximately 512 MiB | FAIL |
| 1 CPU / 2 GiB | All seven symbols in five consecutive batches: 31.14, 28.73, 26.91, 29.19 and 29.49 seconds; cgroup peak 618.55 MiB | PASS for this local probe |

The first two constrained probes overlapped with the old resource-heavy worker;
the 1 CPU probe ran after it stopped. These browser-only probes do not include
the full Yahoo/pandas worker memory. To check that the old worker did not explain
the Free result, a confirmatory 0.1 CPU / 512 MiB probe ran after it stopped and
included Yahoo ingestion. Yahoo read all seven symbols in 9.89 seconds, but the
browser did not complete a seven-symbol batch before the probe was stopped at
117 seconds. There were two attempts on the first symbol, a measured peak of
approximately 420 MiB and no OOM kill. Free therefore remains unapproved for the
one-minute cadence; this is a latency/timeout failure, not a demonstrated OOM.
These are local capacity measurements, not acceptance tests on Render hardware.
The replacement full local worker (2 CPU / 2 GiB) also persisted seven-symbol
fallback batches at 10:42, 10:43 and 10:44 Bangkok, approximately 25–26 seconds
per cycle, with an observed initial cgroup peak of approximately 655 MiB.
Both Yahoo minute bars and newer browser observations were read back from
Supabase. These short observations do not establish full-day reliability.
Render Free provides [0.1 CPU / 512 MB](https://render.com/docs/compute-plans) and
[sleeps after 15 minutes without inbound requests](https://render.com/docs/free).
The existing gold service shares the workspace's Free-hours allowance. A stock
cloud service has not been created: Free has not passed this workload, and paid
compute or another host requires a separate hosting decision. The gold service
was not modified.

Changed implementation: [`yfinance_source.py`](../../src/live_fetcher/market_data/yfinance_source.py)
and [`settrade_browser.py`](../../src/live_fetcher/market_data/settrade_browser.py).
Regression coverage: [`test_hybrid_collector.py`](../../src/live_fetcher/test_hybrid_collector.py)
and [`test_settrade_browser.py`](../../src/live_fetcher/test_settrade_browser.py).

The Settrade browser worker reads quote snapshots for the seven-symbol context
(`ADVANC,KBANK,BBL,KTB,SCB,TRUE,TTB`), persists minute observations in Supabase,
and derives polling-based 5-minute, 10-minute, and 30-minute candles. The dashboard
reads `settrade_web` polling candles for intraday intervals and separate
`set_web_daily` OHLC copied from the visible public SET history pages for
`ADVANC` and `KBANK`.
The daily records are isolated from quote snapshots and are not prediction inputs.
Settrade observations and derived candles remain approximations from quote
snapshots, not official SET minute OHLCV.

No deployment, database migration, hosting project, or scheduler is created by the files
in this repository. Apply each external step only after review.

The `#/us-market` page reads read-only one-minute bars from Alpaca's IEX feed
through `/api/us_market`. Set `ALPACA_API_KEY`, `ALPACA_API_SECRET`, and the
comma-separated `DASHBOARD_US_SYMBOLS` on the deployment. Credentials remain on
the server and are never sent to the browser. Without credentials the page
reports that US data is unavailable; it does not use demo or simulated prices.
This endpoint does not write US data into SET storage or prediction inputs.

The dashboard exposes stored SET history through its read-only API. Enable
hosting access protection before serving the history through the hosted app.

`/api/metrics` is read-only and uses only `daily_outcomes` rows whose source is
`set_web_daily`, matched by symbol and target date to the latest prediction
revision per model slot. It further requires the existing strict live-model
eligibility audit. Task 2 compares the official close with its stored previous close; Task 3 reports
close-price MAE and RMSE. Missing actuals or eligible matches return an explicit
unavailable state. The append-only outcome importer and scheduled/manual GitHub
Actions workflow are described in [`../src/live_fetcher/README.md`](../../src/live_fetcher/README.md#verified-daily-outcomes).
They fetch the public page after the target session, skip the current Bangkok
date, use the reviewed calendar to require the exact previous session, and
preserve `NULL` previous closes when that prior row is missing. Task 2 then
remains unscored for that date. Conflicting stored values stop the batch rather
than changing prior outcomes.

GitHub schedule starts are best effort and only run from the repository's
default branch. This feature-branch workflow will not schedule itself until an
authorized user merges or pushes it to the default branch. Manual dispatch must
target the default branch as well; this workflow's job condition skips
accidental runs selected from another ref. The condition is not a security
boundary because a collaborator who can change workflows could remove it.
Stronger isolation requires environment-scoped credentials and an environment
deployment policy that allows only the default branch. This change does not
configure those settings or move the existing repository secrets.
Configure the repository secrets
`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` before enabling the workflow;
apply migrations 004 and 009 first. Adding the workflow does not run it or write
to Supabase. Metrics remain unavailable until a successful importer run has
populated outcomes and the deployed dashboard reads that database.

### Local Vercel package verification

The root [`.vercelignore`](../../.vercelignore) uses a deny-by-default
[allowlist](https://vercel.com/docs/deployments/vercel-ignore#allowlist).
It permits the API handlers and Python 3.12 pin, dashboard HTML/CSS/JavaScript,
reviewed SET calendar, live-fetcher Python modules, and the Task 2 next-session
bundles. Task 3's deployment module plus its two named JSON releases are
included; Task 1 source and artifacts are excluded. Other model files,
research outputs, datasets, workflows, tests, local credentials, caches, and
`scratch/` are excluded. This upload policy is separate from `vercel.json`'s
function-bundle exclusions and from Git's `.gitignore`.

Run the local package regression from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest \
  tests/test_production_readiness.py -q -p no:cacheprovider
```

The allowlist test uses Git's compatible ignore parser, checks permitted and
forbidden paths, and copies only permitted files into a temporary export. It
prunes excluded directories before walking them, including Task 3 research
versions. From that isolated export it imports all API handlers, serves every
dashboard asset, loads the calendar, verifies the Task 2/3 provider registry,
and loads the shipped Task 2 bundles and Task 3 deployment JSON. Task 1 source
and bundles are absent. It does not fetch market data, score models, or write to Supabase.
Run it again when a runtime import, asset, or model release changes; add any
required new file to the allowlist through review.

The local source-package checks run under the repository's Python 3.11
environment. They do not run Vercel's uploader, builder, dependency installation,
or Python 3.12 model inference. A private Vercel Preview was separately built
with Vercel CLI 54.14.5 on 2026-10-17; Vercel reported the deployment `READY`.
An unauthenticated request to its URL redirected to Vercel SSO. Using the
authenticated Vercel CLI, read-only `GET` checks returned HTTP 200 for `/`,
`/api/capabilities`, `/api/health`, and a bounded `/api/candles` query; the
candles response contained 10 daily rows. No mutation endpoint was called and
the deployment was not promoted to production.

At verification time `/api/health` reported `database: ok`, `market_open: false`,
`market_session: closed`, and overall `status: degraded`, with `NO_DATA` for all
seven symbols. This confirms the health endpoint can read the database, but the
Preview has no live-fetcher observations yet. It is not M6 cloud/live acceptance;
do not report that milestone complete until observations and candle health are
verified during an approved live run.

### Two-round rollout, activation and rollback (Batch D)

The current [verification record](TWO_ROUND_VERIFICATION.md) identifies the actual
Supabase schema, disabled legacy cron job, collector service, protected Preview,
and remaining activation gates. It supersedes earlier unavailable-access
statements for those inspected resources.

The local runtime package now includes `configs/prediction_rounds.json` as well as
the reviewed trading calendar. The Docker runtime is Python 3.11; Vercel API
functions remain pinned to Python 3.12. Keep both configuration files in the
function bundle whenever its allowlist changes. The focused package regression
exports an isolated runtime and verifies that it can load the policy and produce
all eight November 9, 2026 slots.

The intended policy is to set `CN340_TWO_ROUND_RUNTIME=1` only on the persistent
prediction worker. Keep it unset/`0` on Vercel/API/dashboard processes. The
production Vercel project has no runtime flag and no prediction worker is
deployed. The existing protected Preview has a deployment-scoped `=1` override
from its creation as a dispatch guard; it is not a worker and is a known
worker-only-policy mismatch. Correcting or replacing that Preview requires
separate deployment approval. Do not use it as evidence that a worker is active.

For a future worker, keep the repository default at `0` until a separate rollout
review confirms all of the following: migration 013 is reconciled with the
project's migration state; private credentials are present only on the worker;
it can reach an approved input provider; each required Task × Round release has
a compatible handoff and has passed adapter/input review; and a supervised
dry-run confirms schedule and package configuration.

Migration 013 was applied to the intended Supabase project on 2026-11-08. The
project has no `supabase_migrations.schema_migrations` ledger; see the
[verification record](TWO_ROUND_VERIFICATION.md) and do not reapply migration
013 there. For a different, unapplied project, the database owner should capture
its current migration ledger and schema-only snapshot, then confirm that
`public.daily_market_history` exists and that `recorded_at` and the three
`prediction_round_*` tables/functions are either absent or exactly match this
migration. Any partial or differently shaped objects are a stop condition; do
not edit the migration ledger to force a match. Apply the whole transactional
file once through the approved database path. Verify the three tables, their
primary/foreign/check constraints, enabled RLS, read policies for `service_role`,
no table/function privileges for `anon` or `authenticated`, and execute grants
for the two RPCs. Confirm that legacy prediction/audit rows are unchanged and
that the `recorded_at` backfill on existing daily history is populated.

If the SQL transaction fails before commit, correct the identified issue and
reapply only after review. After a successful commit, rollback is operational:
stop the round worker and keep its flag at `0`; do not drop the append-only
ledger or remove attempts/outcomes. Preserve those rows for audit and resolve
schema recovery with the database owner from the captured snapshot/PITR plan.
Do not create or run a destructive down migration as part of rollout. Migration
012 remains a separate draft Task 1 guard and is not implied by applying 013.

The existing `scheduler_free.sql` targets `/api/predict` in the old afternoon
windows. It is not the scheduler for Morning/Afternoon rounds. Supabase cron job
1 (`cn340-predictions`) was confirmed inactive on 2026-11-08; recheck its state
before controlled activation. Do not set the round flag on Vercel:
`/api/predict`, `/api/clock`, and the container HTTP `/predict` endpoint guard
round dispatch on those serverless/API paths. Start exactly one persistent
worker with the flag set to `1`; keep API/dashboard processes read-only.

Run the prediction worker as one persistent process on a clock-synchronized
host, not as a short-lived Vercel function or a coarse cron job. The worker
samples the host's UTC system clock and converts it to Asia/Bangkok; do not
manually override the clock for LIVE execution. Its five-second polling loop
dispatches each due round independently, persists each attempt through the
idempotent RPC, and leaves pending, failed, or late attempts retryable until the
exclusive deadline. Confirm the host clock service is healthy before a supervised
market session. The Docker image's default command starts the HTTP/dashboard
server; a worker service must explicitly run
`python -m src.live_fetcher.operations.worker` with the round flag enabled only
in that worker's private environment. The credential-free
`--dry-run --as-of ...` CLI is replay-only.

Rollback is to stop the round worker and set `CN340_TWO_ROUND_RUNTIME=0` in its
private environment. This restores the legacy dispatch path without rewriting
round or legacy rows. Do not delete attempts, outcomes, or revisions to roll back;
the two-round ledger is append-only. If a round result is late or persistence is
uncertain, leave it in the ledger for audit and treat the slot as having no usable
prediction. Re-enable only after the failure is understood and the rollout gates
are rechecked. No production or preview activation is performed by this guide.

### Python runtime separation on Vercel

The repository and Docker runtimes stay on Python 3.11. Vercel's current
[supported Python versions](https://vercel.com/docs/functions/runtimes/python/python-version)
start at 3.12. The API directory therefore has its own `.python-version` (3.12)
and `requirements.txt`, which keeps the same pins for the API's dependency subset.
Pandas and PyArrow belong to collection/manual Parquet ingestion and are excluded
from the serverless API package. Vercel rejected
the parent `-r ../requirements.txt` include during a real build, so a targeted
test checks this subset against the root pins. Keeping both files beside the function handlers makes Vercel's
dependency project use the API pin instead of asking `uv sync` to use the
repository's unavailable 3.11 interpreter. This changes web packaging only;
it does not establish model correctness or permit retraining on a new runtime.

Use **Vercel Authentication / All Deployments** for private hosted access,
including historical deployment URLs and production aliases. On 2026-10-16 this
was enabled on `richgithub/cn340-project-ml`; unauthenticated requests to the
previously reachable dashboard, health API and candle API returned login
redirects. Recheck protection after changing project settings or domains.

Implementation modules are grouped under `src/live_fetcher/market_data/`,
`prediction/`, `operations/`, and `manual/`. The package root keeps shared constants
and the `server` and `predict_once` compatibility entrypoints; Docker, API handlers,
and current scripts import the grouped modules directly.

## 1. Prepare Supabase

Review and apply [`../supabase/migrations/001_live_market_data.sql`](../../supabase/migrations/001_live_market_data.sql),
then [`../supabase/migrations/002_live_market_data_5m.sql`](../../supabase/migrations/002_live_market_data_5m.sql),
then [`../supabase/migrations/003_live_pipeline_tables.sql`](../../supabase/migrations/003_live_pipeline_tables.sql),
then [`../supabase/migrations/004_prediction_contract.sql`](../../supabase/migrations/004_prediction_contract.sql),
then migrations [`006_live_data_quality.sql`](../../supabase/migrations/006_live_data_quality.sql),
[`007_manual_mt5_staging.sql`](../../supabase/migrations/007_manual_mt5_staging.sql),
[`008_source_aware_storage.sql`](../../supabase/migrations/008_source_aware_storage.sql),
and [`009_daily_market_history.sql`](../../supabase/migrations/009_daily_market_history.sql)
to the intended Supabase project. They create:

- `public.observations`
- `public.candles_5m`
- `public.candles_10m`
- `public.candles_30m`
- `public.predictions`
- `public.daily_outcomes`
- `public.daily_market_history` (public SET history-page OHLC; source `set_web_daily`)

Migration 005 is a historical schema change that permits seven input-context symbols in
observations and candle tables; it is not needed to run the current Task 2/3 prediction runtime.
Prediction and outcome rows remain limited to `ADVANC` and `KBANK`.

[`../supabase/migrations/012_retire_task1.sql`](../../supabase/migrations/012_retire_task1.sql) is a
draft proposal that blocks new Task 1 predictions, audit writes, and outcome labels while retaining
historical records. It is not included in the setup sequence and must not be applied without separate
database approval.

The Settrade worker writes observations and the three candle tables. The prediction
worker writes `predictions` and `prediction_audit`; outcomes need a separately
verified close-ingestion job. The retired `POST /fetch` endpoint returns HTTP 410.

`observations` is the 1-minute source contract for Task 3 users who want
snapshot bars. It is not a true exchange 1-minute OHLCV feed: `price` is one
polling snapshot and `volume_delta` is derived from the provider's cumulative
volume. A Task 3 adapter should use `status = 'OK'`, enforce a complete minute
grid, and map the snapshot price to its declared feature representation.

All tables have RLS enabled, no public policy, and no `anon` or `authenticated`
privileges. The server uses the service-role key; never expose that key to browser
JavaScript.

## 2. Run locally

Put Supabase credentials in an ignored `.env.local` file or export them in the shell. Start the dashboard server with:

```bash
./scripts/run_live_fetcher_local.sh
```

The daily-history importer previews a bounded range from the public SET
historical-trading page without writing:

```bash
python3.11 -m src.live_fetcher.operations.import_set_daily_history \
  --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

It uses one rendered page per symbol and previews visible table rows only; it
prints the fetched row count and at most five validated rows. The `--apply`
flag performs a Supabase upsert and must be used only after reviewing the dry-run
preview and getting approval for the database write. Apply migration 009 before
using that flag.

The market-data collector runs as a separate browser process. Start it in another terminal for one session:

```bash
./scripts/fetch_local.sh morning
# or, during the afternoon session:
./scripts/fetch_local.sh afternoon
```

The helper prefers `.env.local`, falls back to `.env`, and respects an explicit
`LIVE_FETCHER_ENV_FILE` override. Stop the server and worker with `Ctrl+C`. These env files and `.live_fetcher_secret` are ignored by Git.

```bash
export SUPABASE_URL='https://PROJECT.supabase.co'
export SUPABASE_SERVICE_ROLE_KEY='...'
export FETCH_ENDPOINT_SECRET='use-a-long-random-value'
export PORT=7860
python3.11 -m src.live_fetcher.operations.server
```

Check the read-only health endpoint. The authenticated prediction endpoint remains available:

```bash
curl --fail http://127.0.0.1:7860/health

# After the Settrade collector has collected the latest eligible context:
curl --fail -X POST \
  -H "X-Fetch-Secret: $FETCH_ENDPOINT_SECRET" \
  http://127.0.0.1:7860/predict
```

`GET /` and `GET /health` read stored Settrade observations only. The old local `POST /fetch` and Vercel `POST /api/fetch` endpoints return HTTP 410; they do not contact Oanor. The Settrade worker reads its quote pages and writes observations to Supabase.

The local server opens the simple Predict / Results page from
`public/dashboard/v2/` at `/`. The older page below is the one Vercel hosts for
read-only review; locally it is at `/review`.

The review dashboard shell is `public/index.html`; its stylesheet and JavaScript modules
live under `public/dashboard/`. Vercel serves these files directly from `public/`,
and the local server exposes them under `/dashboard/` with CSS and JavaScript
content types. The Docker image copies the complete `public/` directory. The local server supports
`/api/health`, `/api/candles`, and `/api/predictions` to keep the same read-only
dashboard behavior. `/api/health` and intraday `/api/candles` read only
`settrade_web`; daily `/api/candles?interval=1d` reads only `set_web_daily` and
requires `from` / `to` dates spanning at most 31 calendar days. Other source
names are rejected. `/api/predictions?date=YYYY-MM-DD` retains target-date filtering;
the dashboard uses `origin_date=YYYY-MM-DD` for its selected input date and may filter
with `source=oanor_set` or `source=mt5_manual`; other source names are rejected. Without a source
filter, prediction rows include both sources while the slot manifest counts only scheduled Oanor
slots. A manual-only manifest is labeled unscheduled and does not imply a missed scheduler run.
Prediction cards show the stored
execution mode and provenance. `REAL_MODEL` identifies `peer_model` provenance only;
it is not a production verification claim. Replay dry-runs are not persisted and are
therefore absent from the live prediction ledger.

## 3. Free cloud schedule

Vercel Hobby serves the dashboard and Python APIs. Its server-side environment
must contain `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `FETCH_ENDPOINT_SECRET` for prediction and clock endpoints in both Production
and Preview. Never expose the service-role key or endpoint secret to browser
JavaScript. The Vercel branch deployment is the URL in
[`../supabase/scheduler_free.sql`](../../supabase/scheduler_free.sql).

Use the existing **Supabase Free** project as the clock: enable `pg_cron`,
`pg_net`, and Vault in its dashboard; store the **existing** Vercel
`FETCH_ENDPOINT_SECRET` as the Vault secret `cn340_fetch_endpoint_secret`;
then apply `scheduler_free.sql` once in the SQL Editor. The named job is
idempotent on reapplication. This schedule
invokes authenticated `POST /api/predict` only from 15:46 to 15:59 and
17:00 to 17:09 Bangkok time. Task 2 becomes due at 15:55, Task 3 at
15:59, and four next-day slots at 17:00. Repeated calls
read stored identities and never overwrite a prior prediction. Missing
features or peer bundles produce explicitly audited baselines, not model
scores. This schedule does not collect market snapshots.

This uses the existing free services, not a paid worker. It is still
best-effort: a missed 15:59 cron invocation, Vercel cold start, or Supabase
outage can prevent an on-time Task 3 row. There is no free-tier timing SLA.
The repository includes a manual GitHub Actions workflow, `Settrade market-session collector`, for cloud runs without leaving a personal computer on. Before starting it, add repository Actions secrets named `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, and apply the source-aware migration 008 to the intended database. From the Actions tab, run the workflow on the default branch and choose `morning` or `afternoon`. A run starts one full session and polls once per minute; late starts skip elapsed minute slots. If it stops or Settrade blocks the page, snapshots are absent or stale and cannot be recreated by polling.

The workflow is manual only; it does not create an automatic schedule. A GitHub Free private repository includes 2,000 standard-runner minutes per month, while both daily market sessions would use about 370 runner minutes per trading day before setup overhead. Automatic full-session collection would exceed that monthly allowance. The worker itself cannot provide a timing guarantee, and a workflow run must fit within GitHub's six-hour hosted-job limit. See [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) and [workflow schedule limits](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows).
Check Vercel function logs, Supabase Cron history, `pg_net` HTTP responses,
and `/api/predictions` after each window. A successful Cron SQL run means
the HTTP request was queued; it does not prove the API succeeded. Confirm
four distinct intraday rows before 16:00 and four next-day rows after 17:00,
each with an audit row and a database `created_at` before its deadline.
Prediction responses also include a read-only `slot_manifest` by target date with its
`slot_manifest_observed_at` timestamp. `PRESENT` means storage confirmed the persisted row;
invisible writes and storage read errors remain `UNKNOWN`. Scheduled Oanor slots absent before
their deadline are `PENDING` and become `MISSED` afterward. Manual MT5 recovery has no autonomous
schedule, so absent slots remain `UNKNOWN`; dry-run rows are `SIMULATED`. Idle worker ticks reuse
the last snapshot within a minute and refresh it once per minute. A later successful clock
response can expose missed slots without inserting placeholder predictions; no clock invocation
means there is no new telemetry.

## 3.1 Persistent cloud host

A persistent VM can run the collector without a personal computer or a cron
invocation every minute. Cron starts a process; polling requests new data;
streaming receives events pushed by a source. The current GitHub workflow already
starts one process per session, with a minute loop inside it. Waiting for a
WebSocket event on that same runner would still consume runner wall-clock time.

The current upstream is a rendered public Settrade page, reloaded once per
minute. It is not a verified streaming subscription. The scratch DOM observer
can detect changes only if the page receives updates while left open; that must
be observed during an active market session before replacing reloads. There is
no production WebSocket consumer yet. A future entitled stream can use the
existing provider boundary, but event aggregation and its timestamp/volume
semantics need their own review. Saving only price changes would miss volume at
the same price and would not establish complete minute coverage. Supabase
Realtime forwards database changes; it cannot obtain prices from SET itself.

Oracle Cloud **standard Free Tier with Always Free resources** is a candidate
for this browser worker, subject to actual signup and capacity:

- [Oracle's Free Tier documentation](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm)
  says the card is not charged unless the account is upgraded. Do not upgrade to
  Pay As You Go. The separate trial credits expire; use only Always Free resources
  from the start, in the selected home region.
- The [Oracle FAQ](https://www.oracle.com/cloud/free/faq/) says card verification
  can place a temporary authorization hold, normally released by the bank within
  three to five days. This is not a service charge. Free Tier has no SLA.
- The [current Always Free limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
  list A1 compute totaling 2 OCPUs / 12 GB RAM (1,500 OCPU hours / 9,000 GB hours
  per month), and 200 GB combined boot/block storage. Check the Console limits
  at signup; a candidate is one Ubuntu A1 VM with 2 OCPUs, 6 GB RAM, and a 50 GB
  boot disk within those allowances. Capacity is not guaranteed, and idle VMs
  can be reclaimed under Oracle's published seven-day utilization criteria.

These terms support a no-service-charge setup while the account stays free;
they do not guarantee resource availability, permanent uptime, or successful
access to Settrade from the chosen data-center IP. Keep the existing manual
GitHub session available for short rehearsals within its remaining allowance.
Do not upgrade an account to work around capacity shortages.

On an approved Linux VM with Docker already installed, build the worker from
the repository root:

```bash
sudo docker build -f Dockerfile.collector -t cn340-settrade:local .
sudo touch /etc/cn340-settrade.env
sudo chmod 600 /etc/cn340-settrade.env
sudoedit /etc/cn340-settrade.env
```

Enter only the two environment assignments in that root-readable file:

```dotenv
SUPABASE_URL=https://PROJECT.supabase.co
SUPABASE_SERVICE_ROLE_KEY=REPLACE_ON_HOST
```

GitHub Actions secrets do not automatically appear on the VM. Transfer the
credentials privately on the host, never through committed files, screenshots,
or command-line arguments containing their values. Apply the reviewed database
migrations and authorize production writes separately before starting collection.
The worker requires outbound HTTPS, not a public inbound application port.

Install the [systemd service example](../../deploy/systemd/cn340-settrade.service)
after confirming that Docker is `/usr/bin/docker` on the VM:

```bash
sudo install -m 644 deploy/systemd/cn340-settrade.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cn340-settrade.service
sudo journalctl -u cn340-settrade.service -f
```

The service starts the container in `--continuous` mode. During off-hours the
process waits without Chromium, source requests, or database polling. It opens a
fresh browser for each configured session, polls once per minute, and closes
the browser afterward. Actual page market status still determines whether a
quote is accepted. No cloud scheduler is required for collection; the existing
prediction cron is separate and unchanged.

Unexpected failures restart after 60 seconds, capped at three starts per hour.
Exit 78 stops automatic restarts for source blocks, malformed pages, a latched
circuit, missing credentials, or missing calendar coverage. Inspect and resolve
the cause before `sudo systemctl reset-failed cn340-settrade.service` followed by
`sudo systemctl start cn340-settrade.service`. Do not add a Docker restart policy
that bypasses this stop. For maintenance, stop the unit with
`sudo systemctl stop cn340-settrade.service`; rebuild the image and start it after reviewing
updates. Collection starts after this setup is actually performed, not after a
Git push.

For the first active-market rehearsal, verify all of the following:

1. The log changes from `collection_wait` to `collection_cycle` in the expected
   Bangkok session; inspect per-symbol statuses and skipped slots.
2. Database `settrade_web` timestamps advance, and the dashboard shows the same
   source, observation time, freshness, and available intraday candles.
3. `1d` history appears only after migration 009 and an approved historical
   import; intraday data before collection began cannot be reconstructed from
   current snapshots. Keep hosted history access private.
4. Observe an unattended quote page during active trading before claiming
   automatic DOM updates or removing reloads. A successful session does not
   establish a tick feed, official minute OHLCV, or model input readiness.

Stop the rehearsal if the page blocks requests or changes its contract, and
review that result rather than restarting around the circuit.

## 3.2 Web-service collector and hosting limits

For a persistent Docker web-service host, override the image's default command:

```bash
python3.11 -m src.live_fetcher.operations.collector_host
```

This uses the same minute collector and calendar as the one-session CLI. It
opens only an HTTP status port alongside the worker; it does not expose stored
SET prices, prediction APIs, or the service-role key. The dashboard remains a
separate application. Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` privately
on the approved host. The host's `PORT` is respected.

| Route | Meaning |
| --- | --- |
| `/livez` or `/` | HTTP process is responding; no database request is made |
| `/health` | Collector state, last cycle/success times, counts, next start; HTTP 503 when the worker has stopped |

Use `/livez` for the platform's health check. Its response includes sanitized
source error categories and provider cooldown expiry, so a cron service that
stores response bodies can show whether Yahoo returned a 429. HTTP access logs
are structured and contain only route, method, status, and elapsed time; they
omit query strings, headers, client addresses, and bodies. A source circuit stop must not
trigger platform restarts that immediately retry the blocked source. Use
`/health` for monitoring; a live web process is not proof of fresh stored data.
Unexpected worker failures also require inspection and manual restart in this
web-service mode. The standalone CLI/systemd mode retains its existing exit codes.

Before starting collection, the read-only database check is:

```bash
python3.11 -m src.live_fetcher.operations.collector_host --check
```

It reports table/column access for observations, the three candle tables, and
daily history. It does not verify source-aware unique indexes or actual upsert
permissions. Confirm migration 008 through the SQL dashboard; apply migration
009 and import the reviewed daily preview before expecting a month of `1d` bars.

[Render's official overview](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026)
allows signup without a credit card, but its [Free compute](https://render.com/docs/compute-plans)
is only 0.1 CPU / 512 MB RAM. In the 2026-10-16 local Docker rehearsal with those
limits, the unmodified seven-symbol browser batch still had not completed after
five minutes and was stopped. A second probe skipping images, fonts and media
also exceeded one minute; that unproven optimization was not retained. These are
resource-limit probes, not measurements on Render infrastructure. Do not choose
Render Free for a promised one-minute cadence with this browser workload.
[Free services](https://render.com/docs/free) sleep after 15 minutes without
inbound traffic, share 750 instance hours per month, may restart, and may be
suspended for unusually high service-initiated traffic. With no payment method,
usage that would incur charges suspends services or builds instead of billing.
Do not add a paid plan or payment method for this setup.

An external HTTP monitor can request `/health` periodically during collection
windows and make a warm-up request before opening. For example,
[cron-job.org](https://cron-job.org/en/faq/) is free and supports minute schedules;
such a monitor can use a lower frequency than the collector. Creating that job
is a separate external step. It does not create prices, bypass source quotas,
guarantee uptime, or recover observations missed while the host was asleep.

## 3.3 M6 acceptance evidence

Keep these checks separate when reporting completion:

1. **Local implementation:** targeted tests, Python 3.11 syntax, JS syntax,
   asset loading, Docker startup, and the minute loop pass.
2. **Database:** migrations 008/009 and write privileges are confirmed; a reviewed
   daily-history import is present; the dashboard is private before serving it.
3. **Cloud:** the selected host is actually running and its worker state can be
   observed independently of dashboard visits.
4. **Active SET market:** per-symbol source times advance; attempted and skipped
   slots are reported; stored candle coverage matches observations; blocked,
   stale, and missing inputs are never reported as complete.

The initial 2026-10-16 read-only Supabase check reached the observation and three
candle tables, but `daily_market_history` was unavailable through REST (404).
A separate filtered query found no stored `settrade_web` observations. Migration
008's indexes and actual write permissions were not verified. A daily-history
dry run read 21 rows per symbol for ADVANC/KBANK for 2026-09-16 through 2026-10-16;
no database import had yet been performed.

After separate approval and verification of private hosted access, the unchanged
migrations 009 and 008 were applied through SQL Editor. Six schema checks passed
(observation source key, all three candle source keys, prediction origin column,
prediction source-slot index, daily-history RLS, and no anonymous/authenticated
history grants). The importer then wrote 21 rows per symbol, 42 total; a read-back
confirmed dates 2026-09-16 through 2026-10-15. The requested end was 2026-10-16,
but the visible source did not yet supply that day's row. The local candle API
returned HTTP 200 with 21 ADVANC daily candles. Source-page menu reads now wait
for the 50-row option within the selected visible paginator, avoiding a hidden
duplicate menu. These findings are point-in-time evidence; they do not establish
an active cloud SET collector or minute coverage.

The optional US market page validates a provider-to-browser chart path only.
The server uses private Alpaca credentials and an explicit IEX feed selection;
the browser never receives those credentials. The endpoint excludes forming
bars and labels stale data or provider failures. Availability depends on the
configured account's IEX entitlement and is not an assertion that the feed is
suitable for models or public redistribution.

### M6.1 implementation follow-up (2026-10-17)

The collector now performs a final candle pass after a session completes. It
re-reads that session's stored observations and idempotently upserts closed
5-, 10-, and 30-minute bars, so the last closed bucket is not skipped when the
minute loop reaches session close. Existing coverage and source-isolation rules
remain in force. The dashboard's Health/Data page indicator now reflects the
health response, and Settrade snapshot, empty-candle, prediction-slot, and
candle-quality labels distinguish recorded status from an active collector.

This is local implementation evidence only. The latest recorded remote checks
still found no `settrade_web` observation rows, and the GitHub Actions collector
workflow had no run. The deployment is private, and official daily history is
present, but an always-on collector and active-market minute coverage remain
unverified. Do not report M6 cloud/live acceptance as complete until a real
session shows advancing per-symbol source timestamps and stored candles.

## 4. Closed-market rehearsal

Before enabling the cron job, run a closed-market contract rehearsal:

```bash
python3.11 -m src.live_fetcher.operations.predict_once \
  --origin-date 2026-09-28 \
  --as-of 2026-09-28T15:56:00+07:00 \
  --dry-run
```

The rehearsal should report `expected_slots: 8` and `rows_created: 8` when
fallback anchors exist. The separate manifest summarizes each affected target
date's 8 expected identities. It reads Supabase but does not write predictions or
audits. Eight degraded rows prove only contract/fallback execution, not that
any peer model is ready. Inspect `model_version`, `status`, and each audit reason.
`--as-of` is supported only with `--dry-run`; live writes use the real clock.

## 4.1 Model adapter configuration

The live service does not import PyTorch, pandas, or joblib at startup. It
discovers peer releases only when their paths are mounted explicitly:

- `TASK2_SAME_DAY_ADVANC_BUNDLE`, `TASK2_SAME_DAY_KBANK_BUNDLE`,
  `TASK2_NEXT_DAY_ADVANC_BUNDLE`, and `TASK2_NEXT_DAY_KBANK_BUNDLE` for the
  Task 2 handoff; `TASK2_SOURCE_ROOT` points at its extracted source package.
- `TASK3_SOURCE_ROOT` for the committed Task 3 deployment scorer and JSON
  bundles.

If a path is absent, the runner still creates an auditable degraded row. This
keeps the daily ledger complete while making the missing artifact visible in
`prediction_audit`; it does not silently substitute a different model.

Task 3's current builder reads cutoff-bounded polling observations and prior
outcomes. Frozen-feature parity is NOT verified: its lunch-gap and
clock-window/OHLC semantics may differ from the peer builders. Task 3 scoring
on this input is marked degraded. The 17:00 next-day run cannot use the
frozen v5.3 pre-16:00 scorer; it writes an auditable fallback.

Task 2 and Task 3 retain their configured model adapter paths. Task 1 has no
active model adapter, schedule, or write path; historical records are retained
and excluded from current runtime reads and metrics.

The Vercel function can load the Task 3 standard-library scorer and Task 2
next-session bundles. Task 2 slots still use explicit degraded fallback when
the matching feature builder or same-day release is unavailable. Task 3 will
also baseline when minute continuity or
prior daily closes are insufficient.

This schedule is an implementation description, not a readiness guarantee.
See [production readiness audit](PRODUCTION_READINESS_AUDIT.md) for remaining
blockers, retry/partial-write hazards, and deployment verification boundaries.

Supabase Cron is the prediction clock. The Vercel dashboard only reads
persisted data. Vercel Hobby Cron is not a substitute: its own timing is
daily with hourly precision, not the minute required here. Re-enable data
collection only after verifying a source quota that supports minute polling.

## 5. Monitor

`GET /health` (or Vercel's `/api/health`) reports database state and one of these states per symbol:

- `HEALTHY` — latest successful observation is no more than 180 seconds old
- `STALE` — observation is older during a configured SET session
- `ERROR` — the latest fetch failed
- `MARKET_CLOSED` — weekday time is outside `09:30–12:30` or `13:30–16:40`
- `NO_DATA` — no successful observation exists

The session check handles weekends, the reviewed SET holiday snapshot, and the
configured broad SET hours. Supabase remains the source of truth across host
restarts; any minute missed during restart stays missing and therefore cannot
produce a complete candle.

## 6. Trading calendar

The prediction scheduler uses the reviewed SET calendar snapshot in
[`../configs/set_trading_calendar.json`](../../configs/set_trading_calendar.json), sourced from
the official SET annual calendar. A new year must be reviewed and added before it is used;
an unknown year fails closed instead of guessing a next trading day. The live policy in
`src/live_fetcher/prediction/prediction_schedule.py` derives target dates, task/horizon timing, and expected
slot identities from that calendar and the frozen release cutoffs.

## Persistent collector execution history

Hybrid collector attempts are summarized once per observed polling cycle in an
idempotent batch to `market_collection_attempts`. The additive migration is
[`011_collection_attempts.sql`](../../supabase/migrations/011_collection_attempts.sql).
It is not applied by this change. Apply it only after separate database
approval; the read-only `collector_host --check --collector hybrid` readiness
check requires the table, but the collector itself continues if attempt logging
is unavailable. `/health` reports worker status and is not a database readiness
check.

Rows are keyed by job, source, symbol, and observed `scheduled_at`. The timestamp
is the configured polling slot, aligned to the interval and clamped to session
open; it is not the provider's exact request time. `NO_ATTEMPT` means a running
process observed the cycle but no provider call for that symbol;
`SKIPPED` is reserved for an observed provider or symbol cooldown. Neither status
claims to enumerate polling slots missed while the process was stopped. Such
downtime would need separately bounded schedule reconciliation and is not
inferred here.

`SUCCESS` and `SUCCESS_ZERO_RECORDS` indicate a completed source attempt and
persistence path with one or more, or zero, rows respectively in successful
upsert payloads. Provider outcomes are classified separately, even when the
other provider supplies the selected value. `FAILED` indicates an observed
provider attempt or persistence path failed. Unexpected cycle exceptions are
logged with the sanitized `collector_error` category before the worker stops.
`records_written` counts
source-tagged rows submitted by successful storage upserts, not unique inserts;
idempotent conflicts may be ignored or merged. A snapshot cycle can count both
the observation and its derived candle rows. A failed partial cycle can have a
nonzero count when an earlier write succeeded. `last_success_at` is persisted per
source and symbol and restored using bounded latest-success reads per
source/symbol after restart, so old markers are not omitted by a global history
limit. Error details
are restricted to safe categories; raw exceptions, credentials, and market
payloads are not stored. One batch summary write per cycle avoids extra writes
per source row. If that audit-table write fails, the collector logs the error
type and continues collecting, but the affected execution summary is absent.
