# Additional data: verified opportunity, not an accuracy promise

Reviewed on 2026-09-07. No account was created, subscription purchased, paid history downloaded, or message sent. The two user ZIPs and existing normalized inputs contain no verified intraday queue sizes or exchange aggressor-side tape suitable for these features.

## Source actually checked

[SET SMART Marketplace Tick Data](https://www.set.or.th/app/online-data/tick-data?lang=en) offers trading ticker, bids/offers and indices. SET history is advertised from September 2012, with website/API delivery. The stated license is personal/internal use; redistribution needs separate permission. Full historical access requires the relevant entitlement, which is not available in this workspace.

The public [SET format archive](https://media.set.or.th/set/Compression/2022/Jul/01_1_Tick_Data_EMAPI_Specification.zip) was downloaded and passed ZIP CRC validation. It contains older EMAPI documentation and an ITCH specification labeled for 2023-05-08 onward. Inspection used text extraction, not rendered table-layout verification. No parser was declared production-ready on this basis.

ITCH V1.0 pages 2, 4–5, 18–19 and 22 specify timestamp and price precision metadata, incremental price-level updates with side/quantity/action, and trades with aggressor and cancellation information. Book levels must be reconstructed in message order, including multi-level deletions. A trade's execution time and its message time can differ; cancellation records retain the original execution time. An as-of dataset therefore must not backdate a later correction into an earlier feature snapshot.

The older and newer formats need separate ingestion adapters if requesting 2021 onward. Daily symbol/book-ID mapping and raw-price precision must be retained. A historical file's publication after market close is not itself evidence that its underlying events were unavailable in real time, but contemporaneous availability must be demonstrated before live claims.

## Minimal acquisition request, ready for the data owner

Ask SET or a licensed provider for ADVANC and KBANK ordinary shares on the main board, ideally all Development dates 2021-01-04 through 2026-06-11. Do not request sealed outcomes as part of feature selection. Supply the following requirements:

1. Trades and bids/offers, session/halt states, instrument mapping, tick-size/precision tables, and corporate-action reference information. Preserve raw, unadjusted prices.
2. Sufficient opening snapshots and all preceding book updates to reconstruct state correctly; a file sliced only to 15:00 can be unusable without a valid snapshot. Features use trailing 5/15/30 minutes ending at 15:45.
3. Event/message time in documented timezone and resolution, message ordering/sequence when available, and recipient/arrival time if recorded. Explain timestamp conversion and historical corrections.
4. Trade price, quantity, execution time, identifier, source/type, aggressor side, and new/cancel action. Auction, negotiated/off-hour and continuous trades must remain distinguishable.
5. Bid/ask levels, quantities, update action and deletion count, maximum depth, and recovery/snapshot rules. Explain dropped packets or missing historical intervals.
6. Confirm coverage by date and symbol, quote/depth entitlements, historical storage/model-training rights, and live feed availability for the same fields. Provide a small pre-sealed sample with field dictionary before a purchase decision.

No price estimate is invented here; the publicly retrieved page did not expose a reliable quoted total for the requested history.

## Small predeclared feature family to test after the source passes audit

Let best bid/ask be `b,a`, associated displayed quantities `B,A`, legal tick size `s`, and ordered valid trade quantities `v_i` with exchange aggressor signs `d_i`. Treat zero denominators, market-price sentinels, crossed/empty books and stale observations explicitly as invalid/missing; do not turn them into plausible prices.

| Proposed feature | Formula | Information added beyond OHLC |
|---|---|---|
| Spread in ticks | `(a-b)/s` | Cost/liquidity at the decision time |
| Best-level imbalance | `(B-A)/(B+A)` | Relative displayed demand/supply |
| Depth imbalance, first k levels | `(sum B_j - sum A_j)/(sum B_j + sum A_j)` | Liquidity beyond the best quote |
| Weighted-mid displacement | `((a*B+b*A)/(B+A) - (a+b)/2)/s` | Quantity-weighted quote pressure; a heuristic, not a calibrated efficient price |
| Signed trade imbalance | `sum(d_i*v_i)/sum(v_i)` | Actual exchange-reported aggressor flow |
| Quote-event OFI | Sum of bid additions/removals minus ask additions/removals, with best-price-change accounting | Flow of supply/demand rather than only net price movement |
| Quote age and recovery flags | Time since last valid state; sequence-gap indicators | Whether the above measurements are trustworthy |

For best-quote event `n`, a conventional OFI contribution is

`e_n = 1[b_n >= b_(n-1)] B_n - 1[b_n <= b_(n-1)] B_(n-1) - 1[a_n <= a_(n-1)] A_n + 1[a_n >= a_(n-1)] A_(n-1)`.

Sum only events actually available by cutoff, optionally normalize by prior-window mean depth. This is a proposed hypothesis for this task, not an implemented feature in the current model. [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402) study short-term price impact of order-book events; their findings do not establish predictability of Thai closing-price parity or 80% accuracy.

## Acceptance before any new experiment

Reconstruct and validate a small pre-sealed sample against vendor snapshots, confirm timezone/price units, reconcile trade corrections without future leakage, and compare raw daily close references. Freeze candidate formulas and a limited search budget before rerunning chronological comparisons. Keep the current target and cutoff. If the improvement is not reliable, retain that negative result; do not repeatedly inspect Test or change the prediction question to manufacture 80%.
