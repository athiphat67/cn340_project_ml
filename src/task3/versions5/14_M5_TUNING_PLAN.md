# Task 3 v5.2 — M5 Finalist Tuning: proposed research continuation

- Status: `DRAFT_FOR_OWNER_REVIEW`, written `2026-09-11`; **not authorized to run**.
- M4 remains `DONE`, no finalists, and M5 remains `NOT_STARTED / NOT_READY`.
- Proposed revision ID: `m5-constrained-tuning-v52`; not yet a registered experiment.
- Scope: two existing model families, nested chronological tuning, and benchmark shrinkage.
- Final test: `LOCKED_NOT_READ`. No test data or v1–v3 embargoed results were used for this plan.
- Literature review: [M5 methods research](studies/M5_METHODS_RESEARCH.md).

## 1. Decision needed before implementation or fitting

The [M4 closure](13_M4_MODEL_COMPARISON_REPORT.md) found no finalist under
[protocol §10.5](03_PROTOCOL.md). The [M5 entry gate](02_MILESTONES.md) therefore
does not permit tuning today. Approval of this document's drafting is not experiment approval.

Proposed explicit amendment: admit `A01_RIDGE` and `A03_ET`, for each symbol, as
**provisional research entrants** to a bounded M5 follow-up. They are not retrospectively
made M4 finalists. Their admission uses observed development evidence and is disclosed
as such. No claim of fresh confirmatory model selection is made.

The amendment must authorize these three changes together before a run:

1. An exception to the M4-finalist prerequisite for these two families only.
2. Three inner chronological folds for hyperparameter selection inside each existing outer fold.
3. A price-space mixture with B0, including a predeclared B0-only selection outcome.

It leaves the four original outer performance thresholds intact. If this exception is
not approved, M5 stays blocked; the same proposal can instead be registered as a
separate follow-up before considering a later M5. Do not run both routes on the same
evidence and describe them as independent confirmations.

Before execution, update `01_WORKFLOW.md`, `02_MILESTONES.md`, `03_PROTOCOL.md` and
the experiment registry consistently, and create a preregistration and machine config.
Those are proposed implementation deliverables, not files changed by this draft.

## 2. Research question and hypotheses

Can limited regularization tuning plus shrinking predictions toward the cutoff price
retain enough squared-error improvement to satisfy the existing MAE harm limit?

| Hypothesis | Decision |
|---|---|
| H1: The tuned Ridge procedure meets all outer gates | Decide separately for KBANK and ADVANC |
| H2: The tuned ExtraTrees procedure meets all outer gates | Decide separately for KBANK and ADVANC |
| D1: Shrinkage reduces MAE harm relative to the selected base model without shrinkage | Paired diagnostic only; not a separate route to promotion |

Ridge and ExtraTrees are the two lowest-RMSE families on each symbol in M4. Selecting
them is a development-informed design choice. M4's 13 fixed procedures, two passes
and failures stay in the research history; this plan adds to that history.

No new features, target, model architecture, regime classifier, rounding, clipping,
cross-symbol pooling or sample weighting is in scope. Keep all four F1 features together.
The ANN requirement has already been represented in M4; this plan does not imply ANN
must win or that its training procedure has been exhaustively optimized.

## 3. What the literature supports, and what is our choice

| Method | Evidence and limit | Choice for this project |
|---|---|---|
| Separate tuning from evaluation | [Cawley & Talbot, JMLR 2010](https://www.jmlr.org/papers/v11/cawley10a.html) shows selection criteria themselves can be overfit | Nested expanding windows; outer labels cannot select that fold's parameters |
| Shrink toward a benchmark | [Liu, Pan & Wang, Financial Review 2022](https://onlinelibrary.wiley.com/doi/10.1111/fire.12297) studies benchmark forecast shrinkage, including S&P 500 returns | Adapt the idea to cutoff-price mixtures; not a reproduction of their estimator or evidence of Thai-stock gains |
| Budget the search | [Bergstra & Bengio, JMLR 2012](https://www.jmlr.org/papers/v13/bergstra12a.html) supports random search as a strong HPO baseline; [Bergstra et al., NeurIPS 2011](https://papers.nips.cc/paper/4443-algorithms-for-hyper-parameter-optimization) introduces sequential model-based methods including TPE | Exhaust a deliberately small finite space; these papers do not prescribe our grid |
| Account for dependence and repeated research | Quant backtest-overfitting literature reviewed in the research note | Keep all trials, preserve time ordering, report dependent-loss uncertainty; do not replace regression gates with Sharpe statistics |
| Consider recent tabular foundation models | [TabPFN, Nature 2025](https://www.nature.com/articles/s41586-024-08328-6), and [TabPFN-3 technical report, May 2026](https://arxiv.org/abs/2605.13986) | Relevant future model-comparison candidates, excluded from this tuning scope; benchmark results are not proof for this horizon |

This is a research-backed design, not a claim that one universal quant standard exists.
The numerical ranges, fold sizes, tie rules and budget below are proposed project choices.
Recent publication alone is not a reason to add a model or spend more validation trials.

## 4. Frozen contracts

| Item | Value |
|---|---|
| Symbols | KBANK and ADVANC; train and decide separately |
| Working target | `T3_LOG_RETURN = log(C_t / L_t)` |
| Base model price inverse | `p_base = L_t * exp(r_hat)` |
| Features | Frozen 7 F0 + 4 F1 columns, exact M4 ordering |
| Information | D0; existing physically separated development snapshots only |
| Development population | 1,119 eligible sessions; 2021-01-04 through 2025-08-25 |
| Outer scoring | Original 741 rows per symbol; pooled row-level price RMSE |
| Outer folds | Training 378 / 564 / 749 / 934; validation 186 / 185 / 185 / 185 |
| Cutoff / deadline | 15:59 inclusive / before 16:00, Asia/Bangkok |
| Final test | 2025-08-26 through 2026-09-04; locked |

Read the [v5.2 revision](06_V52_REVISION.md), [target policy](09_TARGET_POLICY.md),
[M4 config](configs/phase4_v52.yaml), [feature registry](registries/feature_registry_v52.json),
and [fold manifest](registries/development_folds.json) together; historical T1/F0
protocol text must not silently become the M5 default.

## 5. Complete procedure: base forecast plus shrinkage

```text
Unscale predicted log return using training-only target statistics
p_base = L_t * exp(r_hat)
p_final = L_t + lambda * (p_base - L_t)
lambda in {0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00}
```

`lambda=1` is the base model; `lambda=0` is B0. A positive intermediate weight reduces
the size of the model's correction. It cannot guarantee an MAE improvement or identify
zero-move days in advance. Price-space mixing is not the same as `L_t * exp(lambda*r_hat)`;
only the formula above is proposed. Base fitting still minimizes standardized T3 squared
loss; the selector evaluates the final prediction's price RMSE and MAE.

Select one constant weight per family, symbol and outer training window using inner OOF
predictions only. No date-specific, label-dependent or regime-dependent routing.
Never fit the weight using all 741 M4 OOF outcomes and then call its performance nested OOF.

Choosing B0 because no nonzero setting satisfies the inner selection rule is a declared
model-selection outcome, not a fallback for missing data or a failed fit. Technical failures
still invalidate the affected comparison. This distinction must be explicit in the amendment
because the current protocol disallows silently substituting predictions.

## 6. Search space and preprocessing

| Family | Search values | Base settings |
|---|---|---:|
| Ridge | `alpha = [0.001, 0.01, 0.1, 1, 10, 100, 1000]` | 7 |
| ExtraTrees | `min_samples_leaf = [5, 20, 60]`; `max_depth = [3, null]`; `max_features = [0.5, 1.0]` (floats) | 12 |

Ridge keeps `fit_intercept=true`, `solver=svd`. ExtraTrees keeps 300 trees,
`criterion=squared_error`, `bootstrap=false`; other estimator settings inherit the
pinned full M4 estimator configuration and must be resolved in the new config before fitting.
The M4 Ridge and ExtraTrees base settings are included in these spaces.

Ridge X scaling and every model's T3 target standardization are fit independently on
each inner training prefix, then fit afresh on the outer training prefix after selection.
ExtraTrees uses raw X. Means and population SD use `ddof=0`; fail on invalid inputs or
zero required scale, with no imputation. Pin versions and record full estimator parameters.

Exhaustively evaluate 19 base settings. Each fit's predictions support all seven mixture
weights, so weights add selection alternatives but do not require additional tree/linear fits.
Within a family, deduplicate B0: Ridge has 43 distinct settings including B0, ExtraTrees 73.
Across both families there are 114 positive-weight settings plus one common B0 reference.

No Optuna dependency, adaptive search, early stopping or pruning is needed for this finite
space. A future larger search could use fixed-budget random search or TPE, registered
before results; it must not be enabled because this budget produced no winner.

## 7. Nested chronological selection

For each original outer fold, let its training prefix contain `n` eligible sessions.
Use the first 189 as initial inner training, divide the remaining `n-189` into three
contiguous validation blocks, and allocate remainder rows to earlier blocks. Expand
training after each block. No shuffling, no moving the original outer boundaries.

| Outer fold | Outer training n | Inner initial training | Inner validation block sizes |
|---|---:|---:|---|
| 1 | 378 | 189 | 63 / 63 / 63 |
| 2 | 564 | 189 | 125 / 125 / 125 |
| 3 | 749 | 189 | 187 / 187 / 186 |
| 4 | 934 | 189 | 249 / 248 / 248 |

All candidates use the same inner rows for a given outer fold. The minimum 189 is a
design choice, not an estimated optimal history. All label end times in training must
precede the first validation prediction cutoff. Keep the existing zero-day purge for
nonoverlapping same-day label intervals; verify this from timestamps. Do not add a
generic 20-day embargo merely because features have 20-day backward lookbacks.
Purge must be revisited if the label horizon changes. CPCV is not substituted for the
forward-only split: training on later dates would answer a different deployment question.

For each family, choose a nonzero `(base settings, lambda)` using inner OOF data only:

1. Pooled price RMSE strictly below inner B0.
2. Lower RMSE in at least 2 of 3 inner blocks.
3. No inner block RMSE degradation above 5% relative to B0.
4. Pooled MAE degradation at most 1% relative to B0.

Among feasible settings, minimize pooled price RMSE. For values within 0.1% of the
minimum, prefer smaller lambda, then larger Ridge alpha; for ExtraTrees prefer larger
leaf size, depth 3 before unlimited, then max_features 0.5 before 1.0. Apply a stable
configuration-ID ordering as the final tie-break. All comparisons use full precision.
If none is feasible, select B0 for that outer fold and record the reason.

Refit the selected base once on the entire outer training prefix, retain its selected
lambda, and predict every row of the outer validation block. A B0-only choice needs
no fit. Outer labels cannot choose lambda, hyperparameters, checkpoints or seeds.
Compute family rankings only after all outer predictions are immutable.

Different outer folds may select different settings. The evaluated object is the
**whole selection-and-refit procedure**, not the best single setting seen across outer folds.
Nested selection prevents a new within-fold selection leak; it does not undo the prior
M0–M4 use of these development dates or the development-informed choice of two families.

## 8. Outer gates and champion proposal

Keep the [M4 four-gate rule](03_PROTOCOL.md) against B0 on all 741 scoring rows:

- Strictly lower pooled price RMSE.
- Strictly lower fold RMSE on at least 3 of 4 folds.
- No fold RMSE degradation greater than 5%.
- Pooled price MAE degradation no greater than 1%.

Integrity, coverage and finiteness gates are mandatory. Choose at most one proposed
champion per symbol among passing procedures by pooled price RMSE, with the existing
0.1% practical tie tolerance and Ridge before ExtraTrees. A second family is report-only
unless a separately approved M6 scope explicitly needs it. No cross-symbol winner.

Report tuned versus untuned M4 family, B0 and the selected base without shrinkage on
identical rows. The unshrunk diagnostic does not become another selectable champion.
An untuned model rejected by M4 is not silently restored as a fallback; beating its RMSE
is a diagnostic, not an additional gate that would prohibit an acceptable MAE trade-off.

If neither family passes for a symbol: record `NO_ELIGIBLE_CHAMPION`, retain B0 as
reference and do not advance that symbol to M6. Do not widen the search, relax MAE or
open final test to find out whether a rejected procedure would have worked.

## 9. Uncertainty and stability reporting

Report pooled/per-fold RMSE, MAE, OOS R², P95 absolute error, signed bias and complete
coverage. Show zero-gap versus moving-day error contributions as retrospective diagnostics
only; true movement labels never choose predictions or scoring rows.

Proposed uncertainty diagnostic: paired circular moving-block bootstrap within each
outer fold, preserving candidate/B0 row pairing and each fold's sample size; pool
resampled rows for the metric. Use 2,000 replicates, block lengths 5, 10 and 20 eligible
sessions, and bootstrap seed 5340. Show all three 95% percentile intervals for RMSE gain,
MAE degradation and mean paired squared-loss difference. These lengths are transparent
sensitivity choices, not a fitted optimum or an assumption that regimes are stationary.

Intervals are descriptive, conditional on selected predictions, and do not correct for
the full M0–M5 search or prove post-selection significance. They cannot override the
four gates. Do not treat four folds as four independent replications. Formal SPA/Reality
Check would require a separately specified loss panel and research universe; no automatic
p-value is added here. Deflated Sharpe Ratio is not a regression performance metric.

Show inner score surfaces and selected settings across outer folds, including boundary
hits and B0-only selections. Boundary hits do not authorize expanding ranges. New-seed
sensitivity and the required T0–T3 target sensitivity stay in M6; identical-seed
reproduction in M5 measures determinism only.

## 10. Budget, reproducibility and full-development calibration

Use outer seeds `[340, 341, 342, 343]`; inner block j (1-based) uses outer seed + 100 + j,
shared across settings within that fold and symbol. Reproduction uses identical seeds.
CPU, one execution thread, pinned environment; no optimization based on runtime scores.

| Work | Maximum base fits per pass |
|---|---:|
| Inner search: 19 settings × 3 inner folds × 4 outer folds × 2 symbols | 456 |
| Outer refits: 2 families × 4 folds × 2 symbols | 16 |
| Outer evaluation total | 472 |
| Full-development search for each selected family: at most 12 × 3 × 2 | 72 |
| Full-development proposed-model fits: at most 1 × 2 | 2 |
| Total upper bound per pass | 546 |
| Primary + identical reproduction upper bound | **1,092** |

Full-development calibration runs only for symbols whose outer procedure passes.
Apply the exact same selector to 1,119 sessions: initial inner training 189, validation
blocks 310 / 310 / 310. Select settings within the already chosen family; do not switch
families based on these scores. Refit the proposed model on the full development period,
with calibration inner seeds 5441/5442/5443 and final estimator seed 5340. All selected
parameters, including lambda, remain proposals for M6/MF, not a deployed model.

If this calibration selects B0 only, report `NO_NONZERO_CALIBRATED_MODEL` and withhold
M6 readiness for that symbol. No alternate family is tried opportunistically.

Pin the original M4 predictions and manifests for the untuned references rather than
refitting them. Verify hashes, rows, symbols, dates and metric recomputation. Reference
reproduction fits are zero in this budget; a missing reference blocks the run pending
explicit recovery. B0 requires no fit. Synthetic correctness tests are outside research fits.

Track separately: four family×symbol research procedures; 19 base settings per inner
search; 114 nonzero base/weight alternatives; selections by outer fold; and every physical
fit including failures and reproduction. The earlier cumulative 158 procedure×symbol
cells are not replaced with an artificial small trial count. Report 162 after these four
procedures, with this much larger inner-search accounting alongside it.

## 11. Implementation and verification after approval

Proposed files: experiment spec, machine config, resolved inner-fold manifest, a small
callable tuning/selection module, runner, focused tests and final report. Reuse audited
M4 feature construction, scaling, estimators and metrics; keep loading, fitting, selection,
prediction and evaluation separate. No notebook-only implementation or new dependency.
Generated runs go under immutable ignored `artifacts/task3/v5_2/<run-id>/` directories.

Required tests and gates:

- Existing PIT checks, final-test isolation, frozen feature/population hashes and exact outer rows.
- Perturb an outer fold's validation labels: its selected parameters and predictions must not change.
- Perturb inner validation inputs: that inner split's fitted scaler statistics must not change.
- Verify inner label availability, expanding prefixes, complete row coverage and no future rows.
- `lambda=0` equals B0 exactly; `lambda=1` equals the base prediction exactly; intermediate
  values obey the declared price mixture. Use explicit endpoint branches to avoid floating-point cancellation.
- Synthetic selection cases for infeasible nonzero settings, MAE boundary, tie order and technical failures.
- Recompute pooled metrics from rows; do not average fold RMSE. Verify every reported gate ran.
- Reproduction of selected settings, predictions, metrics and trial ordering in the pinned environment.
- Python 3.11 import/syntax checks, relevant CI tests, `git diff --check` and working-tree review.

Deliver: trial ledger (including every rejected/failed setting), inner OOF predictions,
outer predictions, selection records, scalers, full estimator parameters, reference pins,
metrics, diagnostics, coverage, verification, environment/code/input digests and fit counts.
The report must distinguish `RUN_VALID` from `CHAMPION_ELIGIBLE`.

## 12. Reviewable approval scope

Approve or revise this bounded design before implementation: provisional Ridge/ExtraTrees
admission for both symbols; the price-mixture prediction policy; exact search and inner
folds; unchanged outer gates; maximum 1,092 fits including reproduction/calibration;
and terminal outcomes when no model qualifies. Protocol and preregistration must be
consistent before the first fit. This draft itself changes none of the approved contracts.

M6 then examines approved proposed champions, including target sensitivity and seed
robustness. Final freeze and the one final-test opening remain later, separate decisions.
