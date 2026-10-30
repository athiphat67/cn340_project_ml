# Improve next-session morning Up on both balanced accuracy and accuracy

Research date: 30 October 2026, Asia/Bangkok. Scope: primary-source research and read-only inspection of the completed `noon_20261027` campaign. This note proposes experiments; it does not change model code, data, configuration, target, splits, dependencies or deployment rules. No model was fitted and no historical test was scored for this research.

## Recommendation

First align selection and decision thresholds with the requirement to exceed **all three baselines on both metrics**. Then test a compact indicator CNN with meaningful axes, followed by a small chronological temporal CNN and a carefully validated CNN/tabular blend. Keep simple input-matched MLP/ResNet challengers. A larger network or a new loss alone is not the first experiment justified by the present evidence.

The current CNNs use unweighted BCE, but trial and epoch selection optimize inner balanced accuracy at threshold 0.5. Ordinary accuracy is not a selection constraint. That is a mismatch with the new goal, not proof that threshold changes will produce the desired result. Relevant code: [campaign training](../../src/task2/noon_arch/training.py), [CNN fitting](../../src/task2/paper_cnn_arch/training.py), [models](../../src/task2/paper_cnn_arch/models.py), and [preprocessing](../../src/task2/paper_cnn_arch/preprocessing.py).

## Preserve the question and define success precisely

The outcome is **Next-session morning Up**: the next observed session's 12:29 M1 close exceeds its eligible morning opening price; ties are Not Up. Prediction uses the entire completed preceding session and no Outcome-date features. Keep the existing source-quality rules, fixed trading-time horizons, per-stock sample identities, frozen boundaries and purges. See the [glossary](../../CONTEXT.md), [morning campaign contract](../../src/task2/noon_arch/README.md), and [ADR 0004](../adr/0004-after-close-next-morning-up.md).

The three baseline types remain:

1. Training-defined majority direction, currently Not Up.
2. The latest resolved morning direction, available after the Prediction date closes.
3. Regularized Logistic Regression using the same input representation as the CNN, with training-only preprocessing and inner selection.

Keep the existing frozen baseline records as historical references. If features, training windows or threshold procedures change, also fit the corresponding refreshed Logistic Regression fairly, including the same chronological decision/calibration policy granted to the CNN; report both original and refreshed comparators. Otherwise a gain may reflect unequal decision tuning rather than a CNN advantage. An easier comparator must not manufacture a win. Report the strong standalone tabular Logistic Regression as an **additional benchmark**, without silently replacing the agreed three-baseline definition.

For metric `M`, let `mean_M` be the arithmetic mean across the same eight outer windows. A candidate satisfies the descriptive goal only when both margins are strictly positive:

```text
BA_margin  = mean_BA(candidate)  - max_j mean_BA(baseline_j)
Acc_margin = mean_Acc(candidate) - max_j mean_Acc(baseline_j)
pass = BA_margin > 0 and Acc_margin > 0
```

The strongest baseline may differ between metrics. A weighted average of BA and accuracy does not establish this conjunction. Record unrounded margins; rounded ties are not wins. This is a proposed additional acceptance criterion for new experiments, requiring an agreed implementation scope and documentation update before adoption; it does not rewrite the completed campaign's mean-BA-first ranking.

## What the saved results diagnose

The completed campaign contains 1,886 ADVANC and 1,903 KBANK development samples, recorded in the [ADVANC data audit](../../src/task2/noon_arch/reports/noon_20261027/30m/ADVANC_data.json) and [KBANK data audit](../../src/task2/noon_arch/reports/noon_20261027/30m/KBANK_data.json). Its saved per-fold predictions cover 849 and 857 disjoint evaluated daily outcomes; the [completed summary](../../src/task2/noon_arch/reports/noon_20261027/SUMMARY.md) reports their metrics. More one-minute candles, pixels, trials or seeds do not create additional independent daily labels.

| Stock | Baseline | Mean BA | Mean accuracy |
|---|---|---:|---:|
| ADVANC | Majority Not Up | 50.00% | 60.19% |
| ADVANC | Morning persistence | 47.71% | 50.76% |
| KBANK | Majority Not Up | 50.00% | 59.40% |
| KBANK | Morning persistence | 47.47% | 49.59% |

Read-only calculations from saved per-fold predictions give:

| Stock / candidate | Mean BA | Mean accuracy | Mean fold ROC-AUC | Pooled true Up calls / false Up calls | Outer windows exceeding all three on both metrics |
|---|---:|---:|---:|---:|---:|
| ADVANC Tatane 1m | 55.11% | 61.96% | 0.5597 | 71 / 56 | 5 / 8 |
| ADVANC Proposed 5m | 52.28% | 60.42% | 0.5612 | 40 / 38 | 0 / 8 |
| ADVANC Proposed 10m | 50.41% | 60.42% | 0.5632 | 5 / 3 | 0 / 8 |
| KBANK Tatane 15m | 52.85% | 57.06% | 0.5495 | 99 / 119 | 1 / 8 |
| KBANK Proposed 1m | 52.02% | 57.64% | 0.5440 | 75 / 90 | 1 / 8 |
| KBANK Tatane 30m | 52.17% | 58.46% | 0.5362 | 69 / 77 | 1 / 8 |

Sources are the matching `<minutes>m/<symbol>_<model>_<minutes>m.json` records under that report directory. ROC-AUC is averaged per outer window, not pooled. The per-window pass count is a stability diagnostic, not an adopted rule that every window must pass. In particular, ADVANC Proposed 5m passes the aggregate goal but no individual window passes its own three-baseline comparison on both metrics. Means and window-wise comparisons answer different questions.

The two already passing aggregate candidates are ADVANC Tatane 1m and ADVANC Proposed 5m. No KBANK CNN passes both metrics against all three. Across all twenty CNN stock/duration cases, mean fold ROC-AUC ranges only from 0.5116 to 0.5632; the evidence does not suggest a large, easily recovered ranking signal. The networks have 60,538 Tatane and 7,297 Proposed parameters; those counts alone do not prove overfitting.

For an always-Not-Up reference, simple confusion-matrix algebra gives, in each window:

```text
accuracy(candidate) - accuracy(always_Not_Up) = (TP - FP) / n
BA(candidate) - 0.5 = (Up_recall - false_positive_rate) / 2
```

Therefore improving ordinary accuracy requires more correct than incorrect Up calls, equivalent to Up precision above 50% when any Up calls are made. BA can improve while this fails. KBANK Tatane 15m makes 99 true and 119 false Up calls, explaining its ordinary-accuracy shortfall. ADVANC Tatane 1m has fifteen more true than false Up calls. Preserve the mean of each window's `(TP-FP)/n`; pooled counts are explanatory and cannot replace the specified mean-fold metric.

The saved epoch choices also justify examining selection stability: ADVANC Proposed 5m selects epochs `[7, 1, 3, 1, 20, 3, 5, 25]`, while Proposed 10m selects `[5, 1, 4, 1, 1, 3, 2, 2]`. These are observations of a noisy discrete selection rule, not evidence of an implementation error or a reason to force longer training.

A further read-only uncertainty diagnostic resampled aligned labels/predictions in noncircular moving blocks of five sessions separately within each outer window, using 5,000 replicates and seed 42 reset for each candidate. It recomputed the mean of the eight window metrics, not a pooled replacement:

| Candidate | Conditional 95% percentile interval for mean BA | Conditional interval for mean accuracy gain over always Not Up |
|---|---:|---:|
| ADVANC Tatane 1m | 53.12% to 57.80% | -0.12 to +4.36 percentage points |
| ADVANC Proposed 5m | 50.69% to 54.15% | -1.64 to +2.47 percentage points |
| KBANK Tatane 15m | 50.34% to 56.19% | -5.26 to +0.93 percentage points |

These are conditional diagnostics for fixed fitted models, with no correction for architecture/threshold selection or model-training uncertainty. Five-session blocks are one assumption, not a validated optimal block length; noncircular blocks undersample edges. No paired interval against Logistic Regression was calculated because its saved comparator records contain aggregate metrics rather than aligned prediction vectors. Even the currently passing ADVANC mean scores therefore do not establish an ordinary-accuracy advantage with this diagnostic. This is not independent confirmation or a claim of formal simultaneous coverage for both metrics/all baselines.

## Ranked interventions and primary-source evidence

### 1. Select the model and its decision rule for the actual dual requirement

Scikit-learn distinguishes estimating probabilities from deciding labels. Its threshold example shows that improving balanced accuracy can reduce ordinary accuracy; its guide requires threshold selection on data separate from classifier fitting. The default stratified cross-validation examples are not suitable unchanged for this chronological task. Sources: [threshold guide](https://scikit-learn.org/stable/modules/classification_threshold.html), [worked example](https://scikit-learn.org/stable/auto_examples/model_selection/plot_tuned_decision_threshold.html), [chronological splitting](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html).

**Proposed experiment:** retain BCE and the existing architecture first. Use earlier chronological inner blocks for network/epoch selection and a later decision block inside the outer training prefix for selecting a threshold on the **exact fitted ensemble**. Evaluate that frozen ensemble and threshold once on the outer block. Compare the BA/accuracy frontier against both the default 0.5 rule and the baselines; include both classes' recall, Up precision, predicted-Up frequency, ROC-AUC and log loss. Choose a predeclared feasible threshold with positive inner margins; rank feasible choices by the smaller of the two margins, with fixed tie rules. If none is feasible, record failure rather than substituting a trade-off score and declaring success. This rule is a project proposal, not a source-derived guarantee.

**Do not fit an inner model, tune an absolute threshold, refit a different model on more data, and assume the same score threshold transfers.** [ADR 0003](../adr/0003-next-session-development-calibration-and-deployment-gate.md) records earlier instability from that pattern. The proposed exact-ensemble decision block avoids that assumption but uses fewer rows to fit the network; compare its cost honestly. A coherent chronological cross-fitted calibrated ensemble is another option, but needs a specified inference procedure and tests. Current saved outer predictions can diagnose errors; they cannot retrospectively choose a deployable threshold.

[Optuna's official tutorial](https://optuna.readthedocs.io/en/stable/tutorial/20_recipes/002_multi_objective.html) supports optimizing multiple objectives and examining a Pareto frontier. That supports retaining both metrics during research, but a Pareto point can still miss a baseline. Apply the explicit feasibility gate above. Inspect the repository's installed API before implementation; current online docs can describe a newer version.

### 2. Make the existing indicator CNN smaller and more semantically structured

Local inspection shows that Tatane selects 225 indicators, sorts their original indices, reshapes them into 15x15 and repeats the same image in three channels. The repeated channels add no new observations, and selected neighbors in the square are not guaranteed to be economically related. Proposed already gives its 8x6 family/lookback grid meaningful axes and convolves across lookbacks before mixing all families. These are facts about the current code; the claim that a different inductive bias may help is a hypothesis.

Tatane's first dense layer maps 588 flattened values to 100 units: 58,900 parameters, approximately 97.3% of its total. Removing two repeated channels saves only 200 convolution weights; it is not a major capacity reduction. A smaller dense layer of 16 or 32 units, or a carefully tested pooling head, is the more direct capacity ablation. Proposed already has only 7,297 parameters, so shrinking it is not automatically the right fix. Pooling can discard useful horizon-specific information and must be compared rather than assumed beneficial.

**Proposed bounded architecture ablations:**

- Keep each family as a channel and ordered lookbacks as the convolution axis. Compare the original representation with a compact Conv1D across lookback index plus a small head; record the actual trading-minute positions because the six Proposed horizons are not equally spaced.
- For Proposed, test narrower filters and a smaller or pooled head while retaining its family/lookback semantics. Compare skip connections separately rather than introducing many simultaneous changes.
- For Tatane, compare a one-channel equivalent input and a structured family-by-horizon representation against the original square. Keep original baselines and input-matched linear/MLP controls; arbitrary image reshaping should earn its place empirically.
- Compare genuinely distinct indicator-level, backward-change and missingness/coverage channels instead of three repeated copies, as an isolated feature experiment using training-fitted preprocessing. This is a proposed source of information, not a demonstrated improvement. Do not fill prices or impute targets.

[Gorishniy et al., NeurIPS 2021](https://proceedings.nips.cc/paper_files/paper/2021/hash/9d86d83f925f2149e9edb0ac3b49229c-Abstract.html) found tuned MLP and ResNet-like networks strong tabular comparators and no universally superior neural/tree method. [Grinsztajn et al., NeurIPS 2022](https://arxiv.org/abs/2207.08815) investigated tabular inductive biases, including sensitivity to uninformative features and orientation. Their benchmark results motivate appropriate controls; they do not establish a winner for these stocks.

### 3. Test a true chronological temporal CNN, rather than a larger artificial image

[Bai, Kolter and Koltun](https://arxiv.org/abs/1803.01271) evaluate generic temporal convolutions against recurrent networks on sequence benchmarks; the [author implementation](https://github.com/locuslab/TCN) provides causal, dilated, residual convolution building blocks. Those tasks are not next-session Thai stock direction, so their results do not predict this campaign's scores.

**Proposed candidate:** two or three small residual temporal blocks, initially 16 or 32 channels, using causal convolutions over chronological normalized candle features. Include return, intrabar range, relative volume and missingness/time-gap information; retain the exact source cutoff. Use fixed trading-minute history and receptive-field horizons across 30/15/10/5/1-minute inputs, not a fixed candle count that changes the economic lookback. Carry phase/session boundaries explicitly and preserve absent scheduled slots. Compare with regularized Logistic Regression on the same flattened inputs and a small nonconvolutional model. This changes the representation and requires a new documented configuration, not merely swapping a layer in the original image CNN.

If normalization is needed, test it separately. [Wu and He's Group Normalization paper](https://arxiv.org/abs/1803.08494) defines normalization independent of batch size and demonstrates benefits in small-batch vision settings. It provides a mechanism to investigate, not evidence that these 32/64-example financial batches need it or that it must outperform the current unnormalized CNN.

### 4. Combine complementary predictions with a small, honestly trained blend

The best standalone ADVANC tabular Logistic Regression has BA 56.07% but accuracy 55.60%; Tatane 1m has BA 55.11% and accuracy 61.96%. Different aggregate scores do not prove complementary errors, so inspect paired errors before blending. KBANK's best CNN also needs fewer false Up calls, not merely more positive predictions.

[VotingClassifier documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.VotingClassifier.html) describes weighted probability averaging and recommends soft voting for well-calibrated classifiers. [StackingClassifier documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.StackingClassifier.html) fits its final classifier from cross-validated predictions and warns of overfitting when the same in-sample predictions train the combiner. Its default folds are not a causal walk-forward design.

**Proposed experiment:** a small convex blend `a*p_CNN + (1-a)*p_tabular`, with `a` limited to 0.25, 0.5 and 0.75 plus the individual components as controls. Select weights and threshold using only earlier, chronologically out-of-sample predictions inside each outer training prefix. Apply the same exact-frozen-ensemble contract as stage 1: the fitted base models, optional calibration, blend and threshold used on the later decision block must form the inference procedure used on the outer block. Training a combiner on out-of-fold predictions and then refitting different base models can shift their score distributions; out-of-fold construction alone does not establish safe transfer. No outer outcome can choose a weight for that same outer block. Do not globally fit the blend on all saved outer predictions and then report those predictions as its validation score. Treat the blend as a new model family, not as proof that the CNN alone beats its baseline. Current three-seed CNN averaging already provides an ensemble control.

### 5. Treat calibration, loss, recency and augmentation as controlled secondary ablations

[Scikit-learn's calibration guide](https://scikit-learn.org/stable/modules/calibration) recommends disjoint classifier/calibrator fitting data; it notes isotonic calibration's overfitting risk with small calibration samples and that sigmoid calibration preserves ranking. **Proposal:** compare no calibration with a simple sigmoid only when enough chronological calibration data remains. Calibration changes the mapping from scores to probabilities; it does not create new ranking information. Keep a separate decision block or an explicitly defined chronological cross-fitting scheme, and calibrate the actual inference ensemble.

The current CNNs already use unweighted BCE. [PyTorch's BCEWithLogitsLoss documentation](https://docs.pytorch.org/docs/main/generated/torch.nn.BCEWithLogitsLoss.html) explains that positive-class weights trade precision against recall. With KBANK already making too many false Up calls relative to true Up calls, automatically increasing positive weights or oversampling Up is not an evidence-based fix for both metrics. Keep plain BCE as control; any mild weighting or focal-loss ablation must meet both constraints. Do not transfer return/recency weighting from a different target or ignore zero-weight ties.

**Recency proposal:** compare the existing expanding history with only one predeclared trailing training window, preserving the same outer dates and purges; recent relevance may improve while statistical precision deteriorates. A supported `max_train_size` exists in [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html), but the best window length is an empirical question. Do not select it from the outer results.

[Zhang et al.'s original mixup paper](https://arxiv.org/abs/1710.09412) trains on convex combinations of examples and labels and reports gains on its image, speech and tabular benchmarks. **Lower-priority proposal:** one mild mixup ablation on normalized training-only features after simpler changes. Synthetic mixtures are not observed market paths; do not augment across held-out boundaries or assume label-preserving image rotations/flips of indicator grids. Keep raw targets and evaluation samples unchanged.

### 6. Keep a modern tabular neural challenger, without assuming greater complexity wins

[TabM, ICLR 2025](https://arxiv.org/abs/2410.24210), and its [official code](https://github.com/yandex-research/tabm), use parameter-efficient MLP ensembling and report strong tabular benchmark performance. This makes a small TabM-style candidate reasonable after an input-matched MLP/ResNet control. It is not a CNN and should be reported separately. The current models already average three seeds, so the relevant question is incremental value under matched information and budget. Do not copy a wide benchmark configuration blindly into approximately 1,900 daily labels; any package/dependency or framework decision belongs to a separately reviewed implementation scope.

## A bounded experiment ladder

These are proposed stages, not commands already executed or adopted training budgets. Agree on exact files, configurations, seeds, candidate counts and compute before implementation. Retain every unsuccessful candidate.

| Order | Experiment | What it resolves | Advance only when |
|---|---|---|---|
| 0 | Recompute baseline margins, class recalls, AUC, TP/FP, missingness and learning curves from saved development evidence | Whether ranking, thresholding, data quality or instability is the immediate bottleneck | Identities and metric arithmetic match; no leakage found |
| 1 | Original CNN + unchanged BCE, dual-metric inner selection, exact-ensemble later decision block | Whether a better decision rule can improve both metrics without a new representation | Same outer dates; positive paired margins; no outer threshold selection |
| 2 | One compact semantic indicator CNN against original CNN, input-matched LR and small MLP/ResNet | Whether the spatial layout/capacity is helping | Improvement survives matched features, budget and threshold procedure |
| 3 | One small chronological TCN against input-matched controls | Whether explicit temporal structure adds information | Cutoff, gap, receptive-field and restoration tests pass |
| 4 | Three predefined convex blend weights; optional simple calibration | Whether genuinely complementary errors can be combined | Earlier out-of-sample fitting only; benefit exceeds best component |
| 5 | One-at-a-time recency, mild weighting/mixup or small TabM challenger | Whether a specific remaining hypothesis improves the result | Incremental dual-metric gain survives the same procedure |
| 6 | Freeze a final per-stock procedure and collect independent future outcomes | Whether the selected procedure generalizes | Confirmation data was not already inspected or used in another campaign |

The priority is a robust procedure per stock, not forcing all twenty CNN stock/duration cases to pass. Keep the existing five timeframes and both stocks as the reference universe. A smaller screening subset is possible for compute, but must be declared before the next run and cannot be presented as a complete five-timeframe comparison; expand its experiment universe only when the earlier results justify it. The choice of research priorities from the current results is itself informed by viewed data, so new retrospective gains remain development evidence.

## Verification and evidence needed for a credible claim

- Unit/integration checks should mutate Outcome-date input rows and verify Prediction-date invariance; check purge inequalities, train-only selection/scaling/calibration, common labels, fixed trading-minute horizons and restored model scores.
- Compare each candidate and all baselines on identical dates; report all eight windows, arithmetic means, pooled metrics separately, class recalls, Up precision, predicted-Up rates, ROC-AUC, loss curves, selected epochs, parameter count, tuning budget, seeds and source/configuration hashes.
- Define success against the refreshed baselines before fitting. Keep both baseline margins, a diagnostic per-window pass count and uncertainty. A proposed practical margin such as +1 percentage point may help avoid promoting rounding noise, but requires agreement and is not a paper-derived universal cutoff.
- Use paired, dependence-aware resampling of aligned outcomes/predictions and recompute the intended statistic. [The arch time-series bootstrap documentation](https://arch.readthedocs.io/en/stable/bootstrap/timeseries-bootstraps.html) describes stationary and block bootstraps. A future analysis should preserve window identities when estimating mean-fold margins, inspect block-length sensitivity and state assumptions; an interval for pooled BA is not an interval for mean-fold BA. This research did not install `arch` or compute confirmation intervals.
- Predeclare the final comparison and handle multiple candidate/stock claims. [Cawley and Talbot, JMLR 2010](https://www.jmlr.org/papers/v11/cawley10a.html) show that selection-criterion overfitting can rival differences between algorithms. More architecture/search trials can increase selection bias without creating more independent evidence.
- `noon_20261027` records `test_scored: false`, but the [earlier research note](accuracy-improvement-evidence.md) and [ADR 0003](../adr/0003-next-session-development-calibration-and-deployment-gate.md) document historical holdout exposure in earlier workflows. New target labels do not automatically make already viewed market dates a pristine holdout. Verify exposure across campaigns; use genuinely unviewed forward outcomes for a strong confirmation claim.

## Boundaries and next implementation scope

No primary source guarantees that both stocks can beat these baselines on both metrics. ADVANC already has two descriptive passing CNN candidates; KBANK's weak ranking signal and excess false Up calls make the goal materially harder. A negative experiment is a valid outcome. Do not alter ties, discard difficult dates, weaken Logistic Regression, force balanced predicted classes or use the historical test to manufacture a pass.

The recommended next deliverable is an implementation specification for stage 1, with the exact ensemble/decision-block procedure, baseline refresh, dual-metric selection rule, artifacts and acceptance tests. Changes to evaluation/threshold contracts require documenting their relationship to ADRs 0003 and 0004. New architectures can follow as explicitly named candidates after that comparison. The user has permitted architecture changes; this research deliverable contains no implementation or training. Any subsequent run needs a concrete scope consistent with the repository's approval workflow.

Research verification: primary pages and original abstracts/author repositories linked above were inspected; local architecture and selection claims were checked against current source. Local metric and error diagnostics were recomputed read-only from saved campaign JSON by the parent research task. No new threshold was selected. Documentation links, Markdown structure and whitespace are checked before delivery; no Python/model/CI tests are necessary for this Markdown-only note.
