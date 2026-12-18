# M1/M2 Final Development Handoff

Acceptance date: 2026-11-10 ICT. **M1/M2 Development Handoff: PASS.**
**Live On-time Readiness: NOT YET VERIFIED.**

Use this document first in a new Local-first Workbench session. The detailed
training parity, provider evidence and prior checks remain authoritative in
[Verified Baseline](M1_TRAINING_INFERENCE_BASELINE.md). Do not repeat that audit
without new contradictory evidence.

## Acceptance evidence

| Gate | Result | Evidence |
|---|---|---|
| Durable schema | PASS | Migrations 017, 018, 021 applied only to local PostgreSQL 16; named volume survives container restart |
| Fresh Pi fetch and persistence | PASS | Repository CLI fetched 2,373 real M1 + 12 closed D1 observations; 2,385/2,385 rows read back |
| Stored-input runtime after restart | PASS | Repository CLI read 32,000 canonical M1 and 160 D1 rows from local PostgreSQL; 67 M1/D1 symbol-days matched |
| Pi + Yahoo cache handoff | PASS | Same runtime read Yahoo from configured Supabase cache; all 8 November 9 replay slots passed Snapshot → Adapter → Inference, DEGRADED |
| Cutoff boundary | PASS | Observed 12:29→12:30 is admitted; 12:30→12:31 is excluded; regression frozen |
| Repeatable commands | PASS | `local_data fetch`, `restart`, `status`, `preview` executed against actual local Postgres/PostgREST |
| Live morning/afternoon deadlines | PENDING | Historical late receipts and pre-market previews do not establish on-time live availability |

Final accepted incremental fetch ID:
`df104dca7b39a7fc9f403f2d4a60e55265e00e9f2937153e99bd8d96361815d3`.
Evidence logs are retained under ignored `outputs/m1_m2_handoff/`.
Focused regressions: **116 passed**, Python 3.11.16, CI import smoke and source
compilation passed. The broad repository test suite was not rerun; unrelated
model research/outcome work and its embargo remain outside this acceptance.

`preview` performs database reads, then materializes those rows in memory for
the existing snapshot interface. It does not call MT5, load example files, use
fixtures, or substitute a fresh fetch array. Yahoo is also read from its stored
cache. Source URLs, row counts, per-symbol event/receipt clocks, snapshot IDs,
release IDs, inference results and warnings are reported in JSON lines.

## Storage and interfaces

| Component | Configuration / interface |
|---|---|
| Pi primary | Pi Securities Demo terminal through existing Wine/Windows Python bridge |
| Pi local DB | Container `cn340-m2-durable-db`, volume `cn340-m2-durable-data`; PostgreSQL port 127.0.0.1:55439 |
| Local Data API | Container `cn340-m2-durable-rest`, PostgREST 12.2.3 on 55440; repository prefix proxy on 127.0.0.1:55441 |
| Pi table | `public.mt5_batch_e_bars`, immutable key `(dataset_id,symbol,interval,timestamp)` |
| Migration 021 | Extends existing interval/session checks for D1 and adds source-history index; depends on 017/018; production unapplied |
| Provenance | Fetch ID, raw JSONL SHA-256/artifact key, row number, source timezone, receipt/recorded clocks, complete/imputed/session fields |
| Write/readback | `SupabaseStorage.insert_pi_mt5_fetch`, `read_pi_mt5_fetch` (chunked for long D1 spans) |
| Incremental/history | `latest_pi_mt5_timestamp`, `pi_mt5_bars`; overlaps 3 calendar days M1 / 7 D1 |
| Model inputs | `mt5_records_from_storage` → `LocalProvider` → `build_snapshot` → configured release adapter `prepare` / `predict` |
| Derived daily | Aggregate actual M1 OHLCV; admit only exact Pi D1 match, preserving actual availability clocks |
| Yahoo cache | `yahoo_external_daily` in Supabase project selected by `configs/prediction_sources.json`; read via `dispatch.storage()` |
| Yahoo credentials | Existing mode-0600 `.env` or environment `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`; project identity checked |
| Pi local override | `CN340_LOCAL_SUPABASE_URL`, `CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY`; URL must be loopback |

The default local CLI reads the JWT signing secret from the existing local
PostgREST container and signs a one-hour local service token without printing
it. It no longer needs the prior temporary credential file. No new Python
dependency or provider was added. The local database is a Postgres/PostgREST
test installation, not a Supabase CLI stack; existing containers/volume must
be retained. Do not apply the migration twice or recreate/delete the volume.

## Runbook on this machine

Run commands from the repository root in Python 3.11 `.venv`. Docker Desktop
must be running. This runbook uses the already provisioned local containers;
it does not provision a new database or apply production migrations.

Terminal A: keep the repository prefix proxy running (one instance only):

```bash
.venv/bin/python -m src.live_fetcher.operations.local_data serve
```

Terminal B: start or restart the existing local database and check readback:

```bash
.venv/bin/python -m src.live_fetcher.operations.local_data start
.venv/bin/python -m src.live_fetcher.operations.local_data status
.venv/bin/python -m src.live_fetcher.operations.local_data restart
.venv/bin/python -m src.live_fetcher.operations.local_data status
```

`restart` stops both containers, retains the named volume, waits for PostgreSQL
and the Data API, and reports failure if the proxy is unavailable. After a host
reboot, start Docker Desktop and Terminal A, then use `start`.

Fetch/validate/persist/readback using the existing Pi bridge, then preview the
selected date. The demo terminal must be connected. Choose today's date for a
current preview; a command can exit 1 when a slot is correctly BLOCKED.

```bash
.venv/bin/python -m src.live_fetcher.operations.local_data fetch --date 2026-11-10 --round morning
.venv/bin/python -m src.live_fetcher.operations.local_data restart
.venv/bin/python -m src.live_fetcher.operations.local_data preview --date 2026-11-09 --round both --historical-replay
```

The last command is the accepted 8-slot historical replay. Omit
`--historical-replay` for current receipt-cutoff enforcement. The replay relaxes
receipt admission only; market event cutoffs remain fixed. Fetch and persisted
preview logs are written under ignored `outputs/local_fallback/`.

Yahoo cache refresh remains the existing approved manifest/validation/import
workflow in [Verified Baseline](M1_TRAINING_INFERENCE_BASELINE.md#m2-yahoo-external-refresh-and-adapter-baseline--2026-11-10).
The acceptance commands above only read the Yahoo cache; a new session must
refresh it before asserting current external-source freshness.

## Releases, cutoffs and readiness

| Task / round | Symbols | Active release |
|---|---|---|
| Task 2 Morning | ADVANC, KBANK | `task2-signed-stft-shadow-v1` |
| Task 2 Afternoon | ADVANC, KBANK | `task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1` |
| Task 3 Morning / Afternoon | ADVANC, KBANK | `task3-v9-prereg-2026-11-09` |

Each row expands into its symbol/round slots; the accepted replay covers all
8. Registry and source policy remain the source of truth, not this table.

| Round | Event cutoff | Receipt cutoff | Inference start | Deadline |
|---|---|---|---|---|
| Morning | 09:20 ICT (exclusive boundary) | 09:20 (exclusive) | 09:22 | before 09:30 |
| Afternoon | 12:30 ICT (inclusive bar-end) | 12:50 | 12:52 | before 13:00 |

`GOOD`: inference passed with healthy inputs. `DEGRADED`: inference passed with
demo/provider quality or declared fallback warnings. `BLOCKED`: missing
coverage, freshness, cutoff, adapter or inference failure; JSON `reason` gives
the actual gate. A successful replay is not automatically live eligible.

## Remaining live verification and limitations

1. Before Morning cutoff, refresh the Yahoo cache and confirm completed U.S.
   closes and same-day Nikkei/HSI opens have actual receipts before 09:20.
   Yahoo malformed/blank-close rows remain quarantined; no values are invented.
2. After the morning session ends, fetch the observed target M1 opening 12:29
   and closing 12:30. Confirm complete/non-imputed status and receipt/recorded
   clocks no later than 12:50. Require all four Afternoon slots through their
   existing adapters. The freshness gate does not require a 12:30-open bar.
3. Use the existing timed preview commands in [Local fallback](LOCAL_FALLBACK.md)
   to establish actual 09:22/12:52 execution and deadlines; combine with the
   persisted-data CLI evidence. No canonical prediction write is authorized.

Known limitations remain unchanged: demo data is DEGRADED; Task 3 Morning may
select `ols_atc` without `fut_post`; XD coverage is unverified; Yahoo same-day
Asian opens can be missing and prior closes stale; Task 2 Afternoon Yahoo proxy
parity to training FRED/Cboe sources is unverified. No S50/XD/CNN integration,
model weights, features or targets changed during acceptance.

## Preserve the verified working tree

The tree contains modified tracked files and untracked implementation/tests;
they are not committed. Keep this checkout intact. A protected archive under
ignored `outputs/m1_m2_handoff/` contains the complete current tracked diff,
untracked nonignored files and a SHA-256 manifest. It excludes ignored secrets,
raw data, model outputs and the database volume. Keep the Docker volume and
ignored Pi raw artifacts separately. The archive path/hash is reported in the
acceptance result. Restore only into a separate checkout for review.

Before a future approved commit, review `git status --short` and scoped diffs,
separate teammate/runtime/outcome work, and stage explicit paths only. Do not
use reset, clean, blanket add, force-add, stash or merge to preserve this work.
No commit, push, merge, production migration or canonical prediction/outcome
write was performed in this acceptance.
