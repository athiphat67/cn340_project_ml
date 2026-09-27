# M5 methods research — constrained tuning after no finalists

Status: **DRAFT RESEARCH; NOT AN APPROVED PROTOCOL OR RUN AUTHORIZATION**. Researched
2026-09-11. This note supports an owner-reviewed M5 follow-up proposal; it changes no
M4 verdict, evaluation gate, dependency, or test-access policy.

## 1. Decision supported by the evidence

The defensible next experiment is a small, preregistered search over regularization
and shrinkage toward `B0_NO_CHANGE`, with selection inside chronological training
folds. Ridge and ExtraTrees may be proposed as **provisional research entrants**.
They must not be renamed M4 finalists: the accepted [M4 report](../13_M4_MODEL_COMPARISON_REPORT.md)
says all candidates are rejected, and [M5's existing entry gate](../02_MILESTONES.md#9-m5--finalist-tuning)
requires finalists. A new entry path therefore requires an explicit protocol amendment.

No paper establishes a universally best quant tuning recipe. The sources below
support benchmark comparison, controlled search, and honest evaluation; the exact
search size, thresholds, and handoff rules remain project decisions. Recent methods
are assessed alongside foundational work because recency alone does not establish
relevance to this forecasting problem.

Local context: same-day official close predicted at 15:59 for KBANK and ADVANC;
1,119 development sessions, four expanding outer folds, and 741 common scoring
rows per symbol. The M4 leaders improved RMSE while failing the MAE guardrail.
This motivates studying the magnitude of the model's correction to B0. It does not
establish that shrinkage will pass every gate or that the guardrail is impossible.

## 2. Benchmark shrinkage has direct financial precedent

Liu, Pan and Wang's **Shrinking return forecasts**, first published 11 March 2022
in *Financial Review*, develops shrinkage from a model forecast toward a benchmark
forecast. Their empirical application concerns S&P 500 returns, with improvements
evaluated statistically and economically. This is direct precedent for the general
idea, but not validation of a Thai same-day closing-price implementation. The
publisher abstract supports that limited claim; this note does not reproduce their
full estimator. [Original article](https://onlinelibrary.wiley.com/doi/10.1111/fire.12297)

**Proposed local construction, not a formula claimed to be copied from that paper:**

```text
p_model = p_cutoff * exp(predicted_log_return)
p_final = p_cutoff + w * (p_model - p_cutoff),  0 <= w <= 1
```

The base model retains `T3_LOG_RETURN`; only the reconstructed price is blended.
`w=0` exactly reproduces B0 and `w=1` reproduces the base forecast. Intermediate
weights reduce the correction's magnitude. Selecting `w` is itself model selection,
so its labels must come from inner validation, never the outer scoring block or
final test. This wrapper is a new forecasting procedure and needs explicit approval.

Do not substitute `p_cutoff * exp(w * predicted_log_return)` silently: that performs
shrinkage in log space and is a different procedure. Do not estimate weights from
the pooled M4 out-of-fold predictions and describe them as independently evaluated
on those same rows. Preserve MAE as a feasibility constraint and price RMSE as the
objective among feasible settings. B0 may be an explicitly approved selection outcome,
not a technical-failure fallback or a newly discovered ML finalist when `w=0` wins.

## 3. Nested chronological selection limits a specific form of bias

Cawley and Talbot demonstrate that optimizing a noisy model-selection criterion
can overfit the criterion itself; the resulting selection bias can be comparable
to reported differences between learning algorithms. Their 2010 JMLR paper supports
separating hyperparameter selection from performance evaluation, rather than
reporting the minimum tuning score as generalization performance.
[Original paper](https://www.jmlr.org/papers/v11/cawley10a.html)

For this project, a proposed implementation is three expanding inner folds entirely
inside each original outer training block. Fit all learned preprocessing on the
inner training rows, evaluate settings on later inner validation rows, select using
the frozen rule, refit on the entire outer training block, and score its following
outer block once. Record the selected settings separately for each outer fold.
After procedure selection, the eventual full-development fit should use the same
inner-selection algorithm, not whichever outer fold happened to look best.

The split must reflect available information at prediction time. Scikit-learn's
`TimeSeriesSplit` implements forward accumulating training sets and an optional
`gap`; its documentation warns that other cross-validation schemes can train on
future observations and evaluate on earlier ones. Session-index spacing should be
distinguished from equal calendar spacing in this market application.
[Official implementation documentation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)

**Crucial limitation:** M4's outer outcomes already informed the choice to try
shrinkage and retain these families. Reusing those outer dates with nested tuning
does not make the research design independent of their outcomes. It prevents
within-run parameter leakage, but cannot erase adaptive reuse of development data.
Call the result development evidence. Keep final test sealed until the entire
procedure and final-reporting policy are approved and frozen; do not repeatedly
reopen design after a disappointing final test.

## 4. Quant-specific validation tools require the right problem

Bailey, Borwein, López de Prado and Zhu's **The probability of backtest overfitting**
introduces a framework and combinatorially symmetric cross-validation for assessing
selection over investment backtests. Its central relevance is that a winning
historical strategy selected from many alternatives can be misleading. PBO is not
automatically a required numerical gate for every regression exercise, and CSCV
should not be confused with every later purged-CV implementation.
[2017 published-paper repository](https://escholarship.org/uc/item/4w1110bb)

A more recent comparison by Arian, Norouzi Mobarekeh and Seco, published in
*Knowledge-Based Systems* in December 2024, reports advantages for CPCV in a
synthetic financial-strategy environment, assessed using PBO and DSR. That is
relevant evidence for considering alternative validation designs, but the
environment and trading-strategy outcomes differ from this two-stock price
regression. It is not proof that CPCV must replace chronological evaluation here.
[Original published article](https://doi.org/10.1016/j.knosys.2024.112477)

**Local design inference:** determine any purge from the actual label-information
interval and publication availability. If the last training label is fully known
before the next validation cutoff, there is no demonstrated overlapping-label
reason to drop an arbitrary percentage of sessions. Backward-looking features may
legitimately use training history. If label intervals or delayed inputs cross the
boundary, remove affected rows or apply a justified gap. Chronological ordering
does not remove serial dependence; that is a separate uncertainty issue.

CPCV can include training groups later than a scored group. Even with purging, that
addresses a different evaluation question from training on the past and predicting
the next period, and would conflict with this repository's current chronology
rule. It should be a separately approved methodological study, not an automatic
M5 upgrade.

The **Deflated Sharpe Ratio** corrects Sharpe-based performance assessment for
selection and non-normality. It needs an appropriately defined investment-return
series; model residuals or RMSE are not automatically such returns. Do not add a
DSR pass criterion to this price-regression gate by analogy. A future trading study
would need positions, execution, costs, and return construction first.
[Bailey and López de Prado, 2014, author manuscript](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf)

Harvey, Liu and Zhu's multiple-testing work likewise supports accounting for the
research search history. Its factor-discovery significance thresholds should not
be copied into a two-stock RMSE rule. For M5, retain rejected, failed, and repeated
trials and disclose the previous screening stages.
[NBER paper and 2016 published-version information](https://www.nber.org/papers/w20592)

## 5. Search discipline matters more than an optimizer label

Bergstra and Bengio's **Random Search for Hyper-Parameter Optimization** (JMLR,
2012) shows why random search can be substantially more efficient than grids in
multidimensional spaces with relatively few influential dimensions. It supports
random search as a serious baseline, not a blanket ban on tiny finite grids.
[Original paper](https://www.jmlr.org/papers/v13/bergstra12a.html)

Bergstra and colleagues' **Algorithms for Hyper-Parameter Optimization** (NeurIPS,
2011) develops sequential model-based approaches including TPE. This supports TPE
when expensive evaluations and a sufficiently substantial search justify an
adaptive optimizer; it does not imply that installing Optuna improves a small,
predeclared search merely through software choice.
[Original paper](https://papers.nips.cc/paper/4443-algorithms-for-hyper-parameter-optimization.pdf)

Hyperband allocates limited resources across trials using early stopping and
reports gains in its benchmark settings. Its useful resource axes do not make
chronological folds interchangeable: terminating a trial after an early market
regime could systematically favor models suited to that regime.
[Li and colleagues, JMLR, April 2018](https://www.jmlr.org/papers/v18/16-558.html)

**Recommended engineering choice:** enumerate the proposed seven Ridge penalty
settings and twelve ExtraTrees settings, each with seven shrinkage weights.
Use the same bounded procedure for both symbols, with all inner folds completed.
The exact counts and values need approval; they are not literature-mandated
constants. Cache base predictions so each shrinkage weight adds scoring rather
than another model fit. Count all settings as searched alternatives even when
evaluation is cheap. Freeze tie-breaking, failures, baseline fallback, seeds, and
the end of the search before execution; do not add trials until a gate passes.

## 6. Modern models: credible evidence, separate scope

Grinsztajn, Oyallon and Varoquaux's NeurIPS 2022 benchmark found strong tree-model
performance on medium-sized tabular datasets and highlighted inductive-bias
differences. This is evidence against assuming that deeper models always win, not
a theorem that neural networks cannot help small financial datasets.
[Original benchmark paper](https://proceedings.nips.cc/paper_files/paper/2022/hash/0378c7692da36807bdec87ab043cdadc-Abstract-Datasets_and_Benchmarks.html)

Hollmann and colleagues' **Accurate predictions on small data with a tabular
foundation model**, published in *Nature* on 8 January 2025, provides peer-reviewed
evidence for TabPFN on small tabular classification and regression benchmarks.
The paper's principal benchmark uses repeated random train/test splits and
cross-validation, not this repository's chronological financial protocol. Its
results therefore justify research interest rather than an expected close-price
improvement. It is also no longer the newest TabPFN report.
[Original Nature article](https://www.nature.com/articles/s41586-024-08328-6)

The authors subsequently submitted the **TabPFN-2.5 report** to arXiv on 11 November 2025
and a **TabPFN-3 technical report** on 13 May 2026. The latter reports stronger tabular
performance and time-series extensions. These are author technical reports;
this review does not establish peer-reviewed validation for KBANK/ADVANC, or that
the newest model meets this project's compute and deployment requirements.
[TabPFN-2.5 report](https://arxiv.org/abs/2511.08667),
[TabPFN-3 report](https://arxiv.org/abs/2605.13986)

Adding any of these models changes the family search, dependencies, checkpoint
provenance, and potentially inference environment. Keep that as a separately
budgeted proposal rather than slipping it into finalist hyperparameter tuning.
A future proposal should verify package/checkpoint licenses, local execution,
pretraining provenance, point-in-time behavior, and the prediction deadline before
any data transfer or experiment. None was installed or run for this note.

## 7. What can be decided now

Approve or reject a bounded M5 research amendment while keeping M4 closed with no
finalists. Retain the original promotion thresholds. Require the proposed pipeline
to demonstrate chronological inner selection, train-only preprocessing, complete
trial accounting, exact B0 behavior at zero weight, and test-seal invariance.
These are project acceptance checks, not outcomes supplied by the papers.

If no nonzero-weight procedure qualifies, report that result and keep B0 as the
reference; do not manufacture a finalist by extending the budget or weakening MAE.
If one qualifies, its next step is the approved robustness stage, with its
adaptive-development limitation documented. No source above guarantees that
tuning will produce a finalist, a profitable strategy, or superior live forecasts.

This research used public primary sources and permitted repository documentation.
It did not inspect embargoed v1–v3 results or sealed v5 test data, run models, or
change the active protocol.
