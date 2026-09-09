# Live stock fetcher deployment

This service polls one Oanor request for `ADVANC,KBANK`, persists minute
observations in Supabase, derives only complete polling-based 5-minute, 10-minute, and 30-minute candles,
and exposes a small health dashboard. The candles are approximations from quote
snapshots, not official SET minute OHLCV.

No deployment, database migration, Space, or scheduler is created by the files
in this repository. Apply each external step only after review.

## 1. Prepare Supabase

Review and apply [`../supabase/migrations/001_live_market_data.sql`](../supabase/migrations/001_live_market_data.sql),
then [`../supabase/migrations/002_live_market_data_5m.sql`](../supabase/migrations/002_live_market_data_5m.sql),
then [`../supabase/migrations/003_live_pipeline_tables.sql`](../supabase/migrations/003_live_pipeline_tables.sql)
to the intended Supabase project. They create:

- `public.observations`
- `public.candles_5m`
- `public.candles_10m`
- `public.candles_30m`
- `public.predictions`
- `public.daily_outcomes`

The fetcher writes observations and the three candle tables. The prediction and
outcome tables are the shared ledger for the next task-specific prediction
runner; they are not populated by `POST /fetch` yet.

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
connection values below in an ignored `.env.local` file, then run:

```bash
./scripts/run_live_fetcher_local.sh
```

The helper creates `.live_fetcher_secret` once and reuses it, so a second
terminal can trigger a fetch without manually copying the secret:

```bash
./scripts/fetch_local.sh
```

Stop the server with `Ctrl+C`. The `.env.local` and `.live_fetcher_secret` files
are ignored by Git.

```bash
export OANOR_SET_API_KEY='...'
export SUPABASE_URL='https://PROJECT.supabase.co'
export SUPABASE_SERVICE_ROLE_KEY='...'
export FETCH_ENDPOINT_SECRET='use-a-long-random-value'
export PORT=7860
python3.11 -m src.live_fetcher.server
```

Check the read-only endpoints and trigger one authenticated fetch:

```bash
curl --fail http://127.0.0.1:7860/health
curl --fail -X POST \
  -H "X-Fetch-Secret: $FETCH_ENDPOINT_SECRET" \
  http://127.0.0.1:7860/fetch
```

`GET /` and `GET /health` never contact Oanor. Only authenticated `POST /fetch`
fetches and writes data.

## 3. Prepare a Hugging Face Docker Space

Create the Space with the Docker SDK, or ensure its Space `README.md` starts with
equivalent metadata:

```yaml
---
title: SET Live Fetcher
sdk: docker
app_port: 7860
---
```

Push the reviewed repository contents to the Space only after separate approval.
The root `Dockerfile` runs the standard-library HTTP server on port `7860` and
does not install the project's ML dependencies.

In Space Settings, add these as secrets:

- `OANOR_SET_API_KEY`
- `SUPABASE_SERVICE_ROLE_KEY`
- `FETCH_ENDPOINT_SECRET`

Add `SUPABASE_URL` and optional `PORT=7860` as variables. A private Space is
recommended because the dashboard contains operational timing information.
Hugging Face disk is not used for persistence.

After the build is healthy, verify:

```bash
curl --fail https://YOUR-SPACE.hf.space/health
curl --fail -X POST \
  -H "X-Fetch-Secret: $FETCH_ENDPOINT_SECRET" \
  https://YOUR-SPACE.hf.space/fetch
```

## 4. Configure cron-job.org

Create one job with:

- URL: `https://YOUR-SPACE.hf.space/fetch`
- Method: `POST`
- Schedule: every minute during the SET sessions, timezone `Asia/Bangkok`
- Header: `X-Fetch-Secret: <the same FETCH_ENDPOINT_SECRET>`
- Request timeout: at least 30 seconds
- Saved response bodies: disabled
- Failure notification: enabled

Do not place the secret in the URL or request body. Test one manual execution and
confirm that both symbols return `OK` before enabling the schedule.

The 1-minute job is the data collection clock: the container does not fetch on
its own. A separate 12-hour health ping is optional, but it cannot replace the
1-minute job and cannot preserve every observation. A free Space may sleep;
each scheduled `/fetch` request wakes it, with any cold-start minute treated as
missing data.

## 5. Monitor

`GET /health` reports database state and one of these states per symbol:

- `HEALTHY` — latest successful observation is no more than 180 seconds old
- `STALE` — observation is older during a configured SET session
- `ERROR` — the latest fetch failed
- `MARKET_CLOSED` — weekday time is outside `09:30–12:30` or `13:30–16:40`
- `NO_DATA` — no successful observation exists

The session check handles weekends and the configured broad SET hours. It does
not yet contain an authoritative future SET holiday calendar. Supabase remains
the source of truth across Space restarts; any minute missed during restart stays
missing and therefore cannot produce a complete candle.
