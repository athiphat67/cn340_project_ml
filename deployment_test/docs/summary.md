# Deployment feed-test summary

Status: `PRECHECK_OK` / `OK`

## Run metadata

- Date / market session: 2026-09-03 / live 20-minute wall-clock fetch run
- Git commit: working tree (no commit created)
- Python version: 3.11 environment
- Oanor subscription/product observed: SET API Free subscription active
- Config used (without secret):

## Entitlement result

| Symbol | Oanor REST quote | WebSocket | Notes |
|---|---|---|---|
| ADVANC | `PRECHECK_OK` | out of scope | returned in same batch response |
| KBANK | `PRECHECK_OK` | out of scope | returned in same batch response |

## Freshness and quality

| Symbol | Latency range | Data delay range | Unique minutes | Poll duplicates | Candles |
|---|---:|---:|---:|---:|---:|
| ADVANC | 475–779 ms | -0.019–0.236 sec | 20 | 0 | 1 |
| KBANK | 475–779 ms | -0.019–0.236 sec | 20 | 0 | 1 |

Fetcher sample: 1 preflight request and 20 successful batch requests using the wall-clock
schedule at second `03`. The run produced 20 consecutive source minutes per symbol with no
same-minute poll duplicates. Both symbols had identical source timestamps on every batch and
each produced one completed candle for `16:10–16:20 Asia/Bangkok`.

The small negative minimum data delay (`-0.019 sec`) is a local/provider clock difference at
millisecond scale, not evidence of future market data; production should keep machine time
synchronized and monitor this field.

The sample is useful for correctness but is not enough for a production latency percentile;
collect a full trading session using the new wall-clock scheduler before final cutoff approval.

## Failure and fallback

- Retry result: not triggered during the successful fetch run
- Fallback policy: `FALLBACK` is valid only when that symbol has a completed cached candle
- Behavior when no completed candle exists: `FAILED` for that symbol (covered by unit test)

## Decision

- Recommended fetch/snapshot time: wall-clock `xx:xx:03` Asia/Bangkok
- Go / no-go for Oanor SET API: Conditional go for continued evidence collection; not yet ready for production
- Required follow-up: collect a full-session wall-clock sample, verify quota, candle completeness,
  per-symbol readiness, and approved fallback age
