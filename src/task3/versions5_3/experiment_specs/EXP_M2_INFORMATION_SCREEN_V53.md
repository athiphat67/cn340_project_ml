# EXP M2 — v5.3 Information Screen

Status: registered before v5.3 M2 fitting; owner approved M2 on 2026-09-26.

## Frozen comparisons

Use the frozen v5.3 T1_GAP target for both symbols, seven ordered F0 features, 1,118
origin/target pairs, four availability-purged folds (740 OOF rows), B0 from M1,
and the Ridge/ExtraTrees anchors and seeds in `phase0_v53.yaml`. All comparisons
score next-session raw close in price space on identical pairs. Do not reuse any
v5.2 score or selected information set. No source acquisition, new features, basket
search, imputation, row deletion or parameter tuning is authorized.

## Source readiness

Re-audit the delivered daily panel and all delivered 1m/5m peers on the frozen
v5.3 origins. Verify input SHA-256, physical development bounds, schema, PIT
quality, 5m reconciliation, per-date coverage and date-only final computability
attestation. The earlier contract is provenance; a v5.3 verdict is derived anew.
The SET index, macro and text branches remain NOT_TESTABLE without delivered
approved inputs. Any incomplete source is DATA_UNAVAILABLE, never a negative
scientific result. Daily features use only t-1 and earlier; intraday uses complete
SET-window bars with bar_end <= 15:59 on t. Peer close is never a label.

## Ladders and budget

The daily order is D0_PARENT, D1D_MKT_DAILY, D2D_SECTOR_DAILY, D3_LIQ.
Each challenger adds its declared block to F0 and compares with the current
promoted champion, starting at D0. Sector members are exactly the lists in
`phase2_v53.yaml`. Daily market is the full delivered non-target panel.

The intraday order is E01_D0, E02_MARKET, E03_MARKET_SECTOR,
E04_MARKET_SECTOR_PEERS. E02 adds a composite of all eligible delivered peers;
E03 adds the eligible declared sector composite; E04 adds individual sector
peer transforms. Each available rung compares with the adjacent available
parent and also reports comparison with E01. At least two members are required
for a market or sector composite. Missing sector branches terminate as
DATA_UNAVAILABLE. All available rungs run even if the parent fails promotion.

There are at most four IDs per ladder, two anchors, two symbols and four folds.
Run the same fixed configuration twice for determinism. Supporting paired
block bootstrap (90%, 2,000 repeats, 10-session blocks, seed 340) and DM-HAC
(lag 10) do not override the primary gates.

## Decision and exit

Gate A versus the declared parent requires >=2% pooled RMSE improvement in
both anchors, >=3/4 fold wins in each, no fold >5% worse and pooled MAE no
more than 1% worse. Gate B requires an anchor to beat B0 pooled RMSE. Both
pass = PROMOTE; one passes = PARK; neither = REJECT. An integrity failure is
FAIL. Freeze a per-symbol information set only after the owner accepts the
recorded decisions; until then, M2 is AWAITING_ACCEPTANCE and M3 is blocked.

Hard checks include input pins, exact pair/fold keys, source contracts, finite
matrices/predictions, full coverage, parent reproduction against v5.3 M0/M1,
PIT metamorphic checks, train-only scaling, no sealed reads and identical
numerical artifacts on the second run. Keep source audit, predictions, metrics,
coverage, comparisons, diagnostics, timing, verification and run manifest.
