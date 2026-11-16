# v8 design research — 2026-10-20

Three questions asked by Big before designing v8.2: (1) can ML/CNN beat HAR at next-day volatility, (2) what does
evidence say about CNNs on price images / spectrograms, (3) how to do two-stage models and tuning under walk-forward.
"Read" = full-text passages seen via the research index. "Abstract" = abstract only. 2026 arXiv items are preprints.

## 1. ML / CNN vs HAR for next-day volatility

| Paper | Status | Finding that matters for v8 |
|---|---|---|
| Audrino & Chassot, "HARd to Beat" (arXiv 2406.08041) | read | 1,445 stocks: a HAR re-estimated **daily** on a 2.5–4 yr window beats tuned lasso/RF/GBM/FNN (RV + VIX only). Studies where ML wins mostly used a weak HAR fitting scheme (e.g. stride 250). |
| Christensen, Siggaard & Veliyev (JFEC; arXiv 2601.13014) | read | DJIA stocks: shallow NN beats HAR by ~5% MSE at 1 day with minimal tuning; LogHAR is the strongest HAR; gains grow with extra predictors. NN used a fixed (not rolled) window. |
| Reisenhofer, Bayer & Hautsch, HARNet (arXiv 2205.07719) | read | Dilated-conv net **initialised to equal the fitted HAR**, trained with **QLIKE**: stable and beats HAR on QLIKE/MSE/MAE. Random init + QLIKE is unstable (training error far above HAR in all 10 runs). |
| Moreno-Pino & Zohren, DeepVol (QF 2024; arXiv 2210.04797) | read | Dilated causal conv on **raw intraday returns**, QLIKE loss, NASDAQ-100 pooled. Best: **5-min sampling, 1-day receptive field**; adding past RVs did not help. Beats HAR/HEAVY on most metrics. |
| Zhang, Zhang, Cucuringu & Qian (arXiv 2202.08962) | read | Pooling stocks ("universal" model) + a market-vol proxy improves NN volatility forecasts; works on unseen stocks. |
| Lian et al. 2026 (arXiv 2610.03019) | read (preprint) | HAR → residual-only LSTM is **worse** than both HAR and plain LSTM on all 5 assets: a strong first stage does not make a useful input for the second. |
| TSFM vs HAR (arXiv 2607.05291) | abstract (preprint) | Most short-horizon "gains" over Log-HAR vanish after Mincer–Zarnowitz recalibration (they were scaling, not information). |

## 2. CNNs on price images / spectrograms

| Paper | Status | Finding |
|---|---|---|
| Jiang, Kelly & Xiu, "(Re-)Imag(in)ing Price Trends" (JF 2023) | read (copy of paper) | CNN on OHLC **chart images** predicts the **sign** of future returns (cross-entropy). Works on the whole US panel (millions of images); BN, Xavier init, early stop, 5-run ensemble. Patterns transfer to other markets. Training/validation split is random 70/30 inside the training years (panel), not something to copy for one stock. |
| Wavelet-image CNN, S&P 500 up/down (arXiv 2008.06042) | abstract | Weak evidence; classification from morning wavelet images. |
| Other "CNN on candlestick / spectrogram" papers | abstract | Mostly single stock, reported accuracies of 90%+, no forward test. Not usable as evidence. |

**No credible paper found where a spectrogram → CNN predicts next-day return direction for one stock.** Credible
image evidence (JKX) needs a large panel; credible intraday-CNN evidence (DeepVol) targets volatility.

## 3. Walk-forward, two stages, tuning

| Source | Status | Finding |
|---|---|---|
| "The Impossible Trinity of Time-Series Validation" (arXiv 2609.29530) | read (preprint, theory) | Expanding walk-forward is the causal Pareto frontier. Gaps = label horizon H + c·τ (c ≈ 2–3, τ = dependence half-life; vol clustering is long) — needed when training data lies after the test; with walk-forward only H is required. Tuning must be **nested**, with an outer segment never used for selection. **Deflate the best of N configs at σ·√(2 ln N)**. Report per-fold score vs training size, not only the average. |
| Same HARd-to-Beat paper | read | Re-estimation frequency matters more than window length; compare models at equal fitting effort or report both. |

## Implications for the v8 design (proposals, not locked)

1. HAR baseline must be fitted fairly: log-HAR, re-estimated every day (cheap), window chosen in the tuning segment.
2. Stage 1 CNN: output = log-HAR forecast + g(image), with g's last layer zero-initialised (starts equal to HAR), loss QLIKE. Replaces the earlier "Gaussian NLL from scratch" idea.
3. Add a raw-sequence control (5-min returns of day t, 1-D causal conv, DeepVol-style) next to the spectrogram: tells whether the spectrogram transform loses information. Spectrogram stays (professor's requirement).
4. Stage 2 always sees F0 + the stage-1 output, never a residual alone (2610.03019).
5. Stage-1 features for stage-2 training rows come from walk-forward fits too (strictly causal), not block cross-fitting.
6. Pooled training across stocks is the evidence-backed way to make CNNs work (JKX, Zhang et al.) → v8.2c moves up if peer 1m/5m data exists.
7. Tuning: nested; tuning segment and confirmation segment separate; report all N configs and the deflated best.
8. Report Mincer–Zarnowitz slope/intercept for every model (scale vs information).
