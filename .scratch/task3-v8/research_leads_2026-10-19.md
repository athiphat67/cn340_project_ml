# v8 research leads — 2026-10-19

Source: open-access paper index (arXiv / PMC) + two reports in ~/Downloads. ScienceDirect (Thammasat login) blocks the
built-in browser (CPE00001), so nothing paywalled has been read yet. "Read" = full text passages seen; "abstract" = abstract only.

## A. Rank-1 direction (TFEX after the SET close)

| Paper | Status | Why it matters |
|---|---|---|
| PLOS ONE 2024, "The price continuity, return and volatility spillover effects of regular and after-hours trading" (doi 10.1371/journal.pone.0299207, PMC10927114) | abstract only (full text not in index) | TAIFEX regular vs after-hours session, bivariate EGARCH. Says regular session often sets the after-hours range and after-hours changes "can inform regular trading decisions". Closest analogue to the 16:40–16:55 idea. Check: does it forecast the NEXT regular session, or only describe spillover? |
| Multi-market intraday lead-lag, spot/futures/options (Comput Econ 2022, PMC9107071) | abstract only | Cross-market evidence that futures lead; useful as a prior against Judge & Reancharoen (2014) |

Still unverified: Judge & Reancharoen 2014, Songyoo 2012 (both need the library login).

## B. Rank-3 direction (investor-type flows)

arXiv 2512.18648 (Korean market, 2020–2024) — read. Foreign net buy / traded value predicts next-day return, t = 16.35,
R² only 0.27–0.52 %, no sign reversal at 5 and 20 days. Individual flow is contrarian (negative).
Caveats: Fama–MacBeth pooled over 2,439 stocks, so t is huge while R² is tiny; no out-of-sample test seen; flows are
published after close, so timing vs a 17:00 forecast must be checked (same issue as NVDR).
arXiv 2601.07131 — abstract: same data, simple normalised-flow linear model (Sharpe 1.30) beats an ICA-wavelet-LSTM (Sharpe 0.07).
arXiv 2601.05716 — abstract: authors say in-sample flow regularities "do not generalize reliably" out of sample.
=> Use as a design hint (normalise flow, keep the model linear), not as evidence of an edge for two stocks.

## C. Evaluation protocol (nested models vs B0)

arXiv 2008.08387 (Pitarakis-type MSE-spread test for nested models) — read. Confirms DM is severely undersized when nested
and CW has similar power to the new statistic across DGPs. Practical reading for v8: CW one-sided is the right primary test;
the new statistic is an optional extra, not a replacement.
Also: arXiv 2312.16099 (encompassing test, multi-step), 2302.02866 (many predictors, MSE-based global null). Abstract only.

## D. Other

- arXiv 2507.04481 "Does Overnight News Explain Overnight Returns?" — abstract: news topics explain overnight vs intraday returns; relevant to the pre-open track (rank 4), not the main track.
- arXiv 2504.07855 "Foreign Signal Radar" — abstract: lagged foreign-market returns predict some US stocks out of sample; price discovery slower for emerging / low-coverage markets. Supports the overnight US/Asia feature idea.
- arXiv 2610.06948 "Opening-Price Shortcut" — abstract: warns that once opening information is included, models collapse to extrapolating open direction. Same shortcut risk applies if any 16:40+ feature is near-collinear with C_t.
- Closing-auction reversal (ranking 2): index returned only microstructure papers on European auctions (arXiv 2012.10145, 2003.10353, 2401.06724). No new evidence on the 14 % / 23 % / 24 % overnight-reversal figures; Bogousslavsky & Muravyev (JFM 2023) still needs the library.

## Errors in the two downloaded reports (to fix before citing)

1. Front-Tier report, Caveats: attributes arXiv 2606.27100 to Rahimikia et al.; the v8 report says Noguer i Alonso & Franklin.
2. Front-Tier sources [69] (Chen, Wang & Zhong PBFJ 2024) links to an LQ45 Indonesia article; [38] also points to an unrelated page. Re-find the originals.
3. Chronos-small R² differs between reports (−0.59 % vs −3.18 %); likely different windows, not checked.
4. Report v8 effect sizes in its rank table are the authors' guesses, not results.

## Needs the library login (ScienceDirect/Wiley/Springer), in priority order

1. Judge & Reancharoen 2014 (PBFJ) — lead-lag Thailand
2. Bogousslavsky & Muravyev 2023 (JFM) — closing auction reversal numbers
3. Clark & West 2006/2007 (J Econometrics) — exact adjusted-loss formula
4. Cakici et al. 2023 (JEDC) — Thailand rows
5. Likitapiwat & Johnson 2016, Phansatan et al. 2012 — NVDR / investor type
6. Full text of the TAIFEX after-hours paper (PLOS ONE is open access; try the journal site)
