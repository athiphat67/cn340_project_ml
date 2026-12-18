# Historical order-book data status

## Current status

The public official SET Tick Data sample was downloaded and pinned as:

```text
data/processed/task1-minute-controlled-v1/reference_specs/SET_Tick_Data_Sample_File.zip
SHA-256: 9f1b14208eb7b2903ac40aa481d5b7e09820775536dfddcc24efbad9b482e396
```

Official references used for the protocol are the SET
[Tick Data service](https://www.set.or.th/app/online-data/tick-data?lang=en),
[trading hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours),
and [opening/closing-price calculation](https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation).

The reusable parser in `set_tick_sample.py` reads the nested JSON-lines feed,
resolves instrument/order-book IDs, applies insert/change/delete book events,
tracks trades and market state, and snapshots the reconstructed book at 15:45
and 16:34:59. It recognises the documented ATO/ATC sentinel price as a market
order: quantity contributes to the auction book while sentinel prices are not
treated as executable numeric best prices.

The 2023-04-03 sample passed:

- zero JSON parse errors;
- zero invalid book updates;
- zero crossed cutoff snapshots;
- ten price levels observed for both ADVANC and KBANK;
- PRE-CLOSE equilibrium messages captured at 16:34:59.

Outputs are
`data/processed/task1-pooled-flip-v3/set_tick_sample_features.csv` and
`set_tick_sample_audit.json`.

## Why training has not used these fields

The official public file is one sample day. It validates schema and parser
logic but cannot support walk-forward estimation or an Accuracy claim. Full
historical tick/order-book delivery requires entitlement/subscription and was
not available in the supplied archives. No purchase, account action, or
external message was made.

The V3 pilot did not pass its predeclared statistical gate for committing to a
full paid history. If acquisition has material cost, obtain a limited trial
covering many sessions first, validate completeness/reconstruction, and agree
the commercial decision separately. The one-day public sample is not that
trial.

## Acquisition contract for the next registered experiment

Request historical data for ADVANC and KBANK covering the locked Development
period, preferably with BBL/KTB/SCB/TRUE/TTB as pooled auxiliaries. Require the
official schema/version, timezone, trading-state codes, corrections/cancels,
sequence rules, corporate actions, and official unadjusted close.

Before training, perform these gates:

1. Pin every source file by SHA-256 and verify archive CRC.
2. Prove monotone event/sequence reconstruction per channel and quantify gaps.
3. Replay book events and reject impossible deletes, negative quantities, and
   crossed regular-session snapshots unless explicitly explained by protocol.
4. Reconcile reconstructed trades/close against the official daily reference.
5. Freeze 15:45 feature availability and isolate all post-cutoff auction fields.
6. Register one Development experiment before inspecting its outer scores.

Candidate mathematical features are top-level and multi-level imbalance,
microprice, queue-weighted microprice, signed order-flow imbalance,
cancel/add pressure, trade imbalance, spread/depth curvature, order-book slope,
resiliency after depletion, and—only for a separately timed PRE-CLOSE
experiment—indicative equilibrium price distance/parity and matched/unmatched
auction volume. No post-15:45 value may enter the 15:45 model.
