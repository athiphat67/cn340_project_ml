# Batch F: proposed live integration for review

Status: **proposal only**. No SQL, runtime change, database write, source-policy
change or deployment is authorized by this document. Evidence and current
blockers are in [the Batch F audit](BATCH_F_READINESS.md).

## MT5 observation storage

Add an isolated append-only `mt5_live_bar_observations` table in a new migration,
without changing the immutable historical `mt5_batch_e_bars` dataset. Each
observation would retain source/broker identity, provider and canonical symbols,
interval, raw MT5 epoch, declared clock interpretation, bar-open and bar-end
instants, OHLC, tick and real volumes, spread, actual per-symbol receipt,
database recording instant, collection-run/cycle identity and content hash.
`recorded_at` is assigned by the server; clients cannot supply an earlier
value. Enforce finite positive OHLC, ordering, nonnegative volume, M1 alignment,
bar end before receipt and recording after receipt. Separate the demo-feed
identity until its admission evidence is accepted.

Generate a stable observation key from the cycle ID, source, symbol and raw bar
identity before attempting a write. Retrying the same queued request must not
insert another observation; a later fetch, including an A→B→A revision, retains
its own actual receipt and recording times. Store the exact batch durably on the
collector host before sending; an ephemeral GitHub-hosted runner cannot by
itself guarantee restart recovery. After each insert, read back the exact keys
and hashes before acknowledging. Service-role-only policies and least-privilege
grants are required; do not expose credentials to the dashboard or artifacts.

## Snapshot integration

Add a source-specific read path to `SupabaseStorage` and the existing snapshot
provider. Select one explicit immutable historical dataset for warm-up plus
eligible live observations from the same admitted Pi feed; never silently mix
Yahoo or another broker's volume. A bar appearing in both inputs must be
reconciled deterministically: validate symbol, timestamp convention, price
basis and units, then retain auditable provenance and reject conflicting
overlap until resolved. Preserve all genuine receipt/recording times and apply
event/receipt/ingestion cutoffs before selecting revisions. No filling, timestamp
rewriting or registry override. Record the selected history dataset, live
observation keys, hash and cutoff in the existing frozen snapshot evidence.

The live collector must select all eight symbols required by the pinned slots,
check fresh closed M1 bars and report gaps as unobserved, not presume trades.
Backfill a bounded overlap after network outages and record actual retrieval
time. A 21-day same-source target history and the model's own peer requirements
must be demonstrated against the actual dataset. A Windows terminal host still
needs a reliable authenticated runtime; GitHub-hosted installation has failed
and must not be presented as ready.

## Official daily revision storage

Add an append-only official daily observation/revision table, or another
team-approved equivalent that retains each real `retrieved_at` and server
`recorded_at`. Extend `set_daily_history` and `set_daily_outcomes` writes to
append new revisions without rewriting old evidence; keep the current dashboard
view compatible. Extend daily snapshot reads to select only revisions genuinely
received and recorded before the cutoff. Re-fetch and validate any required
rows with honest new receipt/recording times; do not convert a later refresh
into a claimed earlier receipt or infer old ingestion from an updated row.
Retain the original mutable table for audit until separately approved cleanup.

## Implementation and rollout boundaries

Expected code areas are a new migration after 019, `market_data/supabase_storage.py`,
the SET daily collectors, a reusable MT5 collector under `src/live_fetcher`, the
existing snapshot source routing and focused tests. Add no model weights or
feature/target changes. Verify fixture-based invalid/duplicate/revision and
retry cases, both clocks, cross-source/overlap rejection, plus PostgreSQL grants,
concurrent writes and readback on a disposable database. Run genuine-input
feature/inference checks without LIVE prediction writes. Document any migration,
production write, collector activation and deployment as separate steps and
obtain their respective approval before execution.
