# Local MT5 prediction fallback

The local CLI now has three explicit prediction modes:

- `preview` (default): fetches live Pi MT5 data, runs eligible model adapters, and reports evidence. No writes.
- `dry-run`: does the same and verifies queue serialization/reopen in a temporary SQLite outbox. No writes.
- `production`: routes slots through the existing prediction runner, persistent SQLite outbox, Supabase RPC and database readback. It requires a separate explicit authorization flag and environment guard. This mode has not been run and must remain disabled until a production canary is separately approved.

Outcome collection is separate from Predict. `--outcomes-check` builds and validates final candidate outcomes without writes. The Workbench's explicit evaluations `Resolve` action may fetch the selected date from the existing visible SET history reader, append unseen rows to the loopback database, and verify them by readback before resolving. Exact retries keep the first local receipt; a same-key hash/value conflict is reported and never overwrites the stored row. If official SET close is not available, the resolver retains an MT5 afternoon result as `PRELIMINARY`; it becomes a separate final outcome revision after official close arrives. Morning M1 results remain preliminary until the post-16:40 M1/D1 parity gate passes. `--outcomes-apply` is separately guarded and uses the existing outcome RPC plus database readback; it has not been run against production.

## Mac setup

1. Connect MetaTrader 5 to the Pi Securities **demo** account. The bridge refuses a non-demo account or different broker.
2. Keep the isolated Windows Python at `~/Library/Application Support/CN340/mt5-python`. To prepare another path once, run `.venv/bin/python scripts/setup_mt5_mac_python.py`; it refuses to overwrite existing data and installs only to that directory. Set `CN340_MT5_WINDOWS_PYTHON` to use a different `python.exe` path.
3. Keep `.venv` and `.venv-collector` set up. The second environment supplies the existing Playwright/Chromium SET history reader.
4. Store Supabase credentials in the existing protected environment. Commands use `dispatch.storage` and do not print credential values.
5. Before any production write, apply migration `020_prediction_global_execution_lease.sql` to an isolated project, complete its verification, and separately approve the intended production canary. Do not apply it to production as part of this code change.

## Read-only verification

Preview a round for the next trading date:

```bash
.venv/bin/python -m src.live_fetcher.operations.local_fallback --mode preview --round morning --date 2026-11-10
```

Test the temporary SQLite outbox without canonical writes:

```bash
.venv/bin/python -m src.live_fetcher.operations.local_fallback --mode dry-run --round morning --date 2026-11-10
```

Inspect final outcome candidates for a completed trading day:

```bash
.venv/bin/python -m src.live_fetcher.operations.local_fallback --outcomes-check --round both --date 2026-11-09
```

The command emits JSON lines and stores a unique mode-0600 log under ignored `outputs/local_fallback/`. It records the Pi M1 bars and D1 cross-check in truthful event, receipt and ingestion clocks. Daily model features are aggregated from all observed MT5 M1 sessions using the same first/max/min/last/sum rules as the v9 data builder, tagged `mt5_1m_derived`, and admitted only when OHLCV exactly matches Pi D1. Demo inputs are degraded. This does not label them official SET data.

For Local Preview, the team accepts Pi MT5 and Yahoo external daily as primary sources, including MT5-derived daily inputs, through `configs/prediction_sources.json`. The raw `degraded` quality and provenance remain in the snapshot. Missing M1 minutes after the first complete observed bar are forward-filled through that session's end using the last observed close and zero volume; leading minutes remain missing. Synthetic rows retain `is_imputed=true` and the source bar's origin, receipt and ingestion clocks. This supports session-complete local inference without claiming a trade occurred at each filled minute. MT5-derived daily data must reach the previous reviewed SET trading session. Yahoo daily stays PARTIAL with `external_market_freshness_unverified` until its latest expected exchange session is verified; row count alone cannot prove freshness. Synthetic bars do not establish LIVE eligibility.

The SET daily reader requires 50 visible rows, oldest-row range coverage, and the newest row to reach the latest expected trading date from the reviewed calendar. A stale SET page is partial coverage, even if it still displays 50 older rows. Task 3 daily features can use the verified derived Pi series because the v9 training artifact uses the same source and aggregation. Official SET close remains required for afternoon targets and actual outcomes.

The archived November 9 15:26 preview explains KBANK Task 2 Morning's earlier no-signal: the previous trading day's afternoon session had not reached its required 16:30 final close. The locked handoff's `signed_map()` calls `session_returns()` for that exact endpoint; the missing endpoint raises `InsufficientHistory`, and the model returns `status=no_signal`, `reason=insufficient_history`. This is an expected abstention for an early preview, not a feature/adapter defect. The post-close Pi preview later returned `Up` at probability 0.5061 with the existing threshold unchanged. The adapter now preserves any model-provided abstention status/reason in diagnostics. The after-close result is a preview for November 10, not an on-time prediction.

## Timed local commands

The intended prediction commands start before the receipt cutoff and wait for the inference window. `caffeinate` keeps macOS awake while the command runs; keep the lid open, network available and Pi demo terminal connected:

```bash
caffeinate -is .venv/bin/python -m src.live_fetcher.operations.local_fallback --round morning --wait
caffeinate -is .venv/bin/python -m src.live_fetcher.operations.local_fallback --round afternoon --wait
```

Morning receipt cutoff is 09:20; inference starts at 09:22 and deadline is 09:30. Afternoon event cutoff is 12:30, receipt cutoff 12:50; inference starts at 12:52 and deadline is 13:00. Start each command before its receipt cutoff. `--wait` refreshes MT5 only before that cutoff and blocks if the expected terminal M1 bar is missing. A bar is never synthesized to hide a no-trade minute.

These commands are read-only unless production mode is explicitly selected. After separate canary approval, the guarded command shape is:

```bash
CN340_LOCAL_PRODUCTION_AUTHORIZED=YES caffeinate -is .venv/bin/python -m src.live_fetcher.operations.local_fallback --mode production --authorize-production --round morning --wait
```

The current user authorization does not include running this command or setting the guard. It must also have a configured persistent `CN340_PREDICTION_OUTBOX_PATH`, valid Supabase credentials, the reviewed migration installed, and an active database lease. The runner uses the existing idempotent attempt RPC and checks database readback. Expired/deadline-late outputs are not reported as on-time.

When targets are finalized, the guarded outcome command shape is:

```bash
CN340_OUTCOME_WRITE_AUTHORIZED=YES .venv/bin/python -m src.live_fetcher.operations.local_fallback --outcomes-apply --round both --date YYYY-MM-DD
```

It only submits candidates that satisfy the existing outcome validator. Morning Pi evidence waits until after 16:40 and requires same-day exact M1/D1 OHLCV parity; Task 2 also requires the exact 10:00 M1 opening reference. Afternoon scoring remains blocked until official SET daily close and the target's reference evidence are available. Each row uses the existing idempotent outcome RPC and exact database readback. Run this only after separate outcome-write approval.

For retry/reconciliation, the collector can scan the ten latest completed SET sessions, read their prediction/outcome ledgers, and submit only missing final outcomes for slots that have a recorded prediction:

```bash
.venv/bin/python -m src.live_fetcher.operations.local_fallback --outcomes-reconcile --round both
CN340_OUTCOME_WRITE_AUTHORIZED=YES .venv/bin/python -m src.live_fetcher.operations.local_fallback --outcomes-reconcile --outcomes-apply --round both
```

The first command is read-only. The second needs the separate approval guard and active global lease. The RPC is idempotent and the collector checks exact readback; unresolved SET actuals remain retryable on the next run. A local `launchd` schedule is not installed or enabled yet, so repeated invocations are not automatic until the user configures a schedule after canary approval.

## Evidence and acceptance status

On November 9, 2026:

- Pi demo fetched 32,000 M1 records across eight symbols. The feed returned 10,000 bars each for ADVANC/KBANK and 2,000 each for six peers.
- Across each symbol's latest 21 shared trading dates, aggregated M1 OHLCV exactly matched Pi D1 on **21/21** dates (including November 9). Latest session bars ended at 16:39 ICT / 16:40 bar-end; the broker-wall conversion produced the expected Bangkok dates and session times.
- The strict read-only preview generated Task 2 morning outputs for both ADVANC and KBANK, Task 3 morning outputs for both, and reopened two isolated SQLite preview attempts in a run where the integration was first exercised. Task 3 outputs carry degraded-input warnings for missing futures/XD and unavailable same-day external markets; they are not verified-live eligible.
- The stale SET page was rejected by the new newest-session guard. It returned some older rows, but not November 9. Thus real-time SET daily publication remains a blocker for afternoon actual collection.
- An outcome read-only run produced four validator-approved November 9 morning candidates (ADVANC/KBANK × Task 2/3). Four afternoon candidates remained blocked because no official SET same-day actual was available. No canonical outcomes were written.
- The global lease migration ran in isolated PGlite with stubbed existing ledger RPCs. Exclusive acquire, owner-only write, stale-fence rejection, expired-owner recovery with a higher fence, and revoked direct service-role write RPC access all passed. This is isolated SQL evidence, not a production migration.
- Existing isolated API/dashboard replay tests cover classification accuracy, regression MAE/RMSE, outcome matching, and dashboard rendering. They use synthetic isolated records and do not prove production persistence or production dashboard reads.

| Gate | Status | Evidence / remaining limit |
|---|---|---|
| M1 MT5 historical + fresh fetch | VERIFIED | Real demo fetch; 21-date M1↔D1 parity per target symbol; no guaranteed 1–2 minute receipt until timed market run |
| M2 model preflight + inference | VERIFIED WITH LIMITS | Morning adapters returned all four outputs in a successful component run; Task 3 warnings exclude verified-live eligibility; no actual Nov 10 cutoff run yet |
| M3 isolated prediction persistence + readback | BLOCKED | Existing runtime has SQLite durable outbox/idempotent RPC/readback, but new owned RPC and migration are not end-to-end tested against isolated Postgres/Supabase |
| M4 outcome collection + readback | PARTIAL | Four valid morning candidates built; guarded writer/readback path is implemented but not executed; afternoon source data unavailable |
| M5 metrics API/dashboard | VERIFIED ISOLATED | Existing isolated end-to-end replay tests pass; production has zero canonical outcomes, so live metrics remain unavailable |
| M6 repeatable one-command operation | PARTIAL | CLI and mode/lease guards exist; real morning preview ran, but timed 09:20/12:50 execution, persistent Mac outbox configuration and successful production RPC remain unverified |

There is no automatic local scheduler yet: run the timed prediction command for each round, and schedule outcome reconciliation with `launchd` only after a separately approved production canary. Mac must stay awake and MT5 logged in through the relevant window. The cloud worker remains frozen. No migration was applied, no canonical prediction or outcome was written, and nothing was committed or pushed.
