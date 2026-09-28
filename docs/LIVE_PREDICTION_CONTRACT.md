# Live Prediction Contract

This document defines the storage contract for daily intraday and next-day prediction outputs.
It does not select a model, change a feature protocol, or apply a Supabase migration.

## Output identity

Each model output is identified by:

```text
symbol + task + target_trade_date + prediction_horizon + revision_no
```

`prediction_horizon` is one of:

- `intraday`: predicts the target trading day's close, using same-day data
- `next_day`: predicts the next SET trading day's close, using the previous completed session

The scheduler must use the SET trading calendar. A Friday `next_day` run targets Monday;
weekends and holidays do not create duplicate target dates. Each target trade date reserves 12
slots for the current scope (2 symbols × 3 tasks × 2 horizons). If a frozen artifact or its
feature snapshot is unavailable, the approved operational fallback writes a
`PREDICTED_DEGRADED` row using the latest valid output or an explicitly labelled bootstrap
value. `BLOCKED` remains reserved for a hard safety violation (future data, invalid schema, or
an impossible numeric anchor).

## Timing

Schedule in `Asia/Bangkok`; timestamp columns use PostgreSQL `timestamptz`.
The two horizons are separate jobs, never one batch at 15:55:

| Horizon | Task 1 | Task 2 | Task 3 | Deadline |
|---|---|---|---|---|
| `intraday` | 15:46, cutoff 15:45 | 15:55, cutoff no later than 15:50 | 15:59, cutoff 15:59 | Same day 16:00 exclusive |
| `next_day` | 17:00, cutoff 15:45 | 17:00, cutoff 16:00 | 17:00, cutoff 16:40; frozen v5.3 cannot consume this | Target trading day 09:30 exclusive |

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

Frozen-release timing is more specific than the common schedule:

- Task 1 intraday uses its original `15:45` cutoff. Task 1 has no frozen next-day artifact;
  those slots use the approved degraded fallback until a compatible release is supplied.
- Task 1's pooled feature profile requires current 1-minute context for
  `ADVANC`, `KBANK`, `BBL`, `KTB`, `SCB`, `TRUE`, and `TTB`; only ADVANC and KBANK
  produce prediction rows.
- Task 2's frozen same-day 30-minute release requires the bar covering `15:30–16:00`.
  A 15:55 call cannot have that completed bar; any successfully scored shortened
  input is marked `PREDICTED_DEGRADED` and excluded from strict metrics. The
  next-session release is a distinct artifact and may use data through 16:00.
- Task 3 v5.2 same-day requires a complete 1-minute bar and actual scoring
  within 15:59–16:00. The v5.3 next-day B0 baseline accepts only a pre-16:00
  `asof`; it cannot represent the requested 17:00 close-informed job. That
  post-close slot uses a labelled operational fallback, not v5.3.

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
| `input_interval` | `1m`, `5m`, `10m`, or `30m` |
| `prediction_label` | Classification output |
| `prediction_value` | Regression output |
| `prediction_probability` | Classification probability; null for regression |
| `status` | `PREDICTED`, `PREDICTED_DEGRADED`, `FAILED`, `BLOCKED`, or `LATE` |
| `input_snapshot_id` | Immutable input identity |
| `supersedes_prediction_id` | Previous revision, if any |
| `error_message` | Sanitized failure detail |

Classification probability semantics are task-specific: Task 1 stores `P(Odd)` and Task 2
stores `P(Up)`. Task 3 leaves the probability null and stores its numeric prediction in
`prediction_value`.

## Quality and fallback

`PREDICTED` means the input passed the task's quality checks. `PREDICTED_DEGRADED`
means either a real model used a declared degraded input or an operational
last-good/bootstrap fallback produced the output. The audit's `fallback_used`
and `model_version` distinguish these cases. Baseline/fallback results must be
evaluated separately from strict model results.
`FAILED` means no prediction was produced. `BLOCKED` is reserved for an invalid or unsafe
input, such as a future timestamp, invalid schema, or model-contract mismatch. `LATE` means
an output was persisted after its deadline.

Fallback may use the latest valid prior value. It must never bypass a hard future-data or
schema-safety check.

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

## Scope boundary

This contract intentionally does not make the current feed satisfy any task's model input
requirements. Task adapters must validate their own feature schema and cutoff rules before
writing a prediction row.
