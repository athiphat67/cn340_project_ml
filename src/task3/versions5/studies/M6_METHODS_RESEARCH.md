# M6 methods research — ablation and robustness before final freeze

Status: **DRAFT RESEARCH; NOT AN APPROVED PROTOCOL OR RUN AUTHORIZATION**. Researched
2026-09-11, with literature checked through that date. This note assumes the owner has
accepted the M5 Ridge proposals for planning purposes. It does not change the target,
features, gates, milestone status, or final-test lock.

## 1. Recommended scope

M6 should audit the already selected **nested Ridge plus price-shrinkage procedure**,
not open another model search. The evidence to explain is modest but consistent: the
M5 procedure improved pooled price RMSE over `B0_NO_CHANGE` by 0.328% for KBANK and
0.540% for ADVANC, won all four outer folds, and stayed within the approved MAE-harm
limit. Small gains make dependence-aware uncertainty, target sensitivity, ablation,
and temporal stability more useful than another optimizer.

There is no single internationally mandated quant-robustness recipe. Forecast tests,
block resampling, model confidence sets, ablation, and drift analysis answer different
questions under different assumptions. The sources below support the principles; the
exact variants, thresholds, and stop rule remain project choices that must be frozen
before M6 reads its diagnostic outcomes. All work remains on development rows, with
the final test `LOCKED_NOT_READ`.

## 2. Forecast comparison must preserve serial dependence

For each date, compare the champion and B0 on the same observation. Under squared
price loss, define a paired loss differential such as

```text
d_t = (y_t - p_B0,t)^2 - (y_t - p_champion,t)^2
```

so positive average `d_t` means improvement. Do the analogous calculation for
absolute loss, bias, and tail diagnostics. Folds summarize time periods; four fold
scores are not four independent experimental replications.

Diebold and Mariano developed tests of equal predictive accuracy that allow general
loss functions and serially correlated forecast errors. Their framework supports
working with the time-ordered loss-differential series rather than applying an iid
test to daily errors or fold means. It does not solve post-selection bias from choosing
the procedure on the same development history. [Diebold & Mariano, 1995](https://doi.org/10.1080/07350015.1995.10524599)

That limitation matters here. The champion family and shrinkage question were informed
by earlier development results. A 2026 revision of Coroneo and Iacone also shows that
strong dependence can reduce the power of a conventional Diebold–Mariano test and can
produce misleading rejection behavior in extreme cases. M6 should therefore inspect
the autocorrelation of `d_t` and avoid turning one asymptotic p-value into a promotion
gate. [Coroneo & Iacone, 2026](https://arxiv.org/abs/2409.12662)

Reproduce M5's paired circular-block resampling as a descriptive uncertainty analysis,
with the same small set of frozen block lengths and results reported for every choice.
It relies on weak-dependence and stationarity conditions; disagreement across block
lengths or evidence of time variation must be reported, not optimized away. M5's
conditional block-bootstrap intervals may be reproduced, but M6 must label them
conditional on the selected forecasts rather than post-selection confidence intervals.
[Politis & Romano, 1992](https://statistics.stanford.edu/technical-reports/circular-block-resampling-procedure-stationary-data)

## 3. Reality Check, SPA, and Model Confidence Set are optional diagnostics

White's Reality Check tests whether the best rule in a specification search has
superior predictive performance over a benchmark while accounting for data snooping
within the supplied universe. This is directly relevant to quant research with many
historical alternatives. [White, 2000](https://onlinelibrary.wiley.com/doi/10.1111/1468-0262.00152)
The Model Confidence Set (MCS) instead removes demonstrably inferior candidates until
it retains a set that contains the best model at a chosen confidence level; weak data
can correctly leave a large set. [Hansen, Lunde & Nason, 2011](https://onlinelibrary.wiley.com/doi/abs/10.3982/ECTA5771)

Neither method is a mandatory M6 gate. M6 has one proposed procedure per symbol and
mostly diagnostic variants, not a fresh, complete universe of competing trading rules.
Applying a Reality Check only to convenient M6 variants would omit the adaptive M0–M5
search history. An MCS also returns a set, not proof that its numerically leading member
will outperform live. If the project later promotes several interactions or target
procedures as genuine competitors, a separately preregistered Reality Check, superior
predictive ability test, or MCS can be informative on their common dated predictions.
It cannot retroactively make the reused development sample untouched.

## 4. Ablation measures predictive reliance, not causal importance

The required ablation is `F0+F1` versus `F0`: remove the accepted F1 family, rerun the
entire nested chronological selection procedure, refit inside each outer training
prefix, and score the following block once. A useful bounded diagnostic can then remove
each of the four F1 columns one at a time. Keep preprocessing, target, shrinkage grid,
inner gates, outer rows, and tie rules fixed. Do not tune an ablation on the outer block.

This answers whether the forecasting procedure relies on the removed information
conditional on the remaining features. Fisher, Rudin, and Dominici emphasize that
predictive reliance depends on the model and on the class of well-performing models;
one fitted model's importance is not a universal property of a variable.
[Fisher, Rudin & Dominici, 2019](https://jmlr.org/papers/v20/18-760.html)
Correlated predictors can substitute for one another, so a small leave-one-out loss
does not prove irrelevance.

Accordingly, M6 should not use Ridge coefficient magnitude, sign, or one-feature
ablation as a causal claim. If removing all F1 improves the nested procedure beyond
the frozen tie tolerance, the current champion contains unsupported complexity and
should fail freeze eligibility. It should not be silently rewritten into a new
champion inside M6.

## 5. Target sensitivity must rerun selection, not rescore calibration values

The standing policy requires `T0_RAW_CLOSE`, `T1_GAP`, `T2_SIMPLE_RETURN`, and
`T3_LOG_RETURN`. A target transformation changes the loss surface even when the final
price can be reconstructed. Under squared loss the optimal point forecast is a
conditional mean; under absolute loss it is a median, and weighted or transformed
scores generally target different functionals. [Gneiting, 2011](https://doi.org/10.1198/jasa.2011.r10138)
For this project, T1 training loss aligns directly with price squared error, T2 changes
price-level weighting, and T3 adds nonlinear exponentiation. T0 with scale-free inputs
is a deliberately retained structural stress case, not evidence that raw-price targets
fail in every model.

For every target, rebuild target/inverse handling and rerun the same nested selection
inside each outer training prefix. The M5 full-development values (`alpha=10,
lambda=0.10` for KBANK; `alpha=100, lambda=0.10` for ADVANC) saw all development labels
during calibration. Retrospectively fixing those values and scoring them on the old
outer blocks would leak later outer labels into earlier forecasts. Those values belong
only to the full-development fit record. Target sensitivity may expose a better route,
but it cannot silently replace T3; material dominance should fail M6 and trigger a
new approved revision with the affected dependencies rerun.

## 6. Regimes and temporal stability

Treat regime analysis as forecast-instability analysis rather than proof that a
particular type of concept drift occurred. Giacomini and Rossi show why the time path
of relative forecast performance can reveal
instability hidden by one global average. [Giacomini & Rossi, 2010](https://doi.org/10.1002/jae.1177)

Use two simple views: the four existing chronological outer folds, and predeclared
low/middle/high volatility regimes. Derive volatility thresholds from each outer
training prefix and apply them to its following validation rows; use only information
available by 15:59. Report counts, RMSE differential, MAE differential, signed error,
P95 absolute error, and B0 comparison for every cell. Do not fit a regime detector,
move cut points after viewing results, or delete small cells. These slices diagnose
historical stability; they do not establish future drift or justify regime switching.

## 7. Seed sensitivity is inapplicable to the champion

The champion uses scikit-learn Ridge with `solver="svd"`. The official API describes
SVD as a direct stable solver and states that `random_state` is used only by the
stochastic `sag` and `saga` solvers. [scikit-learn Ridge documentation](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html)
Therefore a seed sweep cannot test champion robustness: it should reproduce the same
fit and would only multiply identical observations. Retain exact replay across the
pinned environment, row ordering, serialization, and primary/reproduction runs as
determinism checks. Use meaningful numerical sensitivity instead: within each outer
fold, perturb the **inner-selected** alpha by one neighboring grid value and lambda by
one neighboring value, then refit on that fold's training prefix. Never construct
historical outer forecasts from the full-development calibration values.

## 8. Proposed bounded M6 and project gates

The following is a practical project proposal, not thresholds supplied by the papers:

1. Run the accepted champion reproduction, one F1-family ablation, four F1
   leave-one-feature-out diagnostics, all four target procedures, and local
   inner-selected alpha/lambda perturbations. Add no PARK interaction unless an
   existing preregistered item is named before execution.
2. Require complete common-row predictions, unchanged chronological folds, train-only
   preprocessing and regime thresholds, exact B0 pairing, zero technical failures,
   bit-identical replay, and an unchanged final-test seal.
3. Require the current T3 nested procedure to retain the existing outer gates: positive
   pooled RMSE improvement, at least 3/4 fold wins, no fold worse than B0 by over 5%,
   and pooled MAE harm no greater than 1%.
4. For every adequately populated point-in-time regime, require no RMSE degradation
   over 5% versus B0. Report the sign of every difference without adding a sign-count
   gate. Treat undersized cells as diagnostics under a minimum count frozen in the
   protocol, not automatic passes or reasons to merge bins after seeing results.
5. If removing an accepted feature, changing target, or applying a predeclared local
   alpha/lambda perturbation beats the current procedure by at least the proposed 1%
   materiality threshold while satisfying the same B0 gates, withhold final freeze
   and open a separately approved revision. Do not select the winner inside M6.
6. Report block-bootstrap and any DM/MCS/Reality-Check output as conditional diagnostics.
   Do not impose a new p-value gate after observing M5's small gains.

This design can end with no freeze-eligible model. That is a valid result: retain B0,
close M6 terminally for the affected symbol, and keep the final test sealed. Passing
M6 supports a frozen procedure and one final evaluation; it does not convert adaptive
development evidence into an independent confirmation or guarantee economic value.

This research used public primary papers, official software documentation, and
permitted v5 repository documents. It did not inspect embargoed v1–v3 outcomes, read
sealed v5 test data, run a model, or alter any active protocol.
