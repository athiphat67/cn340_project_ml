# Live Fetcher

Start new Local-first data sessions with the [M1/M2 final handoff](../../docs/M1_M2_FINAL_HANDOFF.md).
It contains the persistent local DB runbook, stored-input acceptance command,
interfaces, verified releases and pending live timing checks.

For the Mac MT5 fallback's read-only preview, setup, cutoff checks, and current
production/outcome blockers, see [Local fallback](../../docs/LOCAL_FALLBACK.md).

### Local-first prediction workbench

Create the repository Python 3.11 environment, then start the local dashboard API:

```bash
scripts/run_live_fetcher_local.sh
```

This launcher uses the existing loopback PostgreSQL/PostgREST containers and
the repository `.venv`; it does not load `.env` files or require Hosted Supabase
credentials. A prediction run creates a new run identity and saves each of the
four slot attempts per requested round locally, including failures, with run/attempt clocks
and readback verification. If a local write fails, export remains available and
the UI can retry saving the same in-memory run without repeating inference. The
separate `cn340-local-first-v1` policy labels
runs against 09:00 / 13:00 ICT deadlines; running late does not block or erase
the prediction. The frozen `cn340-two-round-v1` target/model contract remains
unchanged. Candidate selection and Hosted sync are not part of this local run.

Batch A adds an opt-in local Morning/Afternoon core runtime for Tasks 2/3 and ADVANC/KBANK.
See the [versioned two-round contract](../../docs/LIVE_PREDICTION_CONTRACT.md#two-round-contract-v1--batch-a)
for timing, targets, snapshot/release interfaces and the credential-free November 9 replay command.
`CN340_TWO_ROUND_RUNTIME=1` selects durable round worker/runtime dispatch; it remains disabled until
the Batch D rollout gates are separately approved and met. [`/api/rounds`](../../api/rounds.py) serves contract slots, attempts,
readiness and capabilities. `/api/predictions` accepts explicit round filters while retaining its
legacy behavior without them. `/api/metrics` supports the separate round-aware evaluator. Migration
013 adds the ledger and outcome RPC; it is verified on a disposable local database but remains unapplied
to the project database. Model
handoffs remain pending with null outputs; legacy rows and Task 1 retirement are unchanged.

The dashboard defaults to the compatible `settrade_web` source. Set
`LIVE_MARKET_DATA_MODE=hybrid` on the API/dashboard host after migration 010 to
read Yahoo minute bars with the existing Settrade browser collector as fallback.
Collection runs in a separate worker; dashboard requests only read storage.
The retired Oanor fetch endpoints return HTTP 410 and do not make provider requests.

## Historical Yahoo 1-minute import and candle display

`scripts/collect_yfinance_1m.py` creates a recent Yahoo OHLCV export and source
manifest for ADVANC and KBANK. Validate the two normalized CSVs before any
database write:

```bash
python3.11 scripts/import_yfinance_1m.py \
  --manifest data/raw/yfinance_1m/RUN_ID/manifest.json \
  --csv-dir outputs/set_intraday
```

This defaults to dry-run. It checks provider/source identity, source timestamps,
the SET trading calendar and sessions, duplicates, and OHLCV consistency. Add
`--apply` only after confirming the additive migration 010 is present and the
target database is correct. The importer stores source time and manifest receipt
time separately, appends by symbol/date through `SupabaseStorage`, and can be
rerun safely. It does not use Settrade snapshot rows or synthesize candles.

The read API derives 5m, 10m, 15m, and 30m bars from canonical Yahoo 1m rows.
It returns only closed buckets with every expected minute present in the same
continuous SET session. 15m is provider-only; a Settrade snapshot selection
returns no 15m candles. Aggregates remain marked as unverified Yahoo provider
data, separately from snapshot-derived fallback bars.

## Hybrid Yahoo / Playwright collector

The hybrid collector covers ADVANC, KBANK, BBL, KTB, SCB, TRUE and TTB through
their `.BK` Yahoo symbols. `market_data/yfinance_source.py` validates unadjusted
elapsed 1-minute OHLCV; `provider_router.py` controls per-symbol fallback and
cooldown; `bar_ingestion.py` aggregates provider bars; `operations/collect_market.py`
owns the reviewed-calendar clock. Configuration lives in
[`configs/live_market_data.json`](../../configs/live_market_data.json).

Install the isolated Python 3.11 collector dependencies and preview Yahoo without
database writes or browser fallback:

```bash
python3.11 -m venv .venv-collector
.venv-collector/bin/python -m pip install -r src/live_fetcher/requirements_collector.txt
.venv-collector/bin/python -m playwright install chromium
.venv-collector/bin/python -m src.live_fetcher.operations.collect_market --once
```

`--once` prints counts and error categories, without prices or credentials. A
non-trading day returns `market_closed`. Continuous collection and the HTTP host
require Supabase credentials in the process environment. After reviewing and
separately applying migration 010, check the selected database without writes:

```bash
.venv-collector/bin/python -m src.live_fetcher.operations.collector_host --collector hybrid --check
```

After operational write approval, use either continuous CLI collection or the
HTTP host (both commands below write to the selected database):

```bash
.venv-collector/bin/python -m src.live_fetcher.operations.collect_market --continuous --apply
# Alternative with /livez and /health on PORT, default 7860:
.venv-collector/bin/python -m src.live_fetcher.operations.collector_host --collector hybrid --apply
```

The worker waits outside reviewed SET days/windows, starts at 09:55 / 13:55,
and drains late Yahoo bars through 12:50 / 17:00. Yahoo is polled every 60 seconds
with at most two concurrent symbol requests. It requests the provider's current
day so a restarted worker can recover available bars. Missing bars stay missing;
current unfinished bars are excluded. A changed bar appends a revision to
`market_bars_1m`; repeated content is skipped. A→B→A reversions are retained.
The latest-revision view drives charts; these records are not wired into model
inputs or substituted for verified daily outcomes.

Yahoo freshness tolerance defaults to 20 minutes as an experimental setting.
It does not promise real-time prices. After two failed reads or excessive lag,
only affected symbols use Playwright, retaining `settrade_web` snapshot semantics.
Two successful primary reads stop fallback polling. HTTP/browser blocks latch
the browser circuit while Yahoo continues. Database failures are reported and
retried on the next clock cycle without being treated as source failures.
No browser polling occurs during lunch or the close drain. One worker instance
per database is the supported configuration.

The API `source=auto` chooses one source for the entire symbol/date series;
explicit `source=yahoo_chart_1m` or `source=settrade_web` remains available.
Yahoo aggregates use real provider OHLCV and per-minute volume sums. Browser
series remain sampled quotes/polling aggregates. All Yahoo bars/aggregates are
marked degraded; `is_complete` on a 1-minute row means the provider interval
has elapsed, not that official exchange completeness was verified. First receipt
timestamps and immutable revisions are retained for future cutoff checks. The
dashboard labels Yahoo as `Delayed`, browser substitution as `Fallback`, and
shows source and source time. Strict ML readiness remains independently gated.

`Dockerfile.collector` includes these dependencies and starts the HTTP hybrid
host. Deploy it to an always-running host with the existing Supabase secrets;
set the dashboard's mode separately. Migration/deployment/production writes and
an observed seven-symbol market session remain external acceptance steps. See
the [deployment guide](../../docs/LIVE_FETCHER_DEPLOYMENT.md#hybrid-collector-deployment).

## Local MT5 prediction fallback

The local-first preview, guarded production runner, candidate outcome collector,
timing commands, and acceptance evidence are documented in
[Local MT5 prediction fallback](../../docs/LOCAL_FALLBACK.md). Prediction and
outcome writes require separately approved authorization guards and the global
lease migration; neither is enabled by documentation alone.

## M6 runtime and live preview

SET collection stays at one attempt per minute during the reviewed market
windows; it does not depend on finding a public WebSocket. Use the persistent
host command below on a platform that keeps the process alive:

```bash
python3.11 -m src.live_fetcher.operations.collector_host
```

`PORT` defaults to 7860. `GET /livez` reports HTTP-process liveness; `GET /health`
reports worker state, last attempted/successful cycle, symbol counts, and the
next scheduled start. A waiting worker is not evidence of a healthy data feed.
Source blocks and calendar/runtime errors leave the HTTP process alive with a
degraded worker status, so platform liveness checks cannot bypass the source
circuit by restarting it. Investigate before manually restarting a stopped worker.

Check database table/column access without collecting or writing:

```bash
python3.11 -m src.live_fetcher.operations.collector_host --check
```

This checks read access only, not migration indexes or write privileges. Apply
the reviewed migrations before collection, including 008 for provider-scoped
keys and 009 for daily history. A service-role key cannot apply SQL migrations
through the Data API. Hosting must be provisioned separately. The browser workload
did not complete a seven-symbol batch within five minutes in a local Docker
rehearsal limited to Render Free's 0.1 CPU / 512 MB, so that plan is not a verified
minute-collection host. See the [deployment evidence](../../docs/LIVE_FETCHER_DEPLOYMENT.md#33-m6-acceptance-evidence).

The dashboard's US market page (`#/us-market`) requests read-only one-minute
bars from Alpaca's IEX feed through `/api/us_market`. Configure `ALPACA_API_KEY`,
`ALPACA_API_SECRET`, and `DASHBOARD_US_SYMBOLS` on the server. Without credentials,
the page reports that provider data is unavailable. Credentials stay server-side;
US bars are not written to SET storage or used as prediction inputs. The endpoint
does not imply a current market session unless provider data confirms one.

M6 deployment acceptance requires database readiness, private access for stored
SET history, a running cloud collector, and an observed active-market run with
advancing source timestamps and candle coverage. Passing local tests or seeing
An available US quote does not satisfy those external checks.

## Standalone Settrade browser collector (legacy mode)

The collector reads the Settrade quote pages for the seven configured market-data symbols and writes observations through the existing provider-neutral `SourceBatch` / `SourceObservation` boundary. Rows use source `settrade_web` and `QUOTE_SNAPSHOT`; the shared ingestion path keeps them degraded and derives polling candles under the same source key. MT5 remains a separate manual/recovery input. No source is selected or substituted automatically.

At the end of each successfully completed market session, the worker rebuilds
closed 5-, 10-, and 30-minute candles from that session's stored observations.
This final pass covers the last bar when the regular polling loop ends exactly
at the session boundary. It reuses the existing candle coverage rules and
source-scoped upserts; it does not backfill missing observations or make an
incomplete candle healthy. A session with a source-block or collection error
does not run the final pass.

M6 still needs an observed cloud session before its live-data acceptance gate
can pass. Current read-only evidence found no `settrade_web` observations and
the collector workflow had no recorded run; the local implementation does not
by itself prove continuous cloud collection or active-market coverage.

## Daily dashboard history

The dashboard's `1d` interval reads daily OHLC shown in the public SET
historical-trading pages for `ADVANC` and `KBANK` from `daily_market_history`,
source `set_web_daily`. These rows are copied from the visible published table;
they do not share keys or storage with Settrade quote snapshots and are not
wired into prediction features. The chart date range is limited to 31 calendar
days. The importer waits for hydrated table rows, chooses and confirms the
50-row page size, and rejects a page that does not reach the requested start
date. It validates symbol, range, OHLC consistency, and the visible-table hash
before previewing rows:

```bash
python3.11 -m src.live_fetcher.operations.import_set_daily_history \
  --start-date YYYY-MM-DD --end-date YYYY-MM-DD
```

The command is dry-run by default and reads one public history page per symbol;
it never calls the page's internal JSON endpoint and does not require an API key.
It shows the requested range, row count, and up to five rows. The existing
Playwright dependency is required. Applying migration 009 and running the
command with `--apply` writes to Supabase; that step requires separate approval.
Keep the dashboard behind access protection before serving the stored history.

### Retrospective Task 3 baseline anchors

The local Metrics evaluator can compare historical selected predictions with a
no-change baseline after prediction logs exist. Morning uses the previous SET
session close; Afternoon uses the observed Pi M1 close from the bar ending at
12:30 ICT. The backfill keeps the source event time and actual receipt time,
labels reconstructed anchors `RECONSTRUCTED_RETROSPECTIVE`, and never reads
actual outcomes while deriving them:

```bash
.venv-collector/bin/python -m src.live_fetcher.operations.backfill_task3_baselines \
  --from-date YYYY-MM-DD --through-date YYYY-MM-DD
```

This previews by default. Add `--apply` to append baseline evidence and any
missing prior-session SET close to the isolated loopback workbench database.
The Metrics page then pairs model and baseline errors on the same selected
samples and shows how many anchors were reconstructed. Retrospective anchors
do not prove that a prediction or its source data was available on time. The
Local-First sync envelope carries the append-only baseline-evidence revisions
beside runs, attempts, candidate events, actual revisions, and bounded market
bars; it does not dump the local PostgreSQL database or transmit credentials.
Hosted migration 024 exposes evidence from the newest envelope per target date
through the protected review RPC, and the review evaluator uses the latest
baseline revision for each selected Task 3 attempt.

The GitHub Actions workflow `Refresh SET daily history` runs Monday through
Friday at 07:17 Asia/Bangkok and refreshes only `daily_market_history` from the
visible SET pages. It does not append `daily_outcomes`. The schedule runs only
after this workflow is merged into the repository's default branch; manual
dispatch from another branch is skipped. It requires migration 009 and the
repository secrets `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.

Only quote timestamps on the exact minute grid and no more than five minutes old are accepted. The adapter reads the displayed market status and accepts canonical observations only for `Open1` or `Open2`; `Closed` and `PreOpen` rows are excluded as non-circuit inactive results. Missing or unknown status is malformed. Inactive and stale quotes do not open the source-block circuit, and the worker does not assume a fixed afternoon continuous-open time. Valid symbols from a partially failed read are persisted; missing symbols get the existing `NO_DATA` row and per-symbol details appear in worker logs. HTTP blocks and malformed page contracts stop further symbol reads and end that worker session after any already-read valid observations are persisted.

Install the browser-only dependency in an isolated Python 3.11 environment and install Chromium:

```bash
python3.11 -m venv .venv-browser
.venv-browser/bin/python -m pip install -r src/live_fetcher/requirements_browser.txt
.venv-browser/bin/python -m playwright install chromium
```

Set credentials for a **Supabase staging project** in `.env.local` (or the shell), then run one named session:

```bash
export SUPABASE_URL='https://STAGING_PROJECT.supabase.co'
export SUPABASE_SERVICE_ROLE_KEY='...'
scripts/fetch_local.sh morning
```

The other supported session is `--session afternoon`. The worker uses the repository SET trading calendar, anchors cycles to one-minute boundaries, skips missed ticks after slow cycles, and exits at session close. It logs one structured cycle summary per attempt. A source block, selector-contract failure, or opened circuit stops the current worker session. Transient page errors receive one retry; repeated transient failures open the adapter circuit. The circuit is latched for the process lifetime. There is no proxy, stealth mode, CAPTCHA handling, or automatic failover.

For a persistent Linux cloud host, run:

```bash
python3.11 -m src.live_fetcher.operations.collect_settrade --continuous
```

It waits for the
current or next collection window using the same reviewed calendar, skips
weekends and holidays, and closes Chromium between sessions. Calendar coverage
must be renewed before a new uncovered year. A block, malformed page, or opened
circuit exits with code 78 so the supplied supervisor will not restart around
the source stop. Missing credentials or calendar coverage also exit 78;
unexpected runtime failures exit 1.

[`../../Dockerfile.collector`](../../Dockerfile.collector) packages the existing
browser dependency without model packages. The Linux service example and setup
commands are in the [persistent cloud host guide](../../docs/LIVE_FETCHER_DEPLOYMENT.md#31-persistent-cloud-host).
This mode still reloads Settrade pages once per minute during collection windows;
it does not turn quote snapshots into a tick stream. The DOM observer in the
scratch experiment has not established that an unattended page receives live
updates. Supabase Realtime would only forward database changes to the dashboard.

Persistence uses migration 008's source-aware observation and candle keys. Re-reading the same source/symbol/minute is an idempotent upsert; the source timestamp for each symbol determines its own candle rebuild window. Failure rows are stored using the existing observations contract. No new migration or collection-run table is required for this worker: its per-cycle heartbeat is emitted to process logs, while persisted source observations provide the durable market-data record.

Displayed volume is retained in the page's displayed units without conversion. The adapter does not assert official volume units, produce `True1mBar`, or alter active Task 2/3 feature or release contracts. Confirm data-use rights and selector behavior for the intended deployment environment before enabling collection.

Do not configure this worker as a Vercel function or API route. The dashboard server can run separately with `scripts/run_live_fetcher_local.sh`. The repository includes a manual GitHub Actions workflow, `Settrade market-session collector`, that runs one selected session in the cloud. It requires repository secrets `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, plus migrations 001–008 in the target database. It is not scheduled automatically; private-repository free runner minutes are not enough for continuous collection throughout a full month. Applying migrations, writing to a production Supabase project, creating recurring cloud jobs, or deploying the dashboard remains a separate operation.

## Two-round outcome evidence

Batch C validates outcomes against the versioned target definitions before storage. The evidence
file is a JSON array containing the fields returned by `build_round_outcome`, including numeric
`actual_value`, optional reference fields, and provenance (`source`, timezone-aware `received_at`,
`content_hash`, `finality: "final"`, `actual_approved: true`, and the matching `policy_version`).
Task 2 also carries a separately approved reference source, receipt timestamp, and SHA-256 hash
inside provenance. Its label is derived from the actual/reference pair; Task 3's numeric outcome must
equal its actual. Evidence received
before the session close, provisional evidence, wrong target IDs, or unapproved opening references
are rejected.

Validate a reviewed evidence export without writing:

```bash
python3.11 -m src.live_fetcher.operations.import_round_outcomes /path/to/round-outcomes.json
```

After review, `--apply` writes each record through the append-only outcome RPC. Exact retries are
idempotent; a conflicting value for a logical slot fails. The importer does not fetch or infer
actuals from charts. The revised migration 013 and outcome RPC were applied and exercised against a
disposable local PostgreSQL 18 database on 2026-11-08. They have not been applied to project or cloud
infrastructure.

`GET /api/metrics?contract_version=cn340-two-round-v1` uses exact contract/date/symbol/task/round
joins, first on-time outputs, and final outcomes. Its round-aware dashboard cards remain separate
from the legacy daily-outcome metrics below.

Local prediction evaluation is available through `GET /api/workbench/evaluations?from=YYYY-MM-DD&to=YYYY-MM-DD`.
It joins saved candidate-selection events to append-only actual revisions, then reports task, symbol,
round, model release, input path, actual source/finality, and the at-deadline, flexible, or retrospective
cohort. A single `date=YYYY-MM-DD` filter remains supported. Empty or incomplete cohorts retain their
pending reason and coverage rather than receiving a fabricated score.

The Metrics page can export one XLSX workbook through the selected date. `Daily` contains one row for
every selected candidate, including replay and incomplete-evidence rows; it includes prediction/actual
error, daily metrics, baseline, available session reference and actual close, evidence status/source,
and timestamps. `Cumulative` summarizes the same included sample set overall, by symbol, and by
symbol/session. Missing values stay blank. The outcome record currently retains the reference price
and actual close rather than complete OHLC for every source, so the workbook does not invent missing
bar fields.

## Verified daily outcomes

The dashboard metrics read append-only `daily_outcomes` records with source
`set_web_daily`. Preview the latest completed SET sessions without writing:

```bash
python3.11 -m src.live_fetcher.operations.import_set_daily_outcomes
```

The importer reads the visible SET history table for the prior 31 calendar days
and uses the reviewed trading calendar to match each close only to the exact
previous SET session. It fetches that predecessor separately when it falls
before the selected window. It accepts a close only when the fresh page fetch
occurred on a later Bangkok date than the session; the current date is never
scored. If the prior-session close is unavailable, the official close is still
stored with `previous_close = NULL`: Task 3 can use the close, while Task 2
remains unscored for that date.
When the first target session's predecessor is outside the fetched window, a
failure to fetch that predecessor aborts the import; later missing predecessors
are retained as `NULL` and reported.

After reviewing the dry-run report, add `--apply` to upsert source-hashed OHLC
into `daily_market_history` and append eligible outcomes. The importer checks
all selected symbols for conflicts before writing. Exact existing
`(symbol, trade_date, source, close, previous_close)` matches are skipped;
different values fail closed and are never updated. An outcome first stored
without a prior close cannot later be silently enriched: a later non-null
previous close is a conflict that requires manual review. A request failure
after the chart-history upsert but before the outcome append can leave chart
history refreshed; rerunning is safe when the outcome values match.

The GitHub Actions workflow `Import verified SET daily outcomes` runs on
weekdays at 07:17 Asia/Bangkok and can also be started manually. GitHub schedule
starts are best effort and only run from the repository's default branch. This
feature-branch workflow will not schedule itself until an authorized user merges
or pushes it to the default branch. Manual dispatch must also target the default
branch; this workflow's job condition skips accidental runs selected from any
other ref. This condition is not a security boundary: a collaborator who can
change workflows could remove it. Stronger isolation requires environment-
scoped credentials and an environment deployment policy that allows only the
default branch. This change does not configure those settings or move the
existing repository secrets.
It needs the existing `SUPABASE_URL` and
`SUPABASE_SERVICE_ROLE_KEY` repository secrets and migrations 004 and 009. No
database or cloud workflow was changed by adding this code. Metrics remain
unavailable until the workflow has successfully written outcomes and the
dashboard is configured to read that Supabase project.

## Prediction input readiness

The active runtime supports Task 2 (Up/Not Up) and Task 3 (price regression). Task 1 is retired from scheduling, model discovery, storage writes, API evaluation, and the dashboard; historical Task 1 prediction and audit rows remain stored but are excluded from active reads and evaluation. Task 2 remains fail-closed when its contract-matching live features are unavailable. Task 3 requires its configured current-session features or uses the explicitly recorded fallback. Settrade snapshots remain shared market data and are not made eligible model inputs by this documentation change.

The Local Workbench treats readiness as advisory: its check uses `--readiness-only` and never runs inference, while Predict attempts each selected slot independently and saves its model-supported output or a slot-specific execution reason. A readiness-only CLI run exits successfully when diagnostics were produced, including degraded or incomplete input warnings; it does not report a model execution failure. Persisted M1 history reads only the symbol union declared by the selected active release contracts, including their optional peer inputs, and batches the selected slots into one read per round. The read emits storage connection and M1 history-read durations so storage latency can be distinguished from provider fetch and model inference. A `LIVE` one-click request outside the current round's canonical submission window still runs through the local Preview/Replay executor and is marked local-only, late or retrospective; it is never represented as an on-time LIVE result. In-window LIVE execution keeps its existing release, event/receipt and delivery checks. Neither path relaxes the active adapter contract or uses future market data. Readiness identifies missing inputs but does not claim when a provider will publish them unless separately verified.

## Persistent collection attempts

Hybrid collection writes one idempotent, batched per-symbol summary per
observed cycle to `market_collection_attempts`. Applying additive migration
[`011_collection_attempts.sql`](../../supabase/migrations/011_collection_attempts.sql)
is a separate database action and has not been performed by these code changes.
Hybrid readiness checks this table; until migration 011 is applied, attempt-log
status is unavailable and collection continues without persistent summaries.

`SUCCESS` means a provider attempt and its persistence path completed with one
or more rows submitted to storage. `SUCCESS_ZERO_RECORDS` means the attempt
completed without an error but submitted no rows in that cycle. Each provider
is classified independently, even when another provider supplies the selected
dashboard value. `FAILED` means an observed provider attempt or its persistence
path failed. An unexpected cycle exception is summarized with the sanitized
`collector_error` category before the worker stops. `SKIPPED` is used
only when a provider or symbol cooldown explains why no provider call occurred.
`NO_ATTEMPT` means this process observed a scheduler cycle but no provider call
for that symbol; it does not infer missed cycles during process downtime.
`scheduled_at` is the polling slot aligned to the configured interval and
clamped to session open, not the provider-side request timestamp.

`records_written` counts rows in successful source-tagged upsert payloads for
that symbol during the cycle. It is not a count of unique inserts: idempotent
conflicts may update or ignore existing rows, and a Settrade snapshot cycle can
count both its observation row and derived candle rows. A failed partial cycle
can have a nonzero count when an earlier write succeeded. `last_success_at` is
maintained per source and symbol and restored with bounded latest-success reads
per source/symbol after a process restart, so long-running jobs do not lose old
markers to a global history limit. Error details contain allowlisted categories only, never raw
provider messages or credentials. Summary writes are batched once per cycle; if
the log table is unavailable, collection proceeds and reports the unavailable
summary status.
