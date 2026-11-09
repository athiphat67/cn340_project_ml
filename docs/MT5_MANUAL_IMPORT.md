# MT5 manual replay

## Batch E bulk import (November 2026)

`scripts/import_mt5_batch_e.py` accepts eight native stock M1 exports and one
S50F27 M30 export via `--files` in a single preparation run. It preserves
hashed copies under `data/raw/mt5_batch_e/` and writes one combined CSV and a
manifest under `data/processed/mt5_batch_e/<dataset_id>/`. Preparation alone
does not write the database. Import the prepared dataset in one command:

```sh
python3.11 scripts/import_mt5_batch_e.py --manifest PATH/manifest.json --apply
```

The importer checks the file SHA, project hostname and final remote row count.
Writes use an immutable dataset key and ignore duplicate keys so interrupted
imports can be resumed. Migrations 017–018 create a separate service-only table and
model-hours view; they do not replace the existing MT5 or Yahoo tables. The
received time is the actual preparation time, not historical point-in-time
availability. `Asia/Bangkok` is the supplied interpretation of the naive source
timestamps; the stated Pi Securities source and broker timezone are not independently verified.

Original observations, including pre-open and auction rows, stay identifiable.
Only bounded M1 gaps between observations in the same 10:00–12:30 or
14:00–16:30 session are filled, using the preceding observed close for OHLC
and zero volume. Filled rows carry `is_imputed` and their origin timestamp.
Nothing is filled before the first observation, beyond the last observation,
across sessions, or in S50 M30. The last bar in each source file is marked
incomplete because the export time does not establish finalization. The view
`mt5_batch_e_model_bars` starts at 10:00 and includes complete continuous
session bars; model-specific preprocessing, volume compatibility, and cutoff
checks still apply. ATC bars remain in the base table and do not become an
official SET close automatically.

The supplied 6 November KKP, TISCO and TTB exports stop around 14:47–14:54;
their later prices and closing auction are missing. The supplied S50F27 M30
uses :00/:30 timestamps, not the 16:15/16:45 starts in the Task 3 handoff.
Its contract/roll and source timezone remain unverified. These gaps cannot be
resolved by manufacturing candles. No model adapter is enabled by this import.

Migrations 017–018 were applied manually to project `rnarovfalprbrnbjfgbo`
outside its migration ledger on 9 November 2026. Dataset
`f20ffe8c70788b5bb87c2f50e9c06b50958ff952e692ff13ddc0563e16dc65f2`
was imported with 152,862 observed and 8,678 imputed rows; per-symbol counts
and sampled prices were read back. The ledger must be reconciled before
reapplying the SQL migrations.

This path stages real MT5 candles separately from Oanor. It is not a live
provider, does not alter master data, and does not call an MT5 close an
official SET close.

## Emergency Run A: native one-file-per-symbol export

Keep all seven original files under the dated raw folder (ignored by Git):

```text
data/raw/mt5/2026-09-28/
  ADVANC_M1_*.csv
  KBANK_M1_*.csv
  BBL_M1_*.csv
  KTB_M1_*.csv
  SCB_M1_*.csv
  TRUE_M1_*.csv
  TTB_M1_*.csv
```

Run A accepts MetaTrader's per-symbol tab-delimited format with headers
`<DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> <TICKVOL> <VOL> <SPREAD>`.
The symbol is mapped from the exact filename prefix; the source file itself is
never edited. Incremental files may use the same `SYMBOL_M1_...csv` prefix.
Identical overlap rows are deduplicated for calculation and counted; conflicting
rows make that symbol invalid rather than silently choosing a version.

```sh
python3.11 scripts/replay_mt5.py \
  --input-dir data/raw/mt5/2026-09-28 \
  --trading-date 2026-09-28 \
  --source-timezone Asia/Bangkok \
  --output-dir outputs/predictions/2026-09-28
```

Run A writes exactly eight local Task 2/3 ledger slots and a manifest. It never writes
Supabase and never calls a final model before the required cutoff. These native
files contain no timezone field: the specified timezone is recorded as an
interpretation from the export setting, not as verified source metadata.

## Accepted schema

The separate staging importer accepts canonical CSV UTF-8 or Parquet with
these exact case-insensitive columns:

```text
symbol,timeframe,timestamp,timezone,open,high,low,close,volume
```

Optional columns are `timestamp_role`, `source_symbol`, and `tick_volume`.
Use exact symbols `ADVANC, KBANK, BBL, KTB, SCB, TRUE, TTB`; no suffix mapping
is guessed. Timeframes are `1m`/`M1` and `30m`/`M30`.

`timestamp` must be ISO-8601 and minute-aligned. Supply `timezone` as an IANA
name such as `Asia/Bangkok` for naive timestamps. The importer never guesses
whether a timestamp marks the start or end of a bar: pass the role explicitly.

```sh
python3.11 scripts/import_mt5.py data/raw/mt5/2026-09-28_mt5_set.csv \
  --timestamp-role open --dry-run
python3.11 scripts/import_mt5.py data/raw/mt5/2026-09-28_mt5_set.csv \
  --timestamp-role open
```

The first command performs every validation without writing Supabase. The
second uses the additive `manual_market_bars` staging table after migration 007
has been applied. Re-running the same file upserts its own provider key and
cannot overwrite Oanor observations or candle tables.

## Task readiness from one MT5 export

| Task/timing | Minimum manual MT5 input | Additional non-MT5 requirement |
|---|---|---|
| Task 2 intraday | — | BLOCKED: handoff requires a production refit |
| Task 2 next-day | Valid canonical 30m bars through 15:30 for ADVANC and KBANK | approved lagged official-close history; MT5 is not substituted for it |
| Task 3 intraday | True complete 1m OHLCV, SET session, no contract-breaking gaps | 20 prior official closes |
| Task 3 next-day B0 | Complete SET-window 1m bar ending exactly 15:59 | none; recorded as `prediction_source=baseline`, not model accuracy |

After import, rehearse all eight active slots without writing:

```sh
PYTHONPATH=. python3.11 -m src.live_fetcher.operations.predict_once \
  --input-source mt5_manual --origin-date 2026-09-28 --as-of 2026-09-28T17:05:00+07:00 --dry-run
```

Remove `--dry-run` only after reviewing the report. Every unavailable contract
creates a `BLOCKED` record with null output; no neutral label or latest price is
invented as a fallback. A valid prior prediction from the same input source may
still be reused as explicit `FALLBACK`.

Dry runs are labelled `execution_mode=REPLAY`. A persisted run using
`--input-source mt5_manual` is labelled `execution_mode=MANUAL_RECOVERY`; it
does not become a live-provider run because it writes prediction rows. These
values and the run ID are stored in prediction `input_quality_details` and the
returned slot manifest. Neither mode contributes to `REAL_MODEL` accuracy,
including when a peer model produces the row. That population is limited to
healthy, audited `peer_model` predictions from `execution_mode=LIVE`.
