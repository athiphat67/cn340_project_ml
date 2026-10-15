# Live stock fetcher deployment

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

The dashboard exposes stored SET history through its read-only API. Enable
hosting access protection before serving the history through the hosted app.

Implementation modules are grouped under `src/live_fetcher/market_data/`,
`prediction/`, `operations/`, and `manual/`. The package root keeps shared constants
and the `server` and `predict_once` compatibility entrypoints; Docker, API handlers,
and current scripts import the grouped modules directly.

## 1. Prepare Supabase

Review and apply [`../supabase/migrations/001_live_market_data.sql`](../supabase/migrations/001_live_market_data.sql),
then [`../supabase/migrations/002_live_market_data_5m.sql`](../supabase/migrations/002_live_market_data_5m.sql),
then [`../supabase/migrations/003_live_pipeline_tables.sql`](../supabase/migrations/003_live_pipeline_tables.sql),
then [`../supabase/migrations/004_prediction_contract.sql`](../supabase/migrations/004_prediction_contract.sql),
then [`../supabase/migrations/005_task1_context_symbols.sql`](../supabase/migrations/005_task1_context_symbols.sql),
then migrations [`006_live_data_quality.sql`](../supabase/migrations/006_live_data_quality.sql),
[`007_manual_mt5_staging.sql`](../supabase/migrations/007_manual_mt5_staging.sql),
[`008_source_aware_storage.sql`](../supabase/migrations/008_source_aware_storage.sql),
and [`009_daily_market_history.sql`](../supabase/migrations/009_daily_market_history.sql)
to the intended Supabase project. They create:

- `public.observations`
- `public.candles_5m`
- `public.candles_10m`
- `public.candles_30m`
- `public.predictions`
- `public.daily_outcomes`
- `public.daily_market_history` (public SET history-page OHLC; source `set_web_daily`)

Migration 005 permits the seven input-context symbols in observations and candle tables.
Prediction and outcome rows remain limited to `ADVANC` and `KBANK`.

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

The dashboard shell is `public/index.html`; its stylesheet and JavaScript modules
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
[`../supabase/scheduler_free.sql`](../supabase/scheduler_free.sql).

Use the existing **Supabase Free** project as the clock: enable `pg_cron`,
`pg_net`, and Vault in its dashboard; store the **existing** Vercel
`FETCH_ENDPOINT_SECRET` as the Vault secret `cn340_fetch_endpoint_secret`;
then apply `scheduler_free.sql` once in the SQL Editor. The named job is
idempotent on reapplication. This schedule
invokes authenticated `POST /api/predict` only from 15:46 to 15:59 and
17:00 to 17:09 Bangkok time. Task 1 becomes due at 15:46, Task 2 at
15:55, Task 3 at 15:59, and six next-day slots at 17:00. Repeated calls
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
six distinct intraday rows before 16:00 and six next-day rows after 17:00,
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

Install the [systemd service example](../deploy/systemd/cn340-settrade.service)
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

## 4. Closed-market rehearsal

Before enabling the cron job, run a closed-market contract rehearsal:

```bash
python3.11 -m src.live_fetcher.operations.predict_once \
  --origin-date 2026-09-28 \
  --as-of 2026-09-28T15:56:00+07:00 \
  --dry-run
```

The rehearsal should report `expected_slots: 12` and `rows_created: 12` when
fallback anchors exist. The separate manifest summarizes each affected target
date's 12 expected identities. It reads Supabase but does not write predictions or
audits. Twelve degraded rows prove only contract/fallback execution, not that
any peer model is ready. Inspect `model_version`, `status`, and each audit reason.
`--as-of` is supported only with `--dry-run`; live writes use the real clock.

## 4.1 Model adapter configuration

The live service does not import PyTorch, pandas, or joblib at startup. It
discovers peer releases only when their paths are mounted explicitly:

- `TASK1_BUNDLE_PATH` and `TASK1_SOURCE_ROOT` for the Task 1 joblib handoff.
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

Task 1 and Task 2 have no feature-builder connection in the runner yet: their
feature maps are empty. Merely mounting a JSON snapshot or a bundle does not
connect it. These slots use audited fallback until the peer feature pipelines
are explicitly integrated. The current Vercel functions provide only
stdlib execution; Task 1/2 numerical dependencies and trusted bundles require
a separately verified inference environment.

The Vercel function can load the Task 3 standard-library scorer, but no
Task 1/2 bundle or feature builder is packaged. Those slots will be explicit
baselines until a separately verified inference package and peer feature
mapping are deployed. Task 3 will also baseline when minute continuity or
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
[`../configs/set_trading_calendar.json`](../configs/set_trading_calendar.json), sourced from
the official SET annual calendar. A new year must be reviewed and added before it is used;
an unknown year fails closed instead of guessing a next trading day. The live policy in
`src/live_fetcher/prediction/prediction_schedule.py` derives target dates, task/horizon timing, and expected
slot identities from that calendar and the frozen release cutoffs.
