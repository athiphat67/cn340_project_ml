# Live stock fetcher deployment

This service polls one Oanor request for the seven-symbol Task 1 context
(`ADVANC,KBANK,BBL,KTB,SCB,TRUE,TTB`), persists minute
observations in Supabase, derives only complete polling-based 5-minute, 10-minute, and 30-minute candles,
and exposes a small health dashboard. The candles are approximations from quote
snapshots, not official SET minute OHLCV.

No deployment, database migration, hosting project, or scheduler is created by the files
in this repository. Apply each external step only after review.

Implementation modules are grouped under `src/live_fetcher/market_data/`,
`prediction/`, `operations/`, and `manual/`. The package root keeps shared constants
and the `server` and `predict_once` compatibility entrypoints; Docker, API handlers,
and current scripts import the grouped modules directly.

## 1. Prepare Supabase

Review and apply [`../supabase/migrations/001_live_market_data.sql`](../supabase/migrations/001_live_market_data.sql),
then [`../supabase/migrations/002_live_market_data_5m.sql`](../supabase/migrations/002_live_market_data_5m.sql),
then [`../supabase/migrations/003_live_pipeline_tables.sql`](../supabase/migrations/003_live_pipeline_tables.sql),
then [`../supabase/migrations/004_prediction_contract.sql`](../supabase/migrations/004_prediction_contract.sql),
and finally [`../supabase/migrations/005_task1_context_symbols.sql`](../supabase/migrations/005_task1_context_symbols.sql)
to the intended Supabase project. They create:

- `public.observations`
- `public.candles_5m`
- `public.candles_10m`
- `public.candles_30m`
- `public.predictions`
- `public.daily_outcomes`

Migration 005 permits the seven input-context symbols in observations and candle tables.
Prediction and outcome rows remain limited to `ADVANC` and `KBANK`.

The fetcher writes observations and the three candle tables. The prediction
worker writes `predictions` and `prediction_audit`; outcomes need a separately
verified close-ingestion job. `POST /fetch` never writes predictions.

`observations` is the 1-minute source contract for Task 3 users who want
snapshot bars. It is not a true exchange 1-minute OHLCV feed: `price` is one
polling snapshot and `volume_delta` is derived from the provider's cumulative
volume. A Task 3 adapter should use `status = 'OK'`, enforce a complete minute
grid, and map the snapshot price to its declared feature representation.

All tables have RLS enabled, no public policy, and no `anon` or `authenticated`
privileges. The server uses the service-role key; never expose that key to browser
JavaScript.

## 2. Run locally

Set the variables in the shell rather than committing a populated `.env` file:

For a local smoke test, the repository includes two helpers. Put only the three
connection values below in an ignored `.env.local` file (or the existing `.env`), then run:

```bash
./scripts/run_live_fetcher_local.sh
```

The helper creates `.live_fetcher_secret` once and reuses it, so a second
terminal can trigger a fetch without manually copying the secret:

```bash
./scripts/fetch_local.sh
```

The helper prefers `.env.local`, falls back to `.env`, and respects an explicit
`LIVE_FETCHER_ENV_FILE` override. Stop the server with `Ctrl+C`. These env files
and `.live_fetcher_secret` are ignored by Git.

```bash
export OANOR_SET_API_KEY='...'
export SUPABASE_URL='https://PROJECT.supabase.co'
export SUPABASE_SERVICE_ROLE_KEY='...'
export FETCH_ENDPOINT_SECRET='use-a-long-random-value'
export PORT=7860
python3.11 -m src.live_fetcher.operations.server
```

Check the read-only endpoints and trigger one authenticated fetch:

```bash
curl --fail http://127.0.0.1:7860/health
curl --fail -X POST \
  -H "X-Fetch-Secret: $FETCH_ENDPOINT_SECRET" \
  http://127.0.0.1:7860/fetch

# After the data clock has collected the latest eligible context:
curl --fail -X POST \
  -H "X-Fetch-Secret: $FETCH_ENDPOINT_SECRET" \
  http://127.0.0.1:7860/predict
```

`GET /` and `GET /health` never contact Oanor. Only authenticated `POST /fetch`
fetches and writes data.

The local root and Vercel both serve `public/index.html`. The local server supports
`/api/health`, `/api/candles`, and `/api/predictions` to keep the same read-only
dashboard behavior. `/api/predictions?date=YYYY-MM-DD` retains target-date filtering;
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
must contain `OANOR_SET_API_KEY`, `SUPABASE_URL`,
`SUPABASE_SERVICE_ROLE_KEY`, and `FETCH_ENDPOINT_SECRET` for both Production
and Preview. Never expose the service-role key or endpoint secret to browser
JavaScript. The Vercel branch deployment is the URL in
[`../supabase/scheduler_free.sql`](../supabase/scheduler_free.sql).

Use the existing **Supabase Free** project as the clock: enable `pg_cron`,
`pg_net`, and Vault in its dashboard; store the **existing** Vercel
`FETCH_ENDPOINT_SECRET` as the Vault secret `cn340_fetch_endpoint_secret`;
then apply `scheduler_free.sql` once in the SQL Editor. The named job is
idempotent on reapplication. While Oanor returns HTTP 429, this schedule
invokes authenticated `POST /api/predict` only from 15:46 to 15:59 and
17:00 to 17:09 Bangkok time. Task 1 becomes due at 15:46, Task 2 at
15:55, Task 3 at 15:59, and six next-day slots at 17:00. Repeated calls
read stored identities and never overwrite a prior prediction. Missing
features or peer bundles produce explicitly audited baselines, not model
scores. The minute fetcher is **not scheduled** until Oanor quota is resolved.

This uses the existing free services, not a paid worker. It is still
best-effort: a missed 15:59 cron invocation, Vercel cold start, or Supabase
outage can prevent an on-time Task 3 row. There is no free-tier timing SLA.
Oanor 429 means current-session candles will not be collected by this schedule;
missing minute observations cannot be recreated from polling.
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
