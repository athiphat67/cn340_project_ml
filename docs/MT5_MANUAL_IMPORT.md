# MT5 manual replay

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

Run A writes exactly twelve local ledger slots and a manifest. It never writes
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
| Task 1 intraday | True 1m bars through 15:45 for all 7 symbols | completed 7-symbol feature/close history and parity history |
| Task 1 next-day | — | BLOCKED: `preopen-v2` is development-only |
| Task 2 intraday | — | BLOCKED: handoff requires a production refit |
| Task 2 next-day | Valid canonical 30m bars through 15:30 for ADVANC and KBANK | approved lagged official-close history; MT5 is not substituted for it |
| Task 3 intraday | True complete 1m OHLCV, SET session, no contract-breaking gaps | 20 prior official closes |
| Task 3 next-day B0 | Complete SET-window 1m bar ending exactly 15:59 | none; recorded as `prediction_source=baseline`, not model accuracy |

After import, rehearse all twelve slots without writing:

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
