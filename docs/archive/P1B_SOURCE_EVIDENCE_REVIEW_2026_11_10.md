# P1b Source Evidence Review — 2026-11-10

This review reuses repository artifacts and one read-only Pi MT5 history probe. It does not change model weights, feature definitions, old predictions, or source policy. Prediction may continue through the approved `ols_atc` fallback while S50 parity is unresolved.

## Findings at a glance

| Topic | Established by current evidence | Still unresolved | Practical disposition |
|---|---|---|---|
| S50 / Pi MT5 | Pi demo terminal returned historical M1, M30, and D1 data for S50 contracts and `S50IF_CON`; the saved record includes raw files, receipt timestamps, and SHA-256 hashes. | `S50IF_CON`/individual contract roll history is not proven equivalent to TradingView `S501!`; M30 bars do not directly match the trained 16:15 and 16:45 endpoints. | Retrieval is no longer the blocker. Build custom endpoints from M1 and verify roll/date parity against the training series before routing production predictions to the S50 model. Keep `ols_atc` available. |
| Nikkei / HSI | The active model feature uses same-day daily `open` relative to prior close. Existing local Yahoo snapshots contain those opens and receipt times. Missing open currently becomes a zero-return feature in the builder. | Receipt time is not provider publication time. Existing snapshots do not sample continuously around 08:45–09:00, and the fetcher does not yet classify exchange holiday vs pre-open vs post-open missing data. | Do not block prediction globally. Record the actual field/path per run; mark substitution as experimental. Use exchange calendars and fetch observations to classify missingness. |
| Yahoo timing | Yahoo’s published delay table says Nikkei index data is delayed 30 minutes and Hang Seng index data 15 minutes. Exchange schedules imply nominal first-availability estimates around 07:30 ICT for Nikkei and 08:45 ICT for HSI. | Yahoo’s quote-delay disclosure is not an SLA for the yfinance daily-chart endpoint and does not establish when a daily `open` row is actually published. | Treat the estimates as fetch/retry guidance only. HSI has little margin before 09:00; use observed fetch receipts, not a hard gate or a claimed provider guarantee. |
| XD | SET calendar supports scoped no-event checks; SET and issuer pages provide official event/rights-benefit evidence. Existing local check covers ADVANC/KBANK for Nov 10–17, 2026. | It is not a historical complete ledger, does not cover prior-session XD logic for every replay, and was checked at 09:47 ICT, after the 09:00 deadline. | Reuse it only for its stated dates. For each prediction/replay, query target date and prior SET session and retain source, query bounds, receipt, event/announcement time, and amendments. |

## S50: data retrieval works; model parity remains

The existing package at [`outputs/s50_future_m1_delivery_20261019`](../../outputs/s50_future_m1_delivery_20261019/) proves that three individual S50 contracts (`S50Z26`, `S50H27`, `S50M27`) were exported with 72,121 M1 rows through 2026-09-04. In addition, the checkout has an imported raw `S50F27` M30 export covering 2026-10-29 through 2026-11-06 (64 rows) at [`data/raw/mt5_batch_e/.../S50F27_M30_202610291000_202611061630.csv`](../../data/raw/mt5_batch_e/f20ffe8c70788b5bb87c2f50e9c06b50958ff952e692ff13ddc0563e16dc65f2/S50F27_M30_202610291000_202611061630.csv). The latest read-only probe also has F27 M1 rows. So Z26/H27/F27/M27 evidence is already available locally as separate contracts/exports; this is a useful starting set, not a continuous series or a verified `S501!` roll map.

The new read-only Pi MT5 capture is [`outputs/local_fallback/s50_mt5_probe/20261110T121722228230Z/manifest.json`](../../outputs/local_fallback/s50_mt5_probe/20261110T121722228230Z/manifest.json). It records a connected Pi Securities demo account and successful requests for `S50IF_CON`, `S50X26`, `S50Z26`, and `S50F27` across M1/M30/D1. Raw epoch timestamps are preserved; the Bangkok wall-time interpretation is deliberately not written into raw bars. Across available overlap, M30 close exactly matches the last M1 close in all sampled intervals: `S50IF_CON` 184/184, `S50Z26` 184/184, `S50F27` 83/83. The `S50IF_CON` and `S50Z26` M1 probe files match row-for-row for the 5,000 captured observations. This verifies Pi timeframe close consistency and indicates that the continuous alias represented Z26 over this current capture window; it does not prove the alias’s historical rolls or TradingView parity. The M1 history includes late-session observations, so a custom 16:15/16:45 endpoint calculation is feasible when the needed bars exist.

This answers the retrieval question: **Pi MT5 history can be read; “no S50 data” is not the current root cause.** The remaining blocker is contract and feature parity:

- The trained source is TradingView `S501!`, a continuous contract. Individual Pi contracts cannot be substituted without matching which expiry was active on each historical date and any back-adjustment convention.
- Pi exposes `S50IF_CON`, but the current probe does not establish its historical roll rule or equivalence to TradingView’s continuous symbol.
- Pi M30 boundaries are on `:00`/`:30`; the bundle’s required values use 16:15 and 16:45 bar starts. Use M1-derived windows, then compare the exact values to a reference from the same dates.
- Same-day agreement between `S50IF_CON` and `S50Z26` is a useful diagnostic, not proof of historical roll parity.

The runtime bridge currently fetches eight equity symbols and does not request S50. That is an integration gap, but connecting the symbol alone would still not make the model input valid. The local MT5 evidence can now validate the ingestion and M1-to-M30 endpoint calculations; what is missing to close model parity is a daily `S501!` training/reference series spanning the switches. The `task3-v9` live bundle documents the exact feature formula and endpoints, while its local example `futures.csv` contains only a header and the deploy feature store/training source parquet are not present in this checkout. Next technical step: use the existing contracts and imported F27 file to derive endpoints, preserve contract ID/receipt/timezone, and compare against an authorized `S501!` export with chart adjustment settings. Until reference parity passes, retain the approved fallback and label the model actually used.

Official market session reference: [TFEX SET50 futures contract specification](https://www.tfex.co.th/en/products/equity/set50-index-futures/contract-specification). Continuous-contract switching and back-adjustment behavior are described by [TradingView’s roll method](https://www.tradingview.com/support/solutions/43000691027-how-is-the-switching-date-of-contracts-determined-in-continuous-futures/) and [back-adjustment setting](https://www.tradingview.com/support/solutions/43000685266-how-can-i-enable-backadjustment-for-continuous-futures/).

## Nikkei / HSI: exact model field and what a missing value means

The active v9 feature builder maps Nikkei to `^N225` (Tokyo) and HSI to `^HSI` (Hong Kong), and uses the daily **open** relative to the previous close. It does not need the current day’s high, low, or close for these features. If today’s open is absent, the builder substitutes a zero log-return feature. That keeps the model runnable but currently conflates at least three causes: the exchange has not opened, the exchange is closed, or the fetch/source did not return the field. The persisted prediction must therefore retain the actual input path and missingness reason; a later successful fetch creates a new run and must not rewrite the earlier result.

Verified local Yahoo archives for 2026-11-10 show first observed same-day open receipts at:

- `^N225`: 07:41:30.760 ICT.
- `^HSI`: 09:06:33.701 ICT.

At an earlier fetch, the Nov 10 row/open was absent. These are first-seen times in this machine’s fetch records, **not** provider publication timestamps. The record does not sample densely around 08:45–09:00, so it cannot establish an exact Yahoo publication delay on that date.

Yahoo’s published index delay table lists [Nikkei at 30 minutes and Hang Seng at 15 minutes](https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html). [JPX’s schedule](https://www.jpx.co.jp/english/equities/trading/domestic/01.html) opens at 09:00 JST (07:00 ICT); [HKEX’s securities schedule](https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market?sc_lang=en) opens at 09:30 HKT (08:30 ICT). Adding the displayed delays gives estimates of 07:30 and 08:45 ICT respectively. These are estimates from exchange open plus Yahoo’s stated quote delay, not a yfinance availability guarantee. The 09:06 HSI observation shows that a local fetch can miss the deadline even when the nominal estimate is 08:45; it does not prove the row was unavailable everywhere before 09:06.

Operational handling:

1. Keep prediction runnable with the approved model behavior when open is absent.
2. For each symbol and target date, store market session/calendar state, whether the open field exists, source timestamp if supplied, fetch start/receipt, and whether the feature was observed or substituted.
3. Classify a confirmed exchange holiday separately from pre-open and post-open missing/error using the JPX/HKEX calendars and fetch outcome. Do not infer a provider publication time from `received_at`.
4. Track first-seen only while the backend is observing. If the backend starts late, retain “not observed before startup” rather than inventing a timestamp.
5. Keep complete-input and substituted-input metric cohorts separate; do not silently upgrade an old run when data arrives later.

## XD: official source and current evidence scope

The repository’s [`XD_LEDGER_VERIFICATION.md`](../XD_LEDGER_VERIFICATION.md) records a submitted SET X Calendar query for ADVANC and KBANK, November 2026, checked 2026-11-10 at 09:47:34 ICT. It supports “no listed event in this scoped query for Nov 10–17” and the corresponding zero for that window, subject to rechecking before prediction. It cannot prove a pre-09:00 observation on Nov 10 or completeness of historical dates.

Use official sources according to their evidence role:

- [SET X Calendar](https://www.set.or.th/en/market/stock-calendar/x-calendar) for scoped listed event searches and dates.
- [SET rights-entitlement disclosure rules](https://www.set.or.th/en/listing/listed-company/simplified-regulations/disclosure/date-rights-entitlement-shareholders) for XD definitions and issuer disclosure obligations.
- [SET Reference Data Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf) for corporate-action reference data, including XD fields and stated update windows.
- [ADVANC rights & benefits](https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits) and [KBANK rights & benefits](https://www.set.or.th/en/market/product/stock/quote/KBANK/rights-benefits) for issuer-level event history, cross-checking event amounts and dates.

Existing issuer examples in the Final Spec (ADVANC 2026-08-19, THB 8.69; KBANK 2026-09-09, THB 2.00) provide positive-event evidence. For a historical proof set, query only dates needed by the prediction replay: target date and previous SET trading date, then retain event rows and a scoped no-event result for each symbol/date range. Reconcile amendments and avoid counting the same entitlement from multiple source pages. SET’s published reference-data update window is useful context but is not a guarantee that a given event was available to this local process at a particular receipt time.

## Evidence still needed to close P1b source acceptance

- **S50:** a `S501!` chart-data export for representative dates spanning contract switches, with chart timezone, bar convention, and back-adjustment setting; compare both endpoints and derived feature against MT5. No credential is needed for the check already performed. If export is unavailable, an authorized user can provide the data file.
- **Yahoo:** repeated local fetch observations around the relevant open and near 09:00 across trading days, plus explicit holiday/error state. This measures local first-seen availability, not provider publication time.
- **XD:** scoped target/prior-session event and no-event evidence passed into the actual prediction input snapshot, with amendment handling and receipt provenance.

These evidence gaps do not block local predictions or the approved `ols_atc` fallback. They only limit claims that the S50 model used a verified matching feature, that an external open was complete, or that an XD ledger is historically complete. Code inspection shows the interactive Manual Preview calls inference immediately with a requested-as-of snapshot; however, the separate one-click and LIVE-dispatch paths still contain fixed receipt/inference waits. The local-first submission deadline is now 09:30, but the “Fetch/Predict anytime” behavior is not complete across every dashboard path until those waits are removed or the gated path is retired. A live backend/browser run was not performed in this review.
