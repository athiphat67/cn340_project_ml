# Settrade Open API 1-minute history trial

This is a local, read-only experiment for measuring the oldest 1-minute candles
that Settrade Open API returns for a symbol. It does not release data into the
master dataset or make the source an approved training source.

## Setup

Use Python 3.11 and install the optional SDK:

```bash
python3.11 -m pip install -r src/data_ingestion/requirements_settrade_intraday.txt
```

Set the credentials in the shell environment. Do not paste them into source
files or commit a `.env` file:

```bash
export SETTRADE_APP_ID="..."
export SETTRADE_APP_SECRET="..."
export SETTRADE_BROKER_ID="..."
export SETTRADE_APP_CODE="..."
```

The SDK reads `~/settradesdkv2_config.txt`. Create it before running the script
so importing the SDK does not create it implicitly:

```text
environment=prod
clear_log=30
```

The SDK also writes its own logs under `~/settradev2_log/`.

## Run

Fetch the project symbols (or pass any supported symbol) using 1-minute bars:

```bash
python3.11 scripts/collect_settrade_1m.py --symbol KBANK --symbol ADVANC
```

The script requests successive seven-calendar-day ranges, walking backward from
now. It stops at the requested `--start-date` (default `1970-01-01`), after
eight consecutive empty ranges, or when the provider returns an error. Adjust
the bounds if needed:

```bash
python3.11 scripts/collect_settrade_1m.py \
  --symbol KBANK \
  --start-date 2010-01-01 \
  --chunk-days 7 \
  --empty-chunks 8
```

Each run writes SDK-decoded response JSON and a manifest under a unique
`data/raw/settrade_openapi_1m/` run folder. Deduplicated CSV files and the run
summary go under `outputs/settrade_openapi_1m/`; both generated locations are
ignored by Git. The manifest reports the oldest timestamp returned, not a
provider-guaranteed retention boundary. Timestamps are kept exactly as returned
by the SDK because the response timezone semantics have not yet been verified.

The request uses the SDK's `MarketData().get_candlestick` with interval `1m`
and `start`/`end` ranges. Settrade documents the historical candlestick method
in its [Open API reference](https://developer.settrade.com/open-api/api-reference/reference/sdkv2/python/market-historical-data/2_getCandlestick).
The maximum history, any server-side per-request limit, and symbol-specific
availability must be established from the returned data and API response.
