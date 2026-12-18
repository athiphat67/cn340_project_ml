# Yahoo vs Pi MT5 overlap check (2026-12-11)

For the Task 3 owner. It supports contract `yahoo_with_mt5_history` in
[LIVE_PREDICTION_CONTRACT.md](LIVE_PREDICTION_CONTRACT.md#merged-bar-history-source-yahoo_with_mt5_history-2026-12-11).

## Data

- Local Local-First database, ADVANC and KBANK.
- Overlap: 2026-11-12 to 2026-11-16. Daily rows compare the two days that have a Pi D1 row: 2026-11-12 and 2026-11-13.
- Pi MT5: latest revision per bar. Yahoo: `market_bars_1m_latest`, retrieved on 2026-12-11.

## Minute bars (regular sessions)

| Symbol | Matched bars | Close equal | Yahoo / MT5 total volume | Per-bar volume equal |
|---|---:|---:|---:|---:|
| ADVANC | 879 | 100% | 0.995 | 8% |
| KBANK | 882 | 100% | 0.994 | 7% |

- Prices agree exactly.
- Total volume agrees within 1%.
- Yahoo puts the same volume into different minutes, so per-bar volume rarely matches.

## Daily bars: Pi D1 vs Yahoo aggregated from 1m

| Symbol | Day | Open D1/Y | Low D1/Y | Close D1/Y | Volume Y/D1 |
|---|---|---|---|---|---:|
| ADVANC | 11-12 | 343 / 343 | 340 / 340 | 343 / 343 | 0.84 |
| ADVANC | 11-13 | 342 / 343 | 341 / 341 | 342 / 343 | 0.75 |
| KBANK | 11-12 | 245 / 244 | 243 / 243 | 246 / 247 | 0.84 |
| KBANK | 11-13 | 247 / 249 | 246 / 249 | 254 / 254 | 0.81 |

Yahoo 1m has no pre-open or closing-auction bars, and this causes three differences:

- Open comes from the 10:00 bar.
- Close is the last continuous-session trade, not the closing-auction price. It can be off by one tick.
- Volume is about 75–85% of the official volume.

## Effect on Task 3 v9 features

- `vol_prev = log(V / 20-day mean)`: while the window still mixes MT5 days (full volume) and Yahoo days (about 80% of volume), each Yahoo day reads about −0.2 lower. This shrinks once all 20 days are Yahoo days.
- `on_prev`, `id_prev`, `atc_push`: open and close can each be off by about one tick. For Yahoo days `atc_push` is about 0, because the continuous close stands in for the auction close.
- KBANK `peer_prev` uses peer closing-auction bars. Yahoo days have none, so this feature is missing for those days.

## Recommendation

For Yahoo days, take daily OHLCV from the Yahoo daily series of `ADVANC.BK` and `KBANK.BK`, which includes the auctions, instead of aggregating 1m bars. This should close the volume, open and close gaps. It needs a short follow-up check.
