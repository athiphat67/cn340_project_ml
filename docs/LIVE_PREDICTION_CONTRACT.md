# Live Prediction Contract

This document defines the storage contract for daily intraday and next-day prediction outputs.
It does not select a model, change a feature protocol, or apply a Supabase migration.

## Output identity

Each immutable model output revision is identified by the source-aware M4 key:

```text
source + task + prediction_horizon + symbol + origin_trade_date + revision_no
```

`target_trade_date` is derived from the SET calendar and horizon. For each target session, the
12-slot grid comprises six same-day `intraday` slots and six `next_day` slots whose origin is
the preceding SET session.

The read-only `/api/predictions` endpoint keeps `?date=` as a target-date filter and accepts
`?origin_date=` and `?source=` for the feature-session date and input source. The dashboard uses
`origin_date` because its date picker also selects the candle/input date. Latest-revision grouping
uses source, task, horizon, symbol, origin date, and target date; one input source cannot replace
another source's row. Without a source filter, it includes both Oanor and manual MT5 ledger rows.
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
holidays do not create duplicate target dates. Each target trade date reserves 12 logical slots
for the current scope (2 symbols × 3 tasks × 2 horizons). If a frozen artifact or its
feature snapshot is unavailable, the approved operational fallback writes a
`PREDICTED_DEGRADED` row using the latest valid output or an explicitly labelled bootstrap
value. If even that fallback cannot produce a valid value (for example, Task 3 has no current
price and no prior prediction), record the slot as `BLOCKED` with null output fields and a
failed audit; never invent a numeric anchor.

## Timing

Schedule in `Asia/Bangkok`; timestamp columns use PostgreSQL `timestamptz`.
The two horizons are separate jobs, never one batch at 15:55:

| Horizon | Task 1 | Task 2 | Task 3 | Deadline |
|---|---|---|---|---|
| `intraday` | 15:46, cutoff 15:45 | 15:55, cutoff no later than 15:50 | 15:59, cutoff 15:59 | Same day 16:00 exclusive |
| `next_day` | 17:00, cutoff 15:45 | 17:00, cutoff 16:00 | 17:00, cutoff 15:59 for frozen v5.3 B0 | Target trading day 09:30 exclusive |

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

- Task 1 intraday uses its original `15:45` cutoff. Peer branch `origin/task/1-Plan@55e8ef0`
  contains `task1-preopen-v2-best-per-symbol` for a target session after the feature session,
  with cutoff `15:45`. The live tree does not yet contain its snapshot builder/bundle input; the
  slot must use an audited fallback until seven-symbol, history-complete feature snapshots are
  available. Do not relabel the same-day model as next-day.
- Task 1's pooled feature profile requires current 1-minute context for
  `ADVANC`, `KBANK`, `BBL`, `KTB`, `SCB`, `TRUE`, and `TTB`; only ADVANC and KBANK
  produce prediction rows.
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
| `task` | `task1`, `task2`, or `task3` |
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

Classification probability semantics are task-specific: Task 1 stores `P(Odd)` and Task 2
stores `P(Up)`. Task 3 leaves the probability null and stores its numeric prediction in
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

## Scope boundary

This contract intentionally does not make the current feed satisfy any task's model input
requirements. Task adapters must validate their own feature schema and cutoff rules before
writing a prediction row.
