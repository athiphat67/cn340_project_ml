# Live Prediction Contract

## Two-round contract v1 — Batch A

The approved new contract is `cn340-two-round-v1`, defined in
[`prediction_rounds.json`](../configs/prediction_rounds.json). Batch A implements the local
contract/core runtime. Batch B adds an additive transactional ledger and read APIs. Batch C adds
validated outcomes, round-specific evaluation, and dashboard views. Batch D packages and verifies
the local runtime path; external activation remains a separate rollout decision. Migrations 013–016
were applied to the intended Supabase project outside the migration ledger; reconcile that state
before applying them again.

One reviewed trading date D has eight logical slots:
`(contract_version, trade_date, symbol, task, round)` for ADVANC/KBANK × Task 2/3 × morning/afternoon.
Source, release, execution mode and revisions describe attempts, never additional slots.
Both rounds target D. Task 1 is excluded.

All boundaries use Asia/Bangkok. Morning event end, receipt and ingestion must be strictly before
09:20; 09:20:00 itself is excluded. Afternoon event and receipt cutoffs are inclusive. Prediction
deadlines are exclusive. These rules apply to every Task 2 and Task 3 model and both symbols.

| Round | Preflight | Maximum event end | Maximum receipt/ingestion | Inference start | Deadline |
|---|---|---|---|---|---|
| Morning | 09:15 | before 09:20 | before 09:20 | 09:22 | before 09:30 |
| Afternoon | 12:45 | 12:30 | 12:50 | 12:52 | before 13:00 |

For the data engineer: provide finalized observations with their actual event end, receipt and
ingestion times and source provenance. A bar ending or first received at 09:20 is ineligible for
the morning snapshot. The afternoon snapshot may include bars ending at 12:30 and received and
ingested by 12:50. Never backdate the receipt of historical downloads. Missing inputs leave the
slot blocked or pending; do not synthesize predictions. The Python snapshot selector enforces the
strict morning boundary; database RPC constraints and other ingestion paths require separate
verification before cloud activation.

Task 3 v9 requires at least 21 trading days of daily OHLCV for ADVANC and KBANK,
and M1 OHLCV history for its volume features. Its morning primary models use the previous
session's S50 front-month futures values; KBANK also uses BBL, KTB, SCB, TTB, KKP and TISCO
auction prices. The models use Yahoo `^GSPC`, `THD`, `THB=X`, `^N225`, and `^HSI`, the SET
calendar and announced XD information. The afternoon model also needs today's completed M1 bars
through 12:30. Daily and intraday volume histories must use consistent sources. The handoff includes
model-specific fallbacks; each requires its own inputs and must be explicitly registered and audited.
Presence of rows in storage does not establish cutoff-time availability or complete coverage.

The v9 deploy data builder extends the v5 official daily snapshot after 2026-09-04 with
daily OHLCV aggregated from the same Pi MT5 M1 export, tagged `mt5_1m_derived`. The local
runtime therefore aggregates all observed M1 sessions with the same first/max/min/last/sum
rules, retains that derived source identity, and admits a date only when its OHLCV exactly
matches the corresponding Pi MT5 D1 candle. Derived demo rows remain `DEGRADED`; they are
not labeled official SET data. This changes neither model features nor their semantics.
Official SET close remains mandatory for Task 2 afternoon actuals and Task 3 afternoon
targets. Pi MT5 M1 may score only targets whose approved target definition names the same
terminal-session evidence.

| Target definition ID | Frozen meaning |
|---|---|
| `task2-morning-open-to-morning-close-v1` | Up iff close of the M1 bar ending 12:30 exceeds the open of the M1 bar starting at 10:00; otherwise Not Up |
| `task2-afternoon-open-to-official-close-v1` | Up iff official daily close exceeds the open of the first observed afternoon M1 bar; otherwise Not Up |
| `task3-morning-close-1230-thb-v1` | Raw THB morning close at 12:30 from approved terminal-session evidence |
| `task3-official-daily-close-thb-v1` | Official same-day raw THB close including the closing auction |

For the 2026 schedule, the morning reference is the 10:00 M1 bar, matching the Task 2
handoff's entry and the training-session definition. The afternoon reference search begins at
13:55, matching the V37/V40 handoff. The selected afternoon bar is the first observed M1 bar at
or after that time and before 16:30.

An outcome carries the actual numeric value, reference kind/value where required, provenance,
finality, and policy version. It is scoreable only when its target definition and outcome kind match
the selected slot, the actual evidence is explicitly approved, provenance is complete, `finality` is
`final`, and the evidence receipt is later than the target session's close. Task 2 also requires an
explicitly approved opening reference with its own source, M1 bar start, `open` field, receipt time,
and SHA-256 content hash. The approved first observed M1 open is a proxy, not a claim about the
exchange auction opening price. This reference is an outcome input, known after prediction; it is
never a pre-cutoff model input. Task 2 labels are recomputed from the actual and approved reference;
the stored label must agree. The owner must establish that the recorded bar is the first observed
opening bar for that source; an isolated bar alone cannot establish completeness. Missing or unapproved evidence remains
unscoreable. `import_round_outcomes` validates a JSON array before writing; `--apply` uses the
append-only outcome RPC. The RPC accepts an exact idempotent repeat and rejects a conflicting final
outcome for the same slot.

`GET /api/metrics?contract_version=cn340-two-round-v1` evaluates only two-round attempts and
outcomes, joined on contract version, trade date, symbol, task, and round. Its optional filters are
`task`, `symbol`, and `round`; the existing period filters also apply. The canonical result is the
first structurally valid on-time successful `LIVE` output with a `READY` release and input state,
by persisted time, issuance time, revision, and attempt ID. Corrections and other releases do not replace it. Metrics remain separated by task,
round, symbol, and release. Task 2 reports accuracy, balanced accuracy, F1 Up, and the confusion
matrix. Task 3 reports MAE and RMSE. Missing predictions, non-final outcomes, mismatched target
identities, and absent evidence are excluded and shown as missing/unscoreable; metrics that cannot
be defined remain null. The Prediction Log displays the eight logical slots and release/result/
outcome states for the selected date. Its symbol, task, and round filters apply to that view; Analysis
has separate period, symbol, task, and round filters. Slot displays keep model readiness, input
state, latest execution status, canonical prediction, actual availability, and evaluation eligibility
separate. Input receipt times come from the persisted snapshot provenance; receipt time alone does not prove
source freshness, which remains unknown without event-time evidence. Evaluation eligibility requires
both a canonical prediction and a validated final outcome. Legacy intraday/next-day predictions and metrics remain available inside a closed
`Legacy archive` and do not control round metrics or page status.

### Calendar and policy versions

The new policy pins `set-reviewed-2026-11-08` inside
[`set_trading_calendar.json`](../configs/set_trading_calendar.json). The
[official SET holiday list](https://www.set.or.th/en/about/event-calendar/holiday), reviewed November 8,
lists March 3 and October 16 as closures and excludes July 30. The reviewed snapshot therefore
adds March 3 and removes July 30. Unknown years/versions fail closed, including unknown-year
weekends. Verified closures/weekends generate zero slots. The unchanged top-level dates remain
`set-legacy-2026-v1`; legacy callers keep that calendar by default. Never apply the new schedule
retrospectively to legacy records or infer historical activation from slot enumeration.

### Input boundary

[`InputProvider`](../src/live_fetcher/prediction/input_snapshot.py) exposes:

```text
read_bars(symbols, interval, event_range, received_by) -> InputRead
read_daily_references(symbols, date_range, received_by) -> InputRead
```

`InputRead` includes records, read provenance and an explicit complete-read flag. Partial reads
block execution. `RecordsInputProvider` supports validated in-memory/storage exports;
`FileInputProvider` reads a JSON array in the same normalized schema. Batch B adds bounded as-of
reads for already constrained Yahoo M1 and SET daily-history sources. No provider check is widened.

Normalized records retain canonical/provider symbol, source, data kind, interval, trade date,
event start/end, timestamp convention, raw price basis, numeric fields and explicit units,
receipt and ingestion instants, source content hash, revision identity/number, completeness,
session and quality. Fields/units are JSON objects in exports and immutable tuples in snapshots.
Bars have kind `bars`, a genuine bar data kind, `bar_open` convention, OHLC and completed interval
end. Daily references have kind `daily_references`, data kind `daily_reference`, interval `1d`,
`reference_event` convention, equal start/end, and a reference kind. They must precede D.
Receipt and ingestion must be genuine system evidence; downloaded history is never backdated.
The source content hash is retained as provenance; the runtime independently hashes the complete
selected snapshot, rather than claiming it can reconstruct the provider's original bytes.

Each `RoundRelease` declares its sources, peers, intervals, calendar-day lookbacks, fields, units,
minimum records, sessions, quality policy, daily reference kinds and optional contiguous coverage.
No M1 or twenty-close requirement is imposed. No provider is approved by chart availability or
by implementing the interface. Registration is explicit; source qualification remains a handoff gate.
Both provider reads and snapshot selection enforce event completion and receipt/ingestion bounds.
Filter receipt/ingestion **before** choosing the highest eligible revision number. Duplicate instants
use normalized timezone-aware keys. Conflicting equal-ranked revisions block. Only then validate
quality/completeness. Future malformed price fields cannot affect a snapshot. Missing minutes stay
missing; quote snapshots and current-date daily/opening outcome references are rejected.

### Missing-bar preparation policy

The following is the agreed policy for Batch E/F implementation; the current runtime does not yet
generate imputed bars. Preserve source observations unchanged and prepare any imputed series
separately for a model that explicitly supports it. For an eligible missing interval, set open,
high, low and close to the preceding eligible observed close and volume to zero. Mark the bar as
imputed and retain the source, original bar identity, interval, policy version and generation time.
The timestamp of preparation is not evidence that the price was available historically.

Use only a preceding bar of the same symbol and source that was available by the applicable
cutoff. Do not fill before the first eligible bar, across sessions or trading dates, or beyond the
event cutoff. Missing provider data does not itself prove that no trade occurred. Record observed
and imputed coverage; never count an imputed bar as an observed provider bar or official outcome.
If a valid preceding close is unavailable, leave the interval missing. Consecutive gaps may use the
last eligible observed close; any additional limit must be configured and verified for the release.

Release-specific preprocessing and acceptance still apply. Task 2 Afternoon currently filters
imputed inputs and handles gaps using its own mask; Task 2 Morning has its own bounded fill. Do not
replace either behavior until parity is tested. Task 3 v9 requires a handoff review before adopting
this policy. Keep prediction readiness blocked where the selected release cannot establish required
coverage or provenance. Implement and test the policy with replay and live cutoff enforcement before
deployment; this document does not enable it.

### Readiness, adapters and retries

The generic `ReleaseRegistry` is empty by default. The live Batch E runtime supplies its four
pinned Task × Round releases for both symbols; each release must match contract, target, raw price basis,
output unit, Python 3.11 runtime, input contract and `prepare`/`predict` adapter. Earlier owner
cutoffs are permitted; later ones yield `BLOCKED: incompatible_contract`. Legacy releases are
incompatible. The registry never searches task artifacts or substitutes an older model/baseline.
An absent slot attempt is not proof of `PENDING_HANDOFF`; the API reports model readiness separately
from whether inference or persistence has been confirmed.

```text
prepare(eligible_snapshot, release_spec) -> opaque prepared_input
predict(prepared_input, round_slot) -> Task2Result or Task3Result
```

Adapters receive only the eligible snapshot and slot metadata. They must not fetch observations
or outcomes independently; enforcing that behavior is part of handoff code review. Task 2 keeps
the owner's Up/Not Up label and optional P(Up); Task 3 requires a positive finite THB value.

Model readiness, input readiness, inference status, persistence status, deadline status and result
availability are separate fields. A missing attempt does not imply a missing model handoff.
Preflight waits for the receipt boundary before freezing a snapshot. Preparation/inference never
start before the round inference start. Pending/blocked inputs and failed attempts remain retryable
until the deadline; they never consume a successful slot. Once a valid snapshot exists,
`RoundRunState` reuses it across retries, including after an adapter failure. A different release
cannot replace that frozen snapshot. A successful local attempt is reused without invoking its
adapter again. The worker retries on its existing five-second ticks, bounded by the round deadline.
Retry state cannot be shared between LIVE and REPLAY.
The real clock is sampled after reads, preparation and inference. Deadline expiry produces
`DEADLINE_MISSED`/`LATE`, with no usable prediction. LIVE rejects supplied clocks and dates.

Before inference, the runner reserves the slot and commits its stable request and attempt IDs to the
outbox. Concurrent workers cannot claim the same slot. If a process stops before it commits the
complete result, the reservation remains unresolved and the worker fails closed instead of running
inference again; operator review is required to clear that ambiguous state. Before any live RPC
write, the runner commits the exact request envelope—including the original
prediction, stable request key, generated timestamp, release, snapshot identity and full audit
evidence—to a SQLite outbox on a verified persistent filesystem. Configure
`CN340_PREDICTION_OUTBOX_PATH` to an existing directory on a dedicated persistent mount. The LIVE
runner rejects missing paths, temporary filesystems, container overlay filesystems, and mounts it
cannot verify. SQLite uses full synchronous commits. On restart, unresolved requests are resent
unchanged and never trigger inference again. An outbox entry is acknowledged only after a matching
RPC response; an uncertain response is reconciled by retrying the same request key.

The RPC reconciles request keys, allocates a same-slot revision, links its predecessor, and stores
the audit and optional result atomically. Migration
013 stores attempts through its RPC and final outcomes through a separate idempotent RPC. `GET /api/rounds` serves slots, attempts, readiness and
capabilities; `/api/predictions` routes explicit `contract_version` or `round` filters to the new
contract while preserving the legacy response otherwise. `/api/capabilities` lists round timing,
calendar and target definitions. Migration 013 was applied to the intended Supabase project on
2026-11-08. Read-only catalog inspection confirmed its columns, 34 constraints, RLS policies,
grants and RPC signatures. A labelled pending probe passed exact retry and was read through the
protected Preview. Remote PostgREST writes as `service_role`, concurrency, and direct role-level
RLS denial are still unverified; see [the verification record](archive/TWO_ROUND_VERIFICATION.md). The RPC
client logs request and response bytes and end-to-end latency, and records `Server-Timing` when the
server returns it. That header is the only current source for database-side duration; no remote
latency measurement is claimed unless a real RPC run supplies it. The current client timeout remains
10 seconds until real network and server timings justify tuning it. Full per-record provenance stays
in the request and durable outbox because the existing contract has no remote manifest store.

### Local execution and rollback

The new runtime is opt-in via `CN340_TWO_ROUND_RUNTIME=1` **only in the persistent prediction
worker**. Vercel/API and dashboard processes must keep the flag unset or `0`; they serve reads and do
not dispatch rounds. The production Vercel project currently has no runtime flag, and no persistent
prediction worker is deployed. The existing protected Preview was created with a deployment-scoped
`CN340_TWO_ROUND_RUNTIME=1` override as a dispatch guard; it is not a worker and does not conform to
the worker-only flag rule. Remove that override only through a separately approved Preview
environment/deployment change before treating Batch D as fully conformant.

With the flag enabled, `run_predict` and the worker dispatch Morning/Afternoon only and reject
legacy horizon selections; they use the round ledger and never discover or substitute legacy
models. Live dispatch requires Supabase credentials and the verified persistent outbox path before
any inference can be presented as live. A generated result is durable before the RPC begins. A
result generated before the exclusive deadline but first confirmed in Supabase at or after that
deadline is retained as late history, not reported as an on-time submission or included in verified
live metrics. Local `REPLAY` never reads or writes the ledger. The CLI defaults to the flag-selected
contract; explicit `--contract legacy` remains available for legacy interpretation. Setting the
flag to `0` in a worker restores its legacy dispatch path; no legacy record is rewritten.

The pinned Batch E registry contains model handoffs, but every slot still gates on its actual input
snapshot. `PARTIAL_FAILURE` means at least one selected slot has an unresolved outbox write; other
slots continue independently. An attempt only counts as on-time when both its generated timestamp
and the database persistence timestamp precede the exclusive round deadline. Late and unresolved
results remain distinguishable in history and do not enter verified-live metrics.

Demonstrate November 9 without credentials, cloud writes or models:

```bash
python3.11 -m src.live_fetcher.operations.predict_once --contract two-round --dry-run \
  --origin-date 2026-11-09 --as-of 2026-11-09T09:22:00+07:00
python3.11 -m pytest tests/test_two_round_runtime.py -q
```

The first command reports eight slots, eight pending handoffs, and zero prediction values.
Supplied timestamps are offline `REPLAY`; they cannot establish historical live availability.

## Legacy intraday / next-day contract

The rest of this document describes the retained legacy storage, fallback and evaluation policy.
It does not apply to `cn340-two-round-v1`.

## Output identity

Each immutable model output revision is identified by the source-aware M4 key:

```text
source + task + prediction_horizon + symbol + origin_trade_date + revision_no
```

`target_trade_date` is derived from the SET calendar and horizon. For each target session, the
8-slot grid comprises four same-day `intraday` slots and four `next_day` slots whose origin is
the preceding SET session.

The read-only `/api/predictions` endpoint keeps `?date=` as a target-date filter and accepts
`?origin_date=` and `?source=` for the feature-session date and input source. The dashboard uses
`origin_date` because its date picker also selects the candle/input date. Latest-revision grouping
uses source, task, horizon, symbol, origin date, and target date; one input source cannot replace
another source's row. That latest-revision presentation is for browsing; performance metrics use
the canonical on-time recorded output rule below. Without a source filter, it includes both Oanor
and manual MT5 ledger rows.
Without a source filter, its slot manifest covers only scheduled Oanor slots, so unscheduled MT5
rows do not inflate the expected count. Filtering with `source=mt5_manual` returns an observation
manifest labeled as unscheduled; absent manual rows remain `UNKNOWN`. The manifest covers the
currently observed target-date window from the runner; an older selected date without a matching
manifest remains `UNKNOWN`. A manifest older than three minutes is displayed as `STALE`.

`prediction_horizon` is one of:

- `intraday`: predicts the target trading day's close, using same-day data
- `next_day`: predicts the next SET trading day's close, using the previous completed session

The scheduler uses the reviewed SET trading calendar and the canonical live policy in
`src/live_fetcher/prediction/prediction_schedule.py`. A Friday `next_day` run targets Monday; weekends and
holidays do not create duplicate target dates. Each target trade date reserves 8 logical slots
for the current scope (2 symbols × 2 tasks × 2 horizons). If a frozen artifact or its
feature snapshot is unavailable, the approved operational fallback writes a
`PREDICTED_DEGRADED` row using the latest valid output or an explicitly labelled bootstrap
value. If even that fallback cannot produce a valid value (for example, Task 3 has no current
price and no prior prediction), record the slot as `BLOCKED` with null output fields and a
failed audit; never invent a numeric anchor.

## Timing

Schedule in `Asia/Bangkok`; timestamp columns use PostgreSQL `timestamptz`.
The two horizons are separate jobs, never one batch at 15:55:

| Horizon | Task 2 | Task 3 | Deadline |
|---|---|---|---|
| `intraday` | 15:55, cutoff no later than 15:50 | 15:59, cutoff 15:59 | Same day 16:00 exclusive |
| `next_day` | 17:00, cutoff 16:00 | 17:00, cutoff 15:59 for frozen v5.3 B0 | Target trading day 09:30 exclusive |

These are scheduler start times, not proof that a model input is complete. The
intended delivery guarantee is successful persistence before the deadline.
The current REST implementation records `issued_at` immediately after scoring,
before the insert request; it cannot prove the database commit time. Confirm
delivery separately from the database-created timestamp and scheduler logs.
The read API exposes `persisted_before_deadline`, calculated from `created_at`
and `deadline_at`, so a late database commit is not presented as on-time.
`scheduled_at` is only the planned run time. Each row's `feature_cutoff_at` is
the maximum input time allowed for that job, not evidence that an observation
exists exactly then. The snapshot hash and audit reason expose fallback to
older data. Retries and fallback must not read data received after that cutoff.
An output at or after its deadline is stored as `LATE` and is not counted as
on-time. Reusing an intraday model is allowed only when its target definition
and input protocol match the next-day horizon.

Each later clock response includes a read-only `slot_manifest` for affected target dates and its
`slot_manifest_observed_at` timestamp. `PRESENT` means a storage read observed the persisted
identity; an attempted write without a visible row and a failed storage read remain `UNKNOWN`.
For scheduled Oanor slots, other absent slots are `PENDING` until their exclusive deadline and
`MISSED` afterward. Manual recovery has no autonomous slot schedule; absent MT5 slots remain
`UNKNOWN`. A dry run marks generated rows `SIMULATED`. The manifest does not insert rows for
absent slots. `MISSED` means no stored row was observed; it does not prove whether the scheduler
ran, and no later clock invocation means no new telemetry.

Frozen-release timing is more specific than the common schedule:

- Task 2's frozen same-day 30-minute release requires the bar covering `15:30–16:00`.
  A 15:55 call cannot have that completed bar; any successfully scored shortened
  input is marked `PREDICTED_DEGRADED` and excluded from strict metrics. The
  next-session release is a distinct artifact and may use data through 16:00.
- Task 3 v5.2 same-day requires a complete 1-minute bar and actual scoring
  within 15:59–16:00. The v5.3 next-day B0 baseline accepts only a pre-16:00
  `asof`, at the frozen `15:59` cutoff. It may be invoked at 17:00 only from a
  saved, verified pre-cutoff bar; generation time must not be substituted for
  feature time. The current Oanor `/v1/quote` snapshots do not prove a complete
  1-minute OHLC bar, so they use a labelled operational last-price fallback.
  Never assert `last_bar_complete=true` for a quote snapshot.

## Prediction row

`public.predictions` stores one immutable row per revision:

| Field | Meaning |
|---|---|
| `prediction_id` | UUID for this immutable output |
| `symbol` | `ADVANC` or `KBANK` |
| `task` | `task2` or `task3` for new runtime rows; retained historical Task 1 rows may still be read |
| `source` | Input data source identifier |
| `target_trade_date` | Trading date being predicted |
| `prediction_horizon` | `intraday` or `next_day` |
| `revision_no` | Starts at 0; later inputs create a new row |
| `issued_at` | Result-ready time sampled before REST insertion; not proof of commit time |
| `scheduled_at` | Planned execution time |
| `deadline_at` | Exclusive delivery deadline |
| `feature_cutoff_at` | Latest input timestamp allowed by the task protocol |
| `model_version` | Model and preprocessing identity |
| `prediction_source` | New rows: `peer_model`, `baseline`, or `fallback`; legacy rows may be `legacy_unknown` |
| `input_quality` | `healthy`, `degraded`, `invalid`, or `unknown` |
| `input_quality_details` | Structured provenance and quality facts for the input |
| `input_interval` | `1m`, `5m`, `10m`, or `30m` |
| `prediction_label` | Classification output |
| `prediction_value` | Regression output |
| `prediction_probability` | Classification probability; null for regression |
| `status` | `PREDICTED`, `PREDICTED_DEGRADED`, `FAILED`, `BLOCKED`, or `LATE` |
| `input_snapshot_id` | Immutable input identity |
| `supersedes_prediction_id` | Previous revision, if any |
| `error_message` | Sanitized failure detail |

`input_quality_details.execution_mode` and `run_id` identify the execution (`LIVE`,
`REPLAY`, or `MANUAL_RECOVERY`) and runner invocation. Replay dry-runs are not persisted to the
prediction ledger, so the dashboard does not show replay output rows. `REAL_MODEL` is a display
label for `prediction_source=peer_model`; it does not certify a production deployment. The
separate `real_model_accuracy_eligible` API field uses the runner's strict existing eligibility
predicate.

Task 2 classification stores `P(Up)`. Task 3 leaves the probability null and stores its numeric prediction in
`prediction_value`.

## Quality and fallback

`PREDICTED` means the input passed the task's quality checks. `PREDICTED_DEGRADED`
means either a real model used a declared degraded input or an operational
last-good/bootstrap fallback produced the output. The audit's `fallback_used`
and `model_version` distinguish these cases. Baseline/fallback results must be
evaluated separately from strict model results.
`FAILED` means no prediction was produced. `BLOCKED` means a due slot is recorded but neither
the peer model nor an approved fallback could produce a valid output; its audit has
`quality_status=FAILED` and it is excluded from accuracy. It is also used for invalid or unsafe
inputs such as a future timestamp, invalid schema, or model-contract mismatch. `LATE` means an
output was persisted after its deadline.

Fallback may use the latest valid prior value. It must never bypass a hard future-data or
schema-safety check.

## Live observation and candle quality

Oanor's configured `/v1/quote` endpoint returns timestamped quote snapshots; the client has no
historical-minute/backfill method. The collector therefore retries transient network, 429, and
5xx failures a bounded number of times (respecting numeric `Retry-After` only up to the configured
delay cap); it cannot recover a missed past observation from that endpoint. The following poll is
not a backfill.

The configured candle tables (5m, 10m, 30m) are polling-derived OHLC approximations. The collector
never inserts a synthetic observation or forward-fills OHLC/volume. It builds a closed candle from
available price samples and persists quality metadata:

- `healthy`: all expected minute samples are present and usable volume deltas exist; still a
  polling approximation, not official exchange OHLCV.
- `degraded`: at most one expected sample is missing and coverage is at least 0.80, or the price
  grid is complete but volume cannot be assigned reliably. OHLC extrema represent observed
  samples only; `volume` is null if the source delta spans a gap.
- `invalid`: the missing-sample count exceeds the configured maximum or coverage is below its
  configured minimum. The row remains visible for diagnostics but must not enter a real-model
  feature set.

Defaults are configurable with `CANDLE_MAX_MISSING_OBSERVATIONS=1` and
`CANDLE_MIN_COVERAGE_RATIO=0.8`. A later complete bucket is evaluated independently and can return
to `healthy`; an earlier gap does not poison the entire session. `is_imputed` remains false and
`imputation_method` null. If an input requires contiguous bars, the model adapter fails closed and
the runner records an audited fallback instead of accepting the degraded candle silently.

The `health` and `/api/candles` responses expose coverage, counts, gaps, and flags; charts dim
non-healthy bars and expose per-bar quality in their accessible tooltip. Missing manifests are
shown as `UNKNOWN`; a manifest older than three minutes is shown as `STALE`. `MISSED` still means
only that the observed storage snapshot found no row after its deadline; it does not prove the
scheduler ran. The Supabase migration adding candle quality columns must be applied before
deploying this code.

## Audit and outcomes

`public.prediction_audit` holds operational details keyed by `prediction_id`: quality status,
fallback reason, attempt count, latency, deadline result, feature schema version, and a
sanitized error message.

`public.daily_outcomes` stores the later observed close and derived task labels with a
`source` value. Its identity is `symbol + trade_date + source`, so another source can be
recorded without overwriting an earlier outcome. Outcomes are joined to predictions by
`symbol + trade_date`; prediction rows are not updated when an outcome arrives.

Metrics must be reported separately for all outputs, `PREDICTED`, and
`PREDICTED_DEGRADED` rows.

Each run also records `execution_mode` and `run_id` inside
`input_quality_details` and on its returned slot-manifest entries. Modes are
`LIVE` for the scheduled Oanor path, `REPLAY` for local dry runs, and
`MANUAL_RECOVERY` for persisted predictions using staged manual MT5 bars. The
M6 logical slot identity, schedule and deadline remain authoritative in every
mode. A replay or manual-recovery output is never part of `REAL_MODEL` accuracy.
That population requires `execution_mode=LIVE`, `prediction_source=peer_model`,
`status=PREDICTED`, `input_quality=healthy`, and an audit with
`quality_status=PASS`, `fallback_used=false`, and `deadline_met=true`.

Provider quota and entitlement failures are non-retryable within the current
invocation; transient network, 429 and 5xx failures use the bounded client
retry policy. A body that cannot be decoded as JSON is treated as a transient
transport/response failure and receives that same bounded retry; valid JSON
with an invalid provider schema is recorded as a malformed response without
retry. Prediction/database write failures are reported with an
uncertain slot state when the client cannot prove whether a timed-out write
committed. A later invocation reconciles that slot through the M6 identity and
repairs a missing audit when the prediction row exists. A recovered audit is
always `DEGRADED`, since the original audit and delivery-time result cannot be
established, and it cannot qualify for `REAL_MODEL` accuracy. An unknown write
outcome must not be reported as a confirmed prediction or as a missed slot.

An existing prediction row, including a `BLOCKED` row, is left unchanged on an
ordinary retry. Re-evaluation requires `revise=True` through the Python API;
the current CLI does not expose that option. Do not assume a scheduled retry
will automatically recover a previously persisted blocked row.

`issued_at` records result-ready time, not database commit time. The current
Data API write path cannot prove commit before a delivery deadline; do not
claim on-time database delivery from `issued_at` alone.

## Dashboard evaluation contract

The live metrics dashboard evaluates canonical recorded outputs against their joined actuals. It
uses all-time cumulative history by default; rolling windows and explicit custom date ranges are
optional views. It never combines scores across tasks, symbols, or prediction horizons.

### Canonical output and deadline evidence

The evaluation slot is `source + task + prediction_horizon + symbol + origin_trade_date`.
`target_trade_date` must agree with the SET calendar and horizon, and `deadline_at` must match the
deadline from the authoritative schedule for that slot. `model_version` and `revision_no` are not
slot identity. Resolve the slot's original recorded deliverable before applying model, method,
quality, or dashboard-scope filters, so a later revision cannot revive or replace an excluded
result.

An output is a deadline candidate only when it contains a structurally valid task prediction and
both `issued_at` and `created_at` must be earlier than the authoritative schedule deadline, and the
stored timezone-aware `feature_cutoff_at` must be no later than both `issued_at` and the allowed
schedule cutoff. An earlier recorded cutoff remains valid; equality with the allowed cutoff is not required.
Missing or contradictory cutoff evidence makes the slot unknown. The deadline is exclusive. First,
discard a row with a trustworthy `created_at` at or after the authoritative schedule deadline as a
retrospective correction; it cannot alter the original slot even if its issuance time is backdated
or its other fields conflict. This late-row check uses the schedule deadline, not the row's stored
`deadline_at`.
`FAILED` and `BLOCKED` rows with no output are attempts, not delivered predictions, and do not
occupy the slot; a later genuine output may qualify if it meets the deadline evidence. Among
qualifying output rows, choose deterministically by earliest `created_at`, then `issued_at`,
`revision_no`, and `prediction_id`. Apply model, method, quality, audit, and dashboard-scope
eligibility only after this choice. A later correction never replaces the first qualifying
recorded output, even if the correction has a healthier quality state or a preferred model
version. If a potentially original output has missing creation evidence, a stored deadline that
conflicts with the authoritative schedule, or timestamps that cannot be consistently ordered,
mark the slot unknown and exclude it instead of silently dropping the ambiguous row and selecting a
later one.
Likewise, do not skip a canonical output with unknown provenance or an unrecoverable/missing audit
to select a later, healthier revision; select first, then exclude the slot.

These timestamps provide operational persistence evidence only. `issued_at` is sampled before the
REST insert, and `created_at` is a server-side row timestamp, not independently verified transaction
commit or user-delivery evidence. No release-event ledger is available. Therefore a row passing
both timestamp checks against the authoritative schedule deadline is an **on-time recorded
output**, not verified user delivery; the dashboard must disclose that limitation and must not
label delivery as verified `LIVE`. Missing or contradictory identity, scheduled deadline, audit,
or provenance evidence is unknown and excluded from scored live performance. Legacy rows with
unknown provenance are never verified `LIVE`.

### Population and inclusion switches

The default peer-model population requires an unambiguous `prediction_source=peer_model`,
`execution_mode=LIVE`, a valid output, an allowed status, and a consistent audit. Unknown or
contradictory provenance, unknown execution mode, `REPLAY`, `MANUAL_RECOVERY`, invalid or unknown
input quality, `FAILED`, `BLOCKED`, `LATE`, or missing/invalid outputs are excluded regardless of
the inclusion switches. `model_version` identifies a method for grouping and comparison, not a
replacement for the slot key.

The healthy peer population retains the existing strict runner requirements:
`status=PREDICTED`, `input_quality=healthy`, audit `quality_status=PASS`,
`fallback_used=false`, and `deadline_met=true`, as well as live execution, peer source, valid
output, consistent provenance, and the on-time record evidence above. Dashboard inclusion switches
do not relax the runner's strict `real_model_accuracy_eligible` predicate.

Expected audit/status combinations are: healthy peer = `PREDICTED` / `PASS` / no fallback;
degraded peer = `PREDICTED_DEGRADED` / `DEGRADED` / no fallback; healthy or degraded fallback =
`PREDICTED_DEGRADED` / `DEGRADED` / fallback used. Input quality still distinguishes healthy from
degraded fallback. A recovered audit marked `fallback_reason=audit_recovered_after_partial_write`
does not establish original provenance or delivery and is excluded even when both switches are on.

`include_degraded` and `include_fallback` are independent and default to off. Their peer/fallback
truth table is:

| Output class | include_degraded=off, include_fallback=off | include_degraded=on, include_fallback=off | include_degraded=off, include_fallback=on | include_degraded=on, include_fallback=on |
|---|---:|---:|---:|---:|
| Healthy peer model | Include | Include | Include | Include |
| Degraded peer model | Exclude | Include | Exclude | Include |
| Healthy fallback | Exclude | Exclude | Include | Include |
| Degraded fallback | Exclude | Exclude | Exclude | Include |

Fallback classification uses explicit, consistent `fallback_used`/source evidence; an audit status
of `DEGRADED` alone does not make a peer model a fallback or make its input quality degraded. A
healthy fallback can have a `DEGRADED` audit because fallback was used; derive input quality from
the recorded quality field and validate that the audit is consistent with the row. The switches do
not override invalid or unknown quality/provenance. Fallback scores use the actual target just like
other outputs.
Baselines are reported in their own population and are not genuine ML models; an explicitly chosen
system scope may include named baselines, with that scope labeled. Baselines and fallbacks must
remain distinguishable.

### Targets and metrics

Targets retain the approved task definitions and are derived from official raw SET closes:

- **Task 2:** `Up` iff today's raw close is greater than the previous SET trading day's raw close;
  otherwise `Not Up`. A missing previous close is unscoreable. The positive class and stored
  probability are `Up` and `P(Up)`.
- **Task 3:** predict the official raw close in THB for the target trade date, for either horizon.
  Score every eligible method, including fallback, against that actual target.

Classification uses the stored frozen prediction label; it does not change probability thresholds.
Report accuracy (`correct / N`), per-class support and confusion counts, recall
(`TP / (TP + FN)`) and F1 (`2TP / (2TP + FP + FN)`) for each class, `F1-Up` for Task 2, and
Macro-F1 (the mean of required class F1 scores). Balanced Accuracy is the
mean recall of both required classes. With no scored rows, metrics are null. A zero-denominator
class F1 is null; Macro-F1 is null if any required class F1 is undefined. Balanced Accuracy is null
when a required true class has no support. Always show class supports and confusion counts so
undefined metrics remain visible.

Regression reports `MAE = mean(abs(prediction - actual))` and
`RMSE = sqrt(mean((prediction - actual)^2))` in THB, with their scored sample counts. Out-of-sample
R-squared versus B0 is `1 - SSE_model / SSE_B0`; negative values are valid. It is null when the
matched B0 SSE denominator is zero or the matching verified B0 cutoff anchor is unavailable. The
existing snapshot hash alone cannot reconstruct that anchor; do not fabricate a previous-close B0.
For retrospective dashboard comparisons, an append-only `RECONSTRUCTED_RETROSPECTIVE` baseline evidence
record may supply an anchor only to the separately labeled Local-First review dashboard, under the
session-time reconstruction rules in the [Local-First Prediction Final Spec](archive/LOCAL_FIRST_PREDICTION_FINAL_SPEC.md).
The reconstructed row is labeled `RECONSTRUCTED_RETROSPECTIVE`, retains its real source receipt time,
and never upgrades the prediction to contemporaneously verified evidence. It does not replace a
missing recorded B0 cutoff anchor in the research/test metric above. Dashboard comparisons still
require the same symbol, horizon, target date, round, baseline definition/version, and actual revision.
Captured and retrospective evidence remain distinguishable in paired N and source detail; an
unavailable anchor remains excluded from the paired denominator with its reason shown.
Candidate comparisons use the intersection of target dates after canonicalization, and disclose the
matched sample count. Do not pool numeric metrics across tasks, symbols, or horizons. Counts and
time series use the same eligible population as their displayed metrics.

### Coverage, completeness, and trend counts

Coverage describes observed records, not every slot the scheduler might have attempted. A target is
closed only after its SET trade date is earlier than the Bangkok as-of date; a current-day close
remains pending. Actual
coverage is closed recorded slots with a valid task actual divided by all closed recorded slots.
Evaluation coverage is scored outputs divided by closed recorded slots with a valid task actual.
Display these counts and denominators. The historical expected-delivery denominator is unknown
without an activation/schedule history; never estimate it from the current eight-slot schedule.
Incomplete pagination, reads, or actual joins mark the result incomplete and non-definitive rather
than presenting a partial total as final.

Show the four disjoint peer/fallback by healthy/degraded cells separately:
`peer healthy`, `peer degraded`, `fallback healthy`, and `fallback degraded`. Fallback and degraded
marginals overlap and must be labeled as overlapping, not added as disjoint totals. Preserve
existing `days` and `groups` response fields for compatibility while adding any new dashboard
views.

The metrics response reports prefix-cumulative daily series, not averages of daily metrics.
Model/method comparisons use pairwise intersections of canonical target dates within the same task,
symbol, and horizon; a pair with no shared dates is explicitly unavailable. `page` and `page_size`
bound the stable `detail_pagination.rows` ledger view (page size 1–500); the aggregate groups and
series always use the complete canonical population, independent of the selected detail page.
Each group also carries all `scored_samples` for actual-versus-prediction charts; its sample count
and final cumulative-series count equal the group `n`. Regression sample error is signed
prediction minus actual; classification error is 0 for a correct label and 1 otherwise. Detail
rows expose only selected timing, quality, execution-mode, and audit-status evidence, not the raw
prediction or audit record. `detail_scored_total` must equal the sum of group sample counts. Diagnostic cell counts describe
valid canonical outputs with valid actuals before the two inclusion switches; `scored_counts`
describes the selected scored population. Fallback/degraded diagnostic marginals overlap. Raw
unresolved identity counts cover the complete fetched prediction history and are outside the
closed-slot denominator; they signal a coverage-identity limitation, not additional expected
slots. `delivery_verified` is always false because the system has no independent release-event
ledger. Task 3 OOSR2 remains null with reason `matching_b0_anchor_unavailable` unless matching
persisted B0 evidence is available; do not infer that anchor from a close snapshot hash.
Filter options for models, sources, and methods come from canonical on-time outputs in the fetched
history before the current dashboard filters are applied.

## Scope boundary

This contract intentionally does not make the current feed satisfy any task's model input
requirements. Task adapters must validate their own feature schema and cutoff rules before
writing a prediction row.

## Merged bar history source `yahoo_with_mt5_history` (2026-12-11)

The Pi MT5 demo account expired, and Yahoo serves only about 30 days of 1-minute
history, while the pinned models need 60–120 calendar days. All eight slots in
`configs/prediction_sources.json` therefore use `yahoo_with_mt5_history`:

- One source per symbol and trade date. A day with Pi MT5 regular-session bars
  uses MT5 only; every other day uses Yahoo (`yahoo_chart_1m`) only.
- Every record keeps its real `source`; the snapshot admits only these two member
  sources for the merged requirement (`market_data/source_merge.py`).
- Overlapping MT5 import datasets are reduced to the latest received revision per
  symbol and bar before the day choice.
- Model owners must be told that Task 3 volume ratios span both sources until the
  20-day window holds only Yahoo days.
- Task 3 daily history uses `merged_1m_derived` (`merged_1m_derived_ohlcv`). MT5 days
  keep the exact Pi D1 crosscheck, a D1 mismatch is excluded, and an MT5 day with no
  stored D1 row is aggregated and labelled `mt5-1m-derived-no-d1`. Yahoo days aggregate
  regular-session bars (`yahoo-1m-derived`). Measured differences are in
  [YAHOO_MT5_OVERLAP_REPORT_2026_12_11.md](YAHOO_MT5_OVERLAP_REPORT_2026_12_11.md).
