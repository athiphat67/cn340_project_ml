# Price-feature formula source verification

Verified 2026-09-06. This is method research only: no project price rows, old experiment outcomes, or model scores were read. Formula provenance does not establish predictive usefulness for Thai closing gaps. Window lengths, cutoff rules, missing-value handling and partial-day adaptations are v4 design choices, not findings of the cited sources.

## 1. Returns and cash distributions

[Eric Zivot, Introduction to Computational Finance and Financial Econometrics with R, chapter 1](https://bookdown.org/compfinezbook/introFinRbook/Return-Calculations.html), §1.2.2.2 equation (1.10), §1.2.3.1 equation (1.18), §1.2.3.2 equation (1.20), and §1.2.3.3:

\[
R_t=(P_t-P_{t-1}+D_t)/P_{t-1},\qquad
r_t=\log(1+R_t),\qquad
r_{a:b}=\log(P_b/P_a)\quad\text{when no intervening distribution applies}.
\]

For multiple dividend-adjusted periods, add the individual log total returns, rather than adding all dividends to the terminal price without a reinvestment convention.

Application to \(\log((O_d+D_d)/C_{d-1})\) is a **cash-dividend, unchanged-share-basis specialization** and an overnight-window adaptation. It is not a complete adjustment for splits, rights, stock dividends or mergers. The distribution must be effective for the interval and its amount/terms must have been available by prediction time; a missing corporate-action record is not proof of zero dividend. Do not add a cash dividend again to an already total-return-adjusted price series. \(\log(L/O)\), endpoint log returns, and summed daily log returns use the same return identity with project-specific endpoints.

## 2. Realized variance, volatility, and RMS are different

[Andersen, Bollerslev, Diebold and Labys, Great Realisations, Risk March 2000, p.105 and Optimisation pp.106–107](https://public.econ.duke.edu/~boller/Published_Papers/risk_00.pdf) gives the sum of squared intraperiod returns and discusses microstructure bias at high sampling frequencies. The article sometimes uses “realised volatility” for this sum; use explicit units in v4:

\[
RV_W=\sum_{i=1}^{n}r_i^2,\qquad
\operatorname{RVol}_W=\sqrt{RV_W}.
\]

[NIST Dataplot, Root Mean Square Error, Description](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/rms.htm) gives:

\[
\operatorname{RMS}_W=\sqrt{\frac1n\sum_{i=1}^{n}r_i^2}
=\operatorname{RVol}_W/\sqrt n.
\]

RMS is not centered sample standard deviation. Taking only contiguous one-minute returns inside allowed continuous-session segments, omitting overnight/lunch transitions, and requiring a coverage threshold are project choices. Missing observations change both the sampled process and \(n\); recording \(n\) does not correct missing-data bias. Neither estimator should be called full-day realized volatility when only a pre-cutoff window is observed. Finer sampling need not improve measurement because bid/ask bounce and stale trading can distort it.

## 3. Parkinson range variance

[Michael Parkinson (1980), The Extreme Value Method for Estimating the Variance of the Rate of Return, original paper hosted by CME](https://www.cmegroup.com/trading/fx/files/michael_parkinson.pdf), §III pp.62–63 and §V p.64, derives \(E[\ell^2]=4\log(2)D\Delta t\) and sets \(\ell=\log(H/L)\). For equal-duration intervals:

\[
\widehat{\sigma^2}_{P}=\frac{1}{4n\log2}\sum_{i=1}^{n}\log^2(H_i/L_i),\qquad
v_{P,W}=\frac{\log^2(H_W/L_W)}{4\log2}.
\]

The square root is a volatility-scale transformation, not the variance itself. A pre-cutoff application is a **partial-window range statistic**; do not claim its unbiasedness for the whole day or annualize without defining elapsed exposure. Parkinson's diffusion assumptions do not guarantee unbiasedness with jumps, overnight gaps, discrete observations, stale quotes or session interruptions. \((H-L)/L_{origin}\) is not Parkinson variance: it is a separate project normalization of a range.

## 4. OLS trend and goodness of fit

[NIST Engineering Statistics Handbook §4.4.3.1, LS for Straight Line](https://itl.nist.gov/div898/handbook/pmd/section4/pmd431.htm) gives:

\[
\widehat b=\frac{\sum_i(x_i-\bar x)(y_i-\bar y)}{\sum_i(x_i-\bar x)^2},
\qquad\widehat a=\bar y-\widehat b\bar x.
\]

[scikit-learn model evaluation, R² score](https://scikit-learn.org/stable/modules/model_evaluation.html#r2-score-the-coefficient-of-determination) defines:

\[
R^2=1-\frac{\sum_i(y_i-\widehat a-\widehat b x_i)^2}{\sum_i(y_i-\bar y)^2}.
\]

Setting \(y_i=\log P_i\) and \(x_i\) to elapsed clock minutes produces log-price slope per minute: this is a project feature application of ordinary least squares. Use actual timestamps, not row positions when minutes are missing. A local price-on-time fit is not a supervised fit to closing-gap labels, but all its input times still must satisfy the cutoff. Constant prices make the mathematical \(R^2\) undefined; setting it to zero, leaving it missing, or a software library's finite-value replacement are different policies. Do not inherit a library default silently. Two nonconstant observations yield perfect in-window linear fit and carry little trend-stability information; minimum coverage is a separate gate.

## 5. Rolling means, standard deviation and z-scores

[NIST §7.2.3, Test statistic](https://itl.nist.gov/div898/handbook/prc/section2/prc23.htm) gives sample standard deviation. [SciPy zscore API](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.zscore.html) specifies the standard-score operation and configurable degrees of freedom:

\[
\bar x=\frac1n\sum_i x_i,\qquad
s_x=\sqrt{\frac{\sum_i(x_i-\bar x)^2}{n-1}},\qquad
z(x_*)=(x_*-\bar x)/s_x.
\]

Use `ddof=1` when claiming this sample-SD formula; SciPy defaults to `ddof=0`. A rolling past-price or past-gap reference sample, its exact calendar dates, and whether the current value belongs in that sample are project choices. Zero SD gives an undefined z-score; no arbitrary epsilon is implied by the source. Daily closing-gap lags and rolling moments are standard lag/summary operators applied to a project-specific target: they require each historical label's actual availability and must never include the current day's closing gap. Do not skip an unavailable calendar day and silently expand the reference window farther into the past.

## 6. Range normalization and price location

[Tulip Indicators official Stochastic Oscillator formula documentation](https://tulipindicators.org/stoch), Calculation, specifies raw fast-%K as \(100(C-L_n)/(H_n-L_n)\), before smoothing. Thus:

\[
\operatorname{location}_W=(P_{end}-L_W)/(H_W-L_W)
\]

is unsmoothed fast-%K divided by 100 with a project-defined window. Do not call it the full slow stochastic oscillator. The value is undefined at \(H_W=L_W\); choosing 0.5 is a project convention, not the displayed source equation. \((H_W-L_W)/P_{end}\) uses a standard range and project-specific price normalization; document it as such rather than asserting a named estimator. Source support for these calculations is not evidence for a particular lookback or a trading signal.

## 7. Minimal formula and causal checks for the registry

- Returns: identical positive endpoints give zero; a 100-to-99 price move plus cash dividend 1 gives zero total return under the stated no-split convention; combining consecutive log returns must telescope in a no-distribution example.
- Volatility: returns \((a,-a)\) give RV \(2a^2\), RVol \(\sqrt2|a|\), RMS \(|a|\), sample SD \(\sqrt2|a|\). These quantities must not be aliased.
- OLS: \(\log P=2+0.01t\) gives slope 0.01 per minute and R² 1; flat-price R² must take only the explicitly declared undefined-value path.
- Location: a valid endpoint at the low/high gives 0/1; flat range must trigger the declared convention and flag.
- All windows: insert, mutate or remove data after the row cutoff without changing the feature; revise a historical record only after its recorded availability and ensure earlier features do not change.
- Rolling state: independently enumerate expected calendar dates, label vintages and raw inputs in hand-computed fixtures. Compare exact index membership as well as floating-point values; numeric agreement can hide use of future rows.
