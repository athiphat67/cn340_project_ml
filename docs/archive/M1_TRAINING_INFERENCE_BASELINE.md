# M1 Training–Inference Baseline

Final development acceptance: **PASS**; see [Final handoff and runbook](M1_M2_FINAL_HANDOFF.md).
The repository-only persisted-input replay passed all eight slots after a
local PostgreSQL restart. Live on-time verification remains pending.

Verified 2026-11-09 for the Pi MT5 local prediction path. This records the
current data and adapter boundary; it does not approve a production rollout.

## Reference preprocessing

The read-only reference is `../CN340_stock_data_validate`, release
`master-1m-20261106`. MT5 timestamps are Bangkok bar-open labels and each M1
bar ends one minute later. The reference session grid is 10:00–12:30 and
14:30–16:30 before 2024-03-25, then 14:00–16:30. It fills a missing session
minute from the previous observed close, sets OHLC to that close and volume
and tick volume to zero, and marks the row with its origin. It can seed from
earlier session/trading-date observations and retains a spread proxy.

Model input policy remains release-specific. Task 2 Morning removes synthetic
rows and applies its handoff's bounded gap handling. Task 2 Afternoon excludes
synthetic rows and uses its existing observed-minute mask. Task 3 v9 now gets
the flagged session-grid fills used by its Pi M1 training master. The original
observations remain available separately in each adapter frame.

## Pi parity evidence

Read-only comparison of the October/November Pi batch and reference master for
2026-11-02 through 2026-11-05:

| Symbol | Reference rows | Filled | Observed OHLCV matches |
|---|---:|---:|---:|
| ADVANC | 1,200 | 54 | 1,146 / 1,146 |
| KBANK | 1,200 | 43 | 1,157 / 1,157 |
| BBL | 1,200 | 76 | 1,124 / 1,124 |
| KTB | 1,200 | 11 | 1,189 / 1,189 |
| SCB | 1,200 | 55 | 1,145 / 1,145 |
| TTB | 1,200 | 0 | 1,200 / 1,200 |
| KKP | 1,200 | 50 | 1,150 / 1,150 |
| TISCO | 1,200 | 169 | 1,031 / 1,031 |

Total observed parity is 9,142 / 9,142 rows within 0.00001 for OHLCV. There
are 458 explicitly imputed rows. One session-ending TISCO minute is imputed;
it is therefore visible as a quality warning and cannot satisfy the live
freshness gate that requires an observed final bar.

## Adapter and routing checks

- Task 3 M1 requirements retain auction/closing-label rows for its peer and
  closing features. Each release's declared session list filters rows at the
  snapshot boundary, so Task 2 continues to receive its own session set.
- The local Pi refresh now replaces M1 and D1 observations together, keeping
  the cross-check tied to the same fetch.
- Task 3 derived daily OHLCV remains admitted only when it exactly matches Pi
  D1. It is degraded demo-source data, not official SET data.
- Task 3 v9 bundled examples: 4 live runs match training features and
  predictions. Task 2 afternoon verifier passes synthetic golden and
  future-poison cases.
- Targeted regression set at M1 close: 77 passed across missing bars, Batch E adapters,
  local fallback, MT5 import, prediction contract and adapter tests.

## Readiness limits

The dated [10 November repair](PREDICTION_INCIDENT_2026_11_10.md) supersedes the
local-preview exact-terminal-minute gate described below. Model-specific training
gap handling remains authoritative; official canonical timing is unchanged.

The original M1 audit found that imported receipt timestamps could not prove
availability by the historical cutoff. It also found that Task 2 Morning
abstained and the unwrapped Supabase provider lacked locally derived Pi daily
references. M2 now has an explicit event-time replay with actual late receipts,
builds Pi-derived daily references from M1 and same-fetch Pi D1, and the pinned
dataset replay reaches all eight adapters; see the M2 baseline below. Historical
imports still cannot prove on-time historical availability, and replay status
must not be treated as live eligibility.

Operational preflight now checks the exact expected last observed M1 bar for
every preview, not only timed runs. Stale history remains useful for offline
parity checks but cannot be reported as fresh model readiness.

No production migration or canonical prediction/outcome write was performed.

## M2 verified baseline — 2026-11-09

The local Wine/Windows-Python bridge remains the working Pi path. It is the
same verified MT5 terminal path used by the earlier successful probes; the
prediction runner uses `mt5_snapshot_bridge.py` because it returns paired M1
and Pi D1 batches for cross-checking. The native probe was not a separate
historical source. A fresh post-close fetch returned 32,000 M1 rows for all
eight symbols and Pi D1 rows for ADVANC/KBANK. The next-day November 10 morning
preview passed freshness and all four Task 2/3 adapters. It was a preview
after-hours, not an on-time prediction.

The existing pinned Supabase dataset was read back with stable complete-page
evidence (no import or schema write in this run). The selected November 6
dataset contains 161,476 M1 rows across 66 reviewed trading dates, August 3–
November 6. Per-symbol observed/fill counts were:

| Symbol | Observed | Previous-close fills | Total |
|---|---:|---:|---:|
| ADVANC | 19,784 | 458 | 20,242 |
| KBANK | 19,200 | 1,014 | 20,214 |
| BBL | 17,977 | 1,225 | 20,202 |
| KTB | 20,066 | 175 | 20,241 |
| SCB | 19,487 | 750 | 20,237 |
| TTB | 20,141 | 18 | 20,159 |
| KKP | 19,138 | 975 | 20,113 |
| TISCO | 17,005 | 3,063 | 20,068 |

Every symbol has 66 observed trading dates and at least the required 21-date
model window. Task 3's declared 120 calendar days is a maximum read window;
the pinned export starts August 3, so it does not cover the full 120 calendar
days for a November 6 replay. The locked adapter's 21-date minimum is met.

The November 6 retrospective dry-run exercised all eight slots from stored
readback through snapshot and existing adapters: 8/8 inference, isolated
outbox serialization and reopen 8/8. Late historical import receipts were
admitted only in `HISTORICAL_REPLAY`; event cutoffs remained fixed. Regression
coverage verifies that a later receipt can be used for event-time replay,
while an event after the cutoff remains excluded. The November 10 post-close
preview passed all four morning slots from a fresh live Pi M1/D1 fetch. These
results are not marked live-eligible because neither run occurred inside its
actual receipt window.

Task 3 morning selected its locked `ols_atc` fallback because the primary
`fut_post` input was unavailable. XD/dividend coverage is unverified, and the
next-day preview lacked same-day ^N225/^HSI opens at preview time. These are
degraded-input warnings, not silently substituted Pi data. Task 2 Afternoon
uses persisted Yahoo daily inputs whose parity to its training FRED/Cboe
sources remains unverified. The exact pre-cutoff observed M1 row is checked
independently of later auction rows; the Task 3 prior-close gate accepts the
required 16:30 row even when a later auction label is also present.

## M2 Yahoo external refresh and adapter baseline — 2026-11-10

Fetched all seven required Yahoo daily series with the existing
`scripts/import_yahoo_external_daily.py` path. The immutable local manifest is
`data/raw/yahoo_external_daily/20261109T181325821225Z/manifest.json` (SHA-256
`2d927ee403dcb5e642bdafbab8ab77c074cf700fd8b48f44dae3a16ff71959f9`). The
fetch receipt was 2026-11-10 01:13 ICT. Validation admitted 480 rows and
quarantined six malformed provider rows without changing any model feature:
three invalid OHLC observations, two Asian-index rows with blank Close, and
one THD row whose Low exceeded Open.

| Yahoo symbol | Valid rows | Latest valid date | Data status |
|---|---:|---|---|
| `^GSPC` | 70 | 2026-11-09 | Historical coverage available; 2026-11-09 close event was after this fetch receipt |
| `^IXIC` | 70 | 2026-11-09 | Same cutoff condition as `^GSPC` |
| `^VIX` | 71 | 2026-11-09 | Same cutoff condition as `^GSPC` |
| `THD` | 69 | 2026-11-06 | 2026-11-09 OHLC rejected |
| `THB=X` | 68 | 2026-11-09 | Three invalid daily OHLC rows rejected |
| `^N225` | 64 | 2026-11-06 | 2026-11-09 Close blank |
| `^HSI` | 68 | 2026-11-06 | 2026-11-09 Close blank |

The 480 validated rows were appended to the existing `yahoo_external_daily`
cache. Readback verified every `(symbol, trade_date, retrieved_at)` receipt,
source hash and OHLCV value (480/480). Readback first exposed that the existing
complete-page reader treated `(symbol, trade_date)` as unique even though the
table is revisioned by receipt. The reader now orders and identifies revisions
by `retrieved_at`, preserving the live cutoff selector's ability to choose only
receipts known by the requested time.

The new import/quarantine/readback regression cases and existing Yahoo-storage,
snapshot, adapter and local-fallback tests pass: **103 passed**. The reusable
cache refresh sequence is `--fetch` → review the generated manifest → dry-run
validation → `--apply` (which now verifies Supabase readback). It writes only
external market data, never predictions or outcomes. Local preflight now keeps
latest event/receipt/count per input symbol inside source provenance, so Asian
series gaps are visible separately from U.S. series recency.

Example refresh for the current 120-day model window (the end date is exclusive):

```bash
.venv/bin/python scripts/import_yahoo_external_daily.py --fetch \
  --start 2026-08-01 --end 2026-11-11
.venv/bin/python scripts/import_yahoo_external_daily.py \
  --manifest data/raw/yahoo_external_daily/RUN_ID/manifest.json
.venv/bin/python scripts/import_yahoo_external_daily.py \
  --manifest data/raw/yahoo_external_daily/RUN_ID/manifest.json --apply
```

The local Pi preview for 2026-11-10 ran before the Asian session opened:
all four Morning slots reached snapshot, adapter and inference (4/4), with
`DEGRADED` input quality. Task 3 ADVANC and KBANK used the locked `ols_atc`
fallback because `fut_post` is still not handed off; both reported unavailable
same-day `^N225`/`^HSI` opens and unverified XD. The preview was pre-market and
is not live-cutoff evidence. At that receipt time the Monday U.S. daily rows
were not yet eligible as completed closes, and Yahoo's November 9 Asian rows
had blank closes in the fresh fetch; earlier cached Asian observations were
received before their close event. Do not reuse either as a fresh completed
close. Refresh and inspect event/receipt timestamps again before 09:20.

At 01:31 ICT, the same snapshot reader admitted these latest external events:
`^GSPC`, `^IXIC`, `^VIX`, `THD`, and `THB=X` through November 6; `^N225` through
November 6 at 13:00 ICT; and `^HSI` through November 6 at 15:10 ICT. The stored
November 9 Asian rows were received before their close event and correctly
excluded when used as prior closes for November 10. Historical coverage exceeds
the model minimum, but the actual latest-close freshness is therefore stale at
this pre-market time; Task 3 stays DEGRADED while its existing fallback runs
until a fresh valid close/open is available.

A 2026-11-06 event-time replay then exercised all eight slots through the local
provider, snapshot builders and existing adapters: **8/8 inference passed**.
All were `DEGRADED` because the replay used imported MT5 receipts and Yahoo
external history; this is adapter-handoff evidence, not live eligibility. Task
3 Morning used `ols_atc`; Task 3 Afternoon returned through its primary path.
By slot, both Task 2 Morning and both Task 2 Afternoon slots passed; both Task
3 Morning slots passed on `ols_atc`; both Task 3 Afternoon slots passed on the
primary HGB path.
The replay log is ignored local evidence at
`outputs/local_fallback/run-20261109T182133Z-942f3edad09940b99e5a2e43528536e8.jsonl`
(SHA-256 `07db9ac2f5f5ea3e895bb048e4c3a427b80a004e00bfc6a48cc877cce9bf05fa`).

Task 2 Afternoon still consumes Yahoo proxies for inputs trained from FRED / Cboe;
provider parity remains unverified. Task 3 uses the contracted Yahoo symbols.
The event-time reader correctly omits a daily row when its source close event is
later than the row's receipt, preventing partial-day close leakage. A live
refresh can therefore remain degraded when Yahoo returns an incomplete or
invalid row; the pipeline must report the gap rather than invent a value.

## M2 Pi persistence/readback baseline — 2026-11-10

The existing source-isolated `mt5_batch_e_bars` table is reused. Local migration
`supabase/migrations/021_mt5_live_incremental_daily.sql` extends its interval
and session checks for closed Pi D1 rows and adds the source-history index. One
content-addressed `dataset_id` groups M1 and D1 rows from the same Pi receipt;
the existing key, raw hash, source row number, timezone, completion, imputation,
receipt and recorded-at fields preserve provenance. Current, unfinished D1
candles are excluded before persistence. Incremental fetch watermarks are read
from complete stored bars with a three-day M1 and seven-day D1 overlap, so
revisions and the live edge are re-read idempotently.
Each local rehearsal also writes the exact normalized Pi receipt as a
content-addressed JSONL under ignored `outputs/local_fallback/pi_mt5_fetches/`;
database rows point to that relative artifact key and use its SHA-256.

Migration 017 + 018 + 021 were applied only to a disposable local PGlite
instance. Actual Pi Demo observations satisfied the database constraints:
32,000 M1 rows plus 242 closed D1 rows inserted, then the same fetch was
reinserted without changing the 32,242-row total. SQL readback returned the
latest M1 timestamp and persisted receipt/value fields. No production migration
was applied.

The end-to-end local rehearsal then used the actual Windows MT5 bridge to fetch
an incremental overlap, normalized it, appended it to the isolated database,
and read it back through the existing `SupabaseStorage` Data API methods. The
incremental fetch contained 2,373 M1 observations and 12 closed D1 bars; all
2,385 submitted rows read back with matching identity, values, source hash,
receipt (within the local PostgreSQL shim's 1 ms timestamp serialization
precision), and session. Readback across fetch IDs returned 32,000 canonical
M1 observations and 160 most recent stored D1 rows. M1-to-Pi-D1 exact OHLCV
cross-check admitted 67 symbol-days. Revisions are selected by latest receipt
before snapshots and daily aggregation.
Earlier PGlite rehearsal fetch ID / raw SHA-256:
`0f28f46040850eeef1f351bff4beb3601328d3011fe881acef9ad71512a1a4bf`.

The local readback-fed snapshot and adapters passed all four Morning slots for
2026-11-10:

| Slot | Release | Readiness | Note |
|---|---|---|---|
| Task 2 / ADVANC / Morning | signed STFT shadow v1 | PASS / DEGRADED | Snapshot, freshness, adapter and inference passed |
| Task 2 / KBANK / Morning | signed STFT shadow v1 | PASS / DEGRADED | Snapshot, freshness, adapter and inference passed |
| Task 3 / ADVANC / Morning | v9 prereg | PASS / DEGRADED | `ols_atc` fallback; `fut_post`, same-day Asian opens and verified XD remain unavailable |
| Task 3 / KBANK / Morning | v9 prereg | PASS / DEGRADED | Same fallback/input warnings as ADVANC |

All four Afternoon snapshots could be built, but freshness correctly blocked
adapter/inference because the M1 bar opening at 12:29 and ending at the
2026-11-10 12:30 ICT cutoff had not occurred at the 01:59 ICT test time. This
is an expected market-closed block, not a pipeline failure. Current preview
output is not live eligibility evidence.
The final focused regression set passed **107 tests** (local MT5 persistence,
storage/readback, Yahoo cutoff, snapshot and adapter tests); affected Python
modules also compiled and `git diff --check` passed.

### Yahoo Asian field and cutoff verification

No Yahoo refresh or cache rewrite was performed. The existing reader maps
same-day ^N225 and ^HSI `open` values to their exchange open event, while the
Task 3 v9 feature builder separately assigns `close` to the exchange close
event and truncates all external features at the model cutoff. Tokyo opens at
07:00 ICT and closes at 13:00; Hong Kong opens at 08:30 and closes at 15:10.
The Morning cutoff (09:20) can use same-day opens if the row was received by
cutoff; the Afternoon cutoff (12:30) is still before both final-close events.
Thus same-day final closes are not available to either round at its cutoff.
The source reader independently filters receipts after the slot receipt cutoff
and rejects daily rows whose event had not happened by receipt time.

The verified Yahoo cache currently has no usable November 9 Asian row because
the observed provider rows had blank Close and were quarantined. At the 01:59
ICT local rehearsal, the latest accepted ^N225/^HSI closes were November 6;
November 10 same-day opens were naturally not yet observable. The morning
preflight therefore passed through Task 3's existing degraded fallback, with
same-day opens reported unavailable. A fresh morning-cutoff verification must
still run after the November 10 Asian markets open. If Yahoo again returns an
open with invalid/missing OHLC fields, the existing row validator quarantines
the entire row, so the model reports missing open rather than using a partial
row.

### Remaining gates

- Apply migration 021 only after the normal production migration approval; the
  local CLI persistence rehearsal deliberately rejects non-loopback URLs.
- Verify Yahoo source freshness and Asian opens again at the next live morning
  receipt cutoff; verify the 12:30 ICT M1 freshness and all Afternoon adapters
  only after a new market session has produced that bar.
- S50 Futures, XD coverage and Task 2 Yahoo-vs-FRED/Cboe parity remain degraded
  or unverified. They were not hard blockers for the four Morning adapter
  handoffs because existing contracts selected their configured fallbacks.
- No canonical prediction/outcome write, production migration, commit or push
  was performed.

## M1/M2 final cutoff and durable-local verification — 2026-11-10

### Afternoon M1 boundary

This was not an off-by-one bug. Pi rows use bar-open timestamps, and the
existing snapshot filter admits `event_end <= event_cutoff`; the waited-run
freshness gate requires a complete, observed row whose `event_end` equals the
release cutoff. Therefore the 12:30 ICT boundary is satisfied by the M1 bar
opening 12:29 and ending 12:30. A bar opening 12:30 ends 12:31 and is excluded.
The 12:30 event cutoff and 12:50 receipt cutoff remain unchanged for each
release. Failure diagnostics now name both expected bar-open and bar-end times.

Regression coverage builds a snapshot with both 12:29–12:30 and 12:30–12:31
bars, verifies only the first reaches the model boundary, and asserts the
freshness diagnostic. The final focused suite passed 113 tests; affected Python
modules compile and `git diff --check` passes. Persisted Pi history independently contains
complete, observed ADVANC and KBANK M1 bars opening 12:29 and ending 12:30 on
November 9; subsequent fetch revisions preserve that same interval.

### Durable Postgres/PostgREST rehearsal

For the restart test, migrations 017, 018 and 021 were applied to a local
Postgres 16 database using a Docker named volume, with PostgREST 12.2.3 serving
the existing `SupabaseStorage` Data API path. This is an isolated local test
service, not production and not an official Supabase CLI stack. It remains
local-only. The initial real Pi fetch persisted 32,000 M1 plus 242 D1 rows and
read back all 32,242 rows; the 180-day paired range is read in bounded chunks.
Each subsequent incremental receipt persisted 2,373 M1 plus 12 D1 rows and
read back 2,385 rows.

Both database containers were stopped and restarted against the same named
volume. After restart, the initial 32,242-row dataset and both incremental
2,385-row fetches were read back through `SupabaseStorage`. A fresh Pi fetch
after restart again completed Persist → Readback → M1/D1 consistency (67
symbol-days) → Snapshot → Adapter. This verifies database durability across
container restart; no production URL was used for writes. The local test
database/volume is available on this machine for continued local work: Docker
containers `cn340-m2-durable-db` / `cn340-m2-durable-rest`, volume
`cn340-m2-durable-data`, Postgres port 55439 and PostgREST port 55440. The
repo-compatible `/rest/v1` prefix proxy is local on port 55441.

Durable database fetch IDs: initial backfill
`0c09aa8067f42d3a5464eb79b9c60bbb3318263a456c504d87a09c3f691640c3`, incremental
before restart `5417d3aa21d4a06ac93e26c758d38f278e24df560c18c65db017da301885898f`,
and incremental after restart
`4e6aa5c3611f26bec19cde81c5fa6e611e71bd5e486b6886f9305d02e80d47f2`.

### Afternoon model handoff

At the current pre-market test time, all four November 10 Afternoon slots
correctly remain BLOCKED at the final-M1 freshness check; diagnostics now say
the expected 12:29 open / 12:30 end explicitly. Separately, a historical replay
using persisted real Pi M1 for November 9 reached Snapshot, Adapter and
Inference for all four Afternoon slots (Task 2 ADVANC/KBANK and Task 3
ADVANC/KBANK): **4/4 PASS / DEGRADED**. Historical receipts arrived late, so
this proves handoff and cutoff filtering, not on-time live readiness.

The Local-first handoff is ready for the next session: the 12:29→12:30 boundary
regression is frozen, and durable local Fetch/Persist/Restart/Readback plus
both-round adapter paths have evidence. Before calling the live Afternoon gate
verified, run during an open market, confirm the newly received observed M1
bar has `timestamp=12:29`, `bar_end=12:30`, `is_complete=true`,
`is_imputed=false`, and `received_at`/`recorded_at <= 12:50`, then verify all
four Afternoon slots. Existing degraded limitations still apply: Yahoo Asian
freshness at cutoff, Task 3 `fut_post` fallback and unverified XD, and Task 2
Afternoon Yahoo-vs-FRED/Cboe parity. No model weights, feature definitions or
targets changed.
