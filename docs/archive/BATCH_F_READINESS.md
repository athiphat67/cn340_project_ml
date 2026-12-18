# Batch F audit — 9 November 2026

Decision: **NO GO for unattended November 10 operation**. Batch F is incomplete.
This audit used the dirty local `feature/data-live-fetcher` tree at HEAD
`6ee4c3f`; it describes local code, not deployed equivalence. Existing user
changes were preserved. Cloud and database inspection was read-only.

## Afternoon live test update — 9 November

The repository's `feature/data-live-fetcher` was committed in module groups and
pushed to the user's fork. The linked Vercel deployment is a **preview**;
successful build does not verify prediction operation. Original scratch
artifacts are retained locally and ignored by Git.

Three read-only GitHub-hosted Windows dispatches failed at the MT5 installer
with exit code 1 before account login: [initial Windows 2025](https://github.com/purichampawa/cn340_project_ml/actions/runs/42579840849),
[Windows 2025 with explicit install path](https://github.com/purichampawa/cn340_project_ml/actions/runs/42580082972),
and [Windows 2022](https://github.com/purichampawa/cn340_project_ml/actions/runs/42580210372).
The cause of exit 1 is unknown; no conclusion about broker network access can
be drawn from these runs.

Subsequent Windows cloud runs waited for the installer child and found the
terminal executable. The Python connector then failed to initialize with IPC
timeout `-10005`, including portable mode with a 180-second timeout. A further
[sanitized diagnostic run](https://github.com/purichampawa/cn340_project_ml/actions/runs/42582956193)
found one responding `terminal64` process and the executable on disk, but
Python still timed out. Broker login, symbol access and cloud latency remain
unverified; the process state does not establish the cause of the IPC failure.

As a fallback, Windows Python 3.11 and its packages were prepared in an
isolated temporary directory and run in the existing Mac Wine prefix. The
existing terminal reported a connected **demo** account at Pi Securities. The
temporary Windows NumPy 2.4.6 import timed out under this Wine setup; using
NumPy 1.26.4 with one BLAS thread allowed the connector to load. This is Mac
diagnostic evidence, not a change to the Windows GitHub runner dependency pin.

At 14:40–14:42 ICT, three consecutive samples for each target returned advancing
M1 bars. All eight needed stock symbols were available; each returned 10,000
bars spanning 34–40 distinct dates. For ADVANC and KBANK, all 10,000 returned
rows per symbol had internally consistent OHLCV, no repeated timestamp, and
nonzero `real_volume`; these counts do not certify session completeness.

The API's raw timestamps, interpreted naively as UTC, were approximately seven
hours ahead of actual receipt. Interpreting the encoded wall clock as Bangkok
time produced overlaps with the previously imported Pi export: ADVANC **139/139**
and KBANK **151/151** rows matched on all OHLC fields and API `real_volume`
matched export `VOL` on every overlapping row. This supports the candidate
interpretation for the overlapping date; preserve raw epochs and verify the
broker clock and volume contract across the intended history before admission.

Within the fetched rolling window, today's afternoon 14:00–14:41 had every
minute for both targets. ADVANC's observed morning window 10:03–12:29 had
12 unobserved grid minutes; these may reflect no-trade minutes or missing data
and must not be filled without an approved model policy. The morning window
for KBANK was 10:15–12:29 and had no unobserved minutes. These are bounded
windows, not whole-session completeness claims.

The reusable probe now supports `--existing-session` and the explicit opt-in
`--clock-mode broker-wall-bangkok`; it still checks for a demo account before
reading and preserves the raw MT5 epoch. A 15-minute run started locally at
about 14:42 ICT with output under the ignored `outputs/mt5_probe/` directory.
It completed with 15/15 fresh cycles and 15 distinct latest bars per target,
with no invalid rows or duplicate timestamps in cycle responses. For bars
opening 14:41–14:55 ICT, observed receipt was 58.02–58.08 seconds after bar
close on both symbols (polling every 60 seconds). This is a 15-minute sample,
not a latency guarantee. It performed no Supabase write. The user does not want
to keep the Mac running as a server; the Mac is a diagnostic host only.
Live MT5 → Supabase, stable historical/live joining, the official-daily receipt
error and real-data model preflight remain open; tomorrow's predictions remain
**NO GO** until those gates are resolved.

All eight symbols matched the earlier Pi export on 1,187/1,187 overlapping M1
rows for OHLC and API `real_volume` versus export `VOL`. Each target had bars on
all 21 completed reviewed trading dates from October 6 through November 6. The
10:00–12:29 and 14:00–16:29 grids had 183 unobserved minutes for ADVANC and 168
for KBANK across those dates. These can include no-trade and session-opening
minutes and do not by themselves prove data loss.

Using the existing Pi dataset and real original receipt and ingestion bounds,
a post-deadline diagnostic for November 9 Afternoon constructed features and
ran Task 2 inference for both symbols without writing prediction results. Task
3's MT5 bars and Yahoo external inputs passed their individual snapshot reads,
but required SET daily references failed coverage at the historical receipt
cutoff. Its 21-day same-source history and the live source path still need
validation. This diagnostic is not an on-time LIVE prediction.

The user confirmed November 9 that Pi MT5 volume is the preferred primary model
volume. For 19 overlapping completed dates per target, MT5 D1 OHLC matched SET
daily OHLC 19/19, while D1 `real_volume` differed on all 19 dates per symbol.
Retain the broker's M1/D1 provenance; do not label its volume official SET
volume. Admission of a replacement for a specifically required official-daily
input still requires implementation and verification.

The connected demo exposed 982 symbols. Catalog searches found no clearly
matching S&P 500, Nasdaq, VIX, THD, THB FX, Nikkei or Hang Seng instrument;
`SETTHSI` is the Thai SET THSI index, not Hang Seng. Some pinned models require
these external market series. Pi MT5 alone is unverified as a complete source;
absence in name/description searches does not exclude a different broker
entitlement or symbol mapping.

## Evidence and component status

| Component | Existing implementation | Verified evidence | Missing work / status |
|---|---|---|---|
| MT5 / Pi probe | `scripts/probe_pi_mt5.py`; Python connector communicates with an installed MT5 terminal, not a Pi REST API | Code checks connected demo account; new fixture tests cover demo refusal and failed live proof | IMPLEMENTED / LOCALLY TESTED. Actual Pi terminal login, company, symbol mapping, feed instrument type and demo latency UNVERIFIED |
| GitHub Actions workflow | Windows 2025, Python 3.11, terminal installer, manual dispatch, JSONL artifact | [Run 42577891298](https://github.com/purichampawa/cn340_project_ml/actions/runs/42577891298): dependency validation passed; actual probe job skipped | CLOUD EXECUTION VERIFIED only for dependency/CLI validation. No `workflow_dispatch` runs exist at audit time. Updated local code has not run on Windows |
| Secrets / variables | References `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`; optional `MT5_TERMINAL_URL`, `MT5_TERMINAL_PATH` | `gh secret list` confirms all three MT5 names and Supabase credential names. Repository variable-name listing is empty | Names verified, values/authentication UNVERIFIED. Variables are optional; defaults apply. No secret values were read or printed |
| Automated collection | Probe polls for 15/45/60 minutes after manual start | Existing workflow has no schedule; collector writes observations to artifact only | No unattended MT5 delivery. BLOCKED pending cloud execution and persistence integration |
| M1 freshness | Original probe logged age; updated probe filters elapsed bars, calculates lag since close, requires multiple fresh cycles/distinct bars for every requested symbol and a fresh last cycle | Fixture tests for stale, future, unfinished and repeated bars | LOCALLY TESTED; LIVE DATA UNVERIFIED. 180-second default is a probe threshold, not broker SLA |
| Timestamp / volume validation | Probe retains `real_volume` and `tick_volume` separately; now checks finite positive OHLC, OHLC ordering, integer nonnegative volume/spread, minute alignment, receipt after close | New tests pass; Python epoch interpreted as UTC under connector documentation, exported CSV timezone remains separately declared | Python feed UTC mapping, price basis, volume units and session coverage still need live comparison to the approved CSV source |
| Supabase persistence | Historical CSV importer, `mt5_batch_e_bars` migrations 017/018; separate legacy manual importer also exists | Readback found dataset `c7414bab1683e285d7803fc54e11a9cf990e851c25c6fa0d445070f0c2ce5f1d` for both targets | Historical/manual path IMPLEMENTED. Probe has no Supabase client/write call; MT5 automated write UNVERIFIED |
| Supabase readback | Dataset-scoped paginated reader, separate event/receipt/ingestion filtering | At 14:18 ICT both targets' latest MT5 bar opened 12:29 ICT Nov 9; receipt 12:49:34, recording 12:49:34–35 | Historical readback VERIFIED, new automated write/readback NOT VERIFIED |
| Model source compatibility | Per-slot exact-release owner/source approval in `configs/prediction_sources.json`; Task 3 demands shares and >=21 target trading dates | Source-policy tests passed; source approval exists for supplied MT5 exports | Does not prove a Python demo feed is equivalent. Keep candidate identity until broker/time/volume/instrument parity is established |
| Snapshot integration | `_read_mt5_inputs` selects one explicitly pinned immutable historical dataset, excludes imputation and late receipt/ingestion | Source routing, cutoff, revision and real-model adapter tests passed | No live-table reader or join to historical warm-up exists; do not append mutable live rows to an immutable dataset or relabel Yahoo |
| Task 2/3 real-data preflight | Real registered adapters and verified artifacts load locally | Read-only next-day diagnostic below, actual adapter preparation and Task 2 inference attempted | BLOCKED. Registration `READY` and preparation success alone are not production readiness |

Private fork default branch is `feature/data-live-fetcher`.
[PR #1](https://github.com/purichampawa/cn340_project_ml/pull/1) remains OPEN,
unmerged. Its successful Windows check belongs to the previously pushed probe,
not this audit's subsequent local changes. Repository CI run `42577891232`
failed during collection on missing `normalize_itick_30m`, `pywt`, `catboost`
and `torch` imports; its Windows validation job is a separate check.

## What changed locally

* Existing probe now fetches an overlapping window including position zero and
  admits only elapsed bars. This includes the final closed session bar even
  when the terminal has no newer forming bar. Receipt is sampled after each
  symbol's fetch, rather than before both requests.
* Unchanged rows are skipped; changed observations retain a run-local revision
  number and actual new receipt. Conflicting duplicate rows invalidate a cycle.
  Revisions/deduplication are in-memory only, not a durable database protocol.
* Gaps are reported as `unobserved_grid_minutes`, never filled. This counts
  grid gaps inside the fetched window and can include lunch, overnight and
  no-trade minutes. It is not a reviewed-session completeness certificate.
* Feed metadata records broker company, demo status, symbols, currency and
  instrument calculation/chart modes, without account login/server/password.
  Candidate bars use `mt5_demo_candidate`, not automatic model-source admission.
* Probe succeeds only after >=2 fresh cycles with >=2 distinct fresh latest
  bars for every requested symbol and a fresh final response. Otherwise its
  summary is `LIVE_DATA_UNVERIFIED` and exit code is nonzero. Success still
  records `production_ready: false`.
* Local workflow incorporates the existing PR's pinned requirements and Windows
  dependency validation, runs the new standard-library tests, and bounds the
  terminal installation step to eight minutes. It remains manually triggered.
* `src/live_fetcher/requirements_mt5_probe.txt` pins MetaTrader5 and Windows
  timezone data. A blank optional terminal path now correctly uses the default.

No model weights, features, targets, source approvals, shared schemas or
production rows were changed. No commit, push, merge, deployment, workflow
dispatch, settings update or Supabase write was performed during this audit.

Files changed in this audit: `scripts/probe_pi_mt5.py`,
`.github/workflows/pi-mt5-demo-probe.yml`,
`src/live_fetcher/requirements_mt5_probe.txt`, `tests/test_probe_pi_mt5.py`
and this report. All other working-tree changes predate this audit.

## Real-data preview and root causes

Read-only diagnostic at approximately 14:20–14:26 ICT selected the latest
observed dataset above, November 10 slots, and actual current receipt/event
bounds (`min(now, slot cutoff)`). This is an early next-day diagnostic, not an
on-time prediction or a replay with synthetic receipts. No prediction values
were published or written. The real pinned model artifacts were loaded.

| Slot | Preparation | Inference / blocker |
|---|---|---|
| Task 2 Morning / ADVANC | 137 records | Actual adapter returned no signal |
| Task 2 Morning / KBANK | 149 records | Actual adapter returned no signal |
| Task 2 Afternoon / ADVANC | 263 records | `input_coverage_missing:task2_target_before_receipt_cutoff` |
| Task 2 Afternoon / KBANK | 926 records | Same missing target-day evidence |
| Task 3 Morning / ADVANC and KBANK | Rejected | `invalid_input_evidence` |
| Task 3 Afternoon / ADVANC and KBANK | Rejected | `invalid_input_evidence` |

The Task 3 failure was isolated to **17 ADVANC official SET daily rows** in
the examined input range: `retrieved_at=2026-11-09T06:22:37.375855Z`, while
`recorded_at=2026-11-08T15:12:52.57814xZ`. The daily reader maps these to receipt
and ingestion respectively; ingestion precedes receipt, which `_record`
correctly rejects. Yahoo daily records examined did not have this error.
This is a mutable daily-history refresh/receipt problem, independent of MT5
login. The sample was ADVANC; it is not an exhaustive database audit.

Do not repair this by replacing either timestamp in the reader, backdating a
refresh, or disabling validation. A separately approved ingestion/revision fix
must preserve past receipts and record an honest new ingestion for new data.
Existing bad rows need independently evidenced re-ingestion/reconciliation.
After this gate, Task 3 must still satisfy its 21-day same-source warm-up;
the current failure does not prove that later gates would pass.

A subsequent complete paginated read of the selected dataset found exactly
1,187 observed M1 rows across eight symbols, all dated November 9. ADVANC has
139 rows and KBANK 151 (the preview retains only eligible sessions/bars).
This selected dataset therefore cannot satisfy Task 3's 21-trading-day gate.
Older historical datasets exist separately; their mere presence does not
combine them into the one dataset pinned by the existing reader.

Task 2 Afternoon's integration already uses the owner-approved November 9
Two-Clock admission: events <=12:30, actual receipts <=12:50. The frozen
handoff README still describes the original 12:30 availability bound; the
integration approval and adapter implementation document the later admission.
No vendored contract or numeric feature/scoring functions were changed here.

## Training provenance boundary

* Task 3 v9 explicitly identifies MT5 target M1 in its pinned `data_config.yaml`
  and README; its training ends October 21, with model-specific earlier limits.
  Daily inputs combine the historical official source and later MT5-derived
  daily data. The same-source 21-day target-volume gate remains mandatory.
* Task 2 Morning and Afternoon handoff manifests pin artifacts and training
  code, and the current source policy admits MT5, but the documents examined
  do not independently establish each training dataset's original broker feed
  and volume lineage. Original training-source equivalence remains UNVERIFIED;
  owner admission is recorded separately from measured numerical parity.
* Task 2 external Yahoo-to-FRED/Cboe parity remains unverified/degraded per
  `BATCH_E_ADAPTER_COVERAGE.md`. Optional peers require the full declared symbol
  set; the default two-symbol probe cannot demonstrate peer coverage.

## Repeatable operation

After separately approving publication/merge, use Actions → **PiSecurities MT5
demo probe** → **Run workflow**, exact Market Watch names and 15 minutes for
the first session test. Download `pi-mt5-demo-probe-RUN_ID`. Inspect
`feed_metadata`, `cycle_quality` and `probe_summary`. A history summary or a
green dependency job is insufficient. Stop with **Cancel workflow**. There is
currently no recurring MT5 scheduler to disable.

On a configured Windows host, equivalent read-only execution is:

```powershell
py -3.11 -m pip install -r src/live_fetcher/requirements_mt5_probe.txt
py -3.11 scripts/probe_pi_mt5.py --minutes 15 --output outputs/mt5_probe/session.jsonl
```

Credentials belong in environment variables, not command arguments. Use a new
output path per independent run. Polling recovers only the configured recent
window; it does not promise full outage backfill or reconnect supervision.

Existing model-input preparation can be checked without LIVE writes:

```bash
.venv/bin/python scripts/verify_batch_e_handoffs.py
.venv/bin/python -m src.live_fetcher.operations.dispatch check --check-inputs --mt5-dataset DATASET_SHA256
```

The second command requires the existing persistent-outbox configuration and
uses today's real date. `PREVIEW_READY_NOT_FROZEN` means preparation only;
that check does not call `predict`, certify target-day coverage or freeze an
input. Do not use `run`, `recover` or the supervisor until production writes
and operational activation have separate approval.

MT5's connector needs the installed terminal on the same runtime; installing
the Python package is insufficient. See [MetaQuotes connector documentation](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py).
The terminal installer, unattended session, broker discovery and network path
remain unverified on GitHub's runner. GitHub documents that scheduled runs can
be delayed or dropped under load, so cron alone cannot guarantee the 13:00
deadline: [workflow event documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows).
The fork is private; remaining included Actions minutes/quota were not verified.

## Verification

* Python 3.11.16: probe CLI, missing-credential failure, affected-module syntax,
  CI imports and nine standard-library probe tests passed. Targeted probe,
  Batch E/source/Two-Clock suite: **173 passed, 11 subtests passed**.
* Handoff checksums passed: 10 Task 2 Morning files, 25 Afternoon files and the
  Task 3 fitted bundle. No artifact modification was needed.
* Clean Windows CPython 3.11 wheel resolution succeeded for MetaTrader5
  5.0.6231, tzdata 2026.6 and its NumPy dependency. Native Windows execution of
  the updated probe remains unverified on this Mac.
* Workflow YAML/manual gate and whitespace for all five scoped files passed.
  No full repository test suite or
  PostgreSQL migration tests were run: no schema changed, and the focused tests
  exercise the affected code. Cloud CI's existing failures remain separate.

## Approval-dependent next work

1. Publish the five scoped local files, update PR #1, review/merge, then dispatch
   a 15-minute read-only probe during a trading session. Require both symbols,
   repeated fresh cycles and broker/time/price/volume parity evidence.
2. Approve a shared-schema design before implementation: a separate immutable
   MT5 observation/revision table, actual receipt and server ingestion clocks,
   explicit broker/source identity, retry-safe content key and readback. Extend
   the existing source-specific storage reader to combine admitted live rows
   with pinned MT5 warm-up without mixing Yahoo volume or ambiguous overlaps.
   Historical `mt5_batch_e_bars` must retain its dataset semantics.
3. Approve the official-daily revision/ingestion fix and any necessary
   production reconciliation separately. Recheck all eight slots with real
   inputs before enabling unattended prediction writes.

Morning November 10 additionally needs complete prior-session M1/history,
November 9 official daily and required external series before 09:20 freeze.
Afternoon needs target-day M1 ending by 12:30, receipt/ingestion by 12:50,
12:52 inference and confirmed persistence before 13:00. Current audit evidence
does not establish these conditions. No collection, integration or prediction
component is certified PRODUCTION READY by this report.
