# Prediction repair — 10 November 2026

Local inference repaired: **4/4 Morning slots PASS / DEGRADED**. Official Morning
submission was not completed before 09:30. No new Hosted writes or migrations were
performed in this repair. WB5 remains pending live verification.

## Causes and repairs

- **Pi data was present, but cutoff selection lost it.** SQL readback shows target
  M1 through 9 November 16:39 ICT. `mt5_records_from_storage` collapsed all revisions
  to the latest receipt before snapshot admission. A refresh after 09:20 replaced
  earlier eligible rows, then snapshot filtering excluded the replacement. The
  apparent last date became 6 November. Preserve revisions through admission;
  filter M1 and D1 receipt/ingestion clocks before deriving daily aggregates.
  No source data was rewritten or synthesized.
- **An exact terminal minute was a redundant local preflight restriction.** The
  adapter already owns its training gap policy: Task 2 Morning bounded gaps,
  Task 2 Afternoon observed mask, Task 3 marked previous-close session-grid fills.
  Local preflight now requires the expected trading session and warns for a missing
  terminal minute, leaving model gap/coverage checks in place. Missing entire
  sessions, insufficient history and failed M1/D1 parity still block. Official
  canonical timing and model weights/features/targets were not changed.
- **Recovery routed a LIVE child into the preview executor.** The health GET
  triggered recovery, and orphan child recovery ignored mode. Health is now
  observational, LIVE children never enter `_run`, and parent errors terminate
  queued/running children. Startup recovery leaves orphan LIVE children interrupted
  for retry through their coordinator. Ordinary Preview/Replay recovery is retained.
- **Read paths ran DDL and depended on Hosted Yahoo.** Schema setup stays in startup
  and write paths. Stored-input Preview reads local Yahoo and Pi only; it no longer
  initializes schema or requires Supabase credentials/availability. A separate
  `/api/workbench/preview` endpoint returns JSON without creating run/attempt rows.
- **Mac outbox had no configured path.** macOS now defaults to
  `~/Library/Application Support/CN340/prediction-outbox`. The existing filesystem
  verifier still runs: this machine resolves it onto the persistent APFS Data
  volume. Explicit environment overrides retain the same validation. LIVE checks
  storage before waiting for its window; Preview does not initialize the outbox.

The affected experimental run `35478624-53f3-4cf2-b046-6562c747a9d9` was backed up,
then marked FAILED with an incident explanation. Its four blocked preview
attempts remain intact, all outputs null; they are invalid official evidence.
Backup: `outputs/local_fallback/incident-20261110/incident-run-before.json`.

## Practical timing

`09:20 / 09:22` are the repository's shared submission policy in
`configs/prediction_rounds.json`, not times at which these features suddenly appear.
The canonical protocol currently enforces them; changing official submission timing
requires a separately approved contract/RPC change.

- Task 2 Morning consumes prior target M1 history (21 trading days), not today's
  opening prices. Preview can run once the prior completed session is stored.
- Task 3 Morning additionally needs cross-checked prior daily history and external
  history: SPX, THD, THB, Nikkei and HSI. Today's Nikkei/HSI opens occur at 07:00 /
  08:30 ICT under the current source conversion. Actual receipt controls admission;
  those event times do not guarantee provider availability. Approved `ols_atc`
  fallback handles missing `fut_post`; the missing XD ledger remains a warning.
  The existing adapter writes an empty futures input file: no live futures source
  is connected in this path. Primary v9 futures features therefore remain unavailable.
- On this machine HSI's first cached receipt today was 09:06:33 ICT; Nikkei's was
  07:41:30. A real-model retrospective input-as-of **09:10** test passed 4/4 with
  the same outputs, executed at **09:45**. This demonstrates early input sufficiency,
  not a claim that execution or submission happened at 09:10.
- Start Fetch/Preview well before the deadline. After each source refresh, use
  **Preview now · export without saving**. It uses actual execution timestamps,
  available input clocks, and never promotes results to LIVE. Use Official LIVE
  separately for its fresh cutoff snapshot and approved delivery. Inspect failures
  during preparation, rather than discovering configuration errors at 09:22.

## Results and evidence

The actual local API request executed 09:44:32–09:44:41 ICT:

| Morning slot | Output | Quality |
|---|---|---|
| Task 2 ADVANC | Not Up, P(Up)=0.4271713793 | DEGRADED |
| Task 2 KBANK | Up, P(Up)=0.5061296821 | DEGRADED |
| Task 3 ADVANC | 339 THB, close at 12:30 | DEGRADED / ols_atc fallback |
| Task 3 KBANK | 243 THB, close at 12:30 | DEGRADED / ols_atc fallback |

Task 2 compares the 12:30 terminal close with the 10:00 open. Full model identity,
snapshot hashes, source as-of clocks, warnings and execution timestamps are in
`outputs/local_fallback/incident-20261110/preview.json`; text export is adjacent.
Before/after hashes of all Runs, Attempts and Delivery Outbox rows matched exactly
for the isolated API request. No fetch occurred in that request.

Targeted regression: **239 passed**; Python 3.11 imports and source compilation,
JavaScript syntax and `git diff --check` passed. Browser interaction remains
unverified: CUA Chrome connection timed out twice. The HTTP endpoint used by the
new Dashboard button was exercised against real adapters and local PostgreSQL.
No Browser PASS or VERIFIED LIVE is claimed. No commit, push or deploy.
