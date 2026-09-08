# Task 2 Three-Model Expanding-Window Comparison

Status: ready-for-agent

## Problem Statement

Task 2 currently evaluates the v3 artificial neural network candidates on a single chronological validation split and a three-fold fixed-width sliding-window procedure. Only the MLP is competitive. The walk-forward implementation supports only that model, discards older observations as folds advance, and selects its probability threshold on the same fold it reports. The project therefore lacks a fair comparison of the selected ANN against conventional machine-learning models under a true expanding-window protocol.

The existing results are also unusually strong for daily equity-direction prediction. Much of the signal comes from same-day intraday features, especially the return from the open to the feature cutoff. Although the current structural check indicates that the cutoff precedes the closing-price label, the result exceeds the repository's leakage-investigation threshold and needs stronger raw-bar lineage, mutation, alignment, negative-control, and ablation evidence.

## Solution

Build one shared, leakage-safe workflow for the existing v3 MLP, L2 Logistic Regression, and scikit-learn HistGradientBoosting. Keep the ANN in its current architecture and place each conventional model in its own package. Reuse the v3 data, feature, target, split, weighting, evaluation, and reporting contracts rather than copying them.

For every symbol and model, fit preprocessing on chronological selector-training data, perform backward feature elimination by retraining the real model from scratch for every candidate subset, and freeze the subset with the best selector-validation balanced accuracy. Tune the frozen subset with a 50-trial Optuna study, then freeze the selected hyperparameters. Evaluate the resulting specification on three untouched expanding outer folds. Each fold uses chronological inner validation for threshold selection and ANN early stopping, then refits on the complete outer-training prefix before scoring its outer-validation block.

The folds train on 70%, 75%, and 80% prefixes and evaluate on the following disjoint 5% blocks. The final 15% test period remains untouched. After outer evaluation, produce final candidate bundles fitted on the complete 85% development history without evaluating the test period.

Run a dedicated leakage audit before accepting model results. It must prove raw timestamp lineage, cutoff invariance, target timing, chronological alignment, and training-only weight calculation, and show expected behavior under permutation, target shifting, and intraday-feature ablations. A structural failure stops the comparison.

## User Stories

1. As a Task 2 researcher, I want to compare the selected MLP with a linear baseline, so that I can measure whether ANN complexity adds useful predictive power.
2. As a Task 2 researcher, I want to compare the MLP with a nonlinear tree model, so that I can test whether tabular interactions explain the signal better.
3. As a reviewer, I want all three models to consume the same observations, cutoff, target, and feature pool, so that their results are comparable.
4. As a reviewer, I want each symbol modeled separately, so that KBANK and ADVANC never contaminate one another.
5. As a maintainer, I want each conventional model in its own package, so that implementation and outputs have clear ownership.
6. As a maintainer, I want shared pipeline logic reused, so that model packages cannot drift to different samples or folds.
7. As an experimenter, I want preprocessing learned from training rows only, so that validation distributions cannot influence transformations.
8. As an experimenter, I want feature selection after preprocessing, so that selection sees the representation used by the model.
9. As an experimenter, I want elimination to start with all 15 features and remove one per iteration, so that the complete subset path is recorded.
10. As an experimenter, I want the three-feature subset scored before selection stops, so that compact candidates are considered.
11. As a reviewer, I want the ranking estimator refitted after every removal, so that importance reflects the current subset.
12. As a reviewer, I want the real candidate model retrained from scratch at every iteration, so that no fitted state contaminates a new feature set.
13. As an experimenter, I want subsets scored by balanced accuracy at threshold 0.5, so that class imbalance and threshold search do not distort selection.
14. As an experimenter, I want tied subset scores resolved in favor of fewer features, so that unsupported complexity is removed.
15. As a reviewer, I want a subset selected independently per symbol/model, so that different relationships and model biases are represented.
16. As a reviewer, I want the subset frozen before expanding evaluation, so that outer-fold labels cannot redefine the tested model.
17. As an experimenter, I want 50 Optuna trials per symbol/model after selection, so that results do not depend on arbitrary settings.
18. As a reviewer, I want tuning confined to the initial chronological selection period, so that all outer folds remain unbiased.
19. As an experimenter, I want the MLP search to cover learning rate, weight decay, dropout, hidden units, and batch size, so that its training recipe is tuned.
20. As an experimenter, I want Logistic Regression to tune regularization and class weighting, so that its linear boundary is appropriately constrained.
21. As an experimenter, I want HistGradientBoosting to tune learning rate, iterations, leaves, depth, minimum leaf size, and L2 regularization, so that its capacity is controlled.
22. As a reviewer, I want every study to record dates, features, seed, objective, parameters, and configuration identity, so that it is reproducible.
23. As a researcher, I want three expanding folds, so that later models retain all earlier observations.
24. As a reviewer, I want 70/5, 75/5, and 80/5 fold geometry, so that the original development and reserved-test boundaries remain meaningful.
25. As a reviewer, I want outer labels excluded from preprocessing, selection, tuning, early stopping, and threshold choice, so that scores represent unseen periods.
26. As an ANN experimenter, I want inner validation to select the MLP stopping epoch, so that training duration is chosen chronologically.
27. As an ANN experimenter, I want a fresh full-prefix refit for that fixed epoch count, so that every available pre-fold observation is used.
28. As a classifier user, I want the probability threshold selected on inner validation and frozen for the outer fold, so that reported classifications do not use evaluation labels.
29. As a reviewer, I want recency weights anchored to each training end, so that future validation dates cannot alter training weights.
30. As a model user, I want MLP and HistGradientBoosting probabilities averaged across three seeded fits, so that stochastic variance is reduced.
31. As a reviewer, I want Logistic Regression represented by one deterministic fit, so that duplicate estimators are not called an ensemble.
32. As a reviewer, I want accuracy, balanced accuracy, F1-Up, and confusion matrices per fold, so that performance is visible beyond one headline number.
33. As a reviewer, I want fold dates, row counts, thresholds, features, and hyperparameters with the metrics, so that each result can be audited.
34. As a project owner, I want models ranked separately for KBANK and ADVANC, so that each symbol can select its own winner.
35. As a project owner, I want mean outer-fold balanced accuracy to rank models, so that the primary metric stays consistent.
36. As a project owner, I want ties resolved by lower fold standard deviation and then model simplicity, so that stability and maintainability decide equivalent results.
37. As a model user, I want final bundles trained on all 85% development history, so that candidates are ready for a separately authorized final evaluation.
38. As a reviewer, I want the final 15% test period untouched, so that it remains valid for one final report.
39. As a leakage auditor, I want every feature traced to raw 10-minute timestamps, so that post-cutoff input cannot enter through resampling.
40. As a leakage auditor, I want changing bars at or after 16:00 to leave every feature unchanged, so that the cutoff guarantee is behavioral.
41. As a leakage auditor, I want the target traced to a later closing bar, so that feature and label timing is correct.
42. As a leakage auditor, I want dates checked across warmup and split boundaries, so that rows cannot receive adjacent-day labels accidentally.
43. As a leakage auditor, I want shuffled and one-day-shifted targets to fall toward chance, so that suspicious alignment is exposed.
44. As a leakage auditor, I want ablations without the open-to-cutoff return and without both intraday features, so that their contribution is quantified.
45. As a project owner, I want structural audit failures to stop execution, so that invalid results cannot be published.
46. As a maintainer, I want machine-readable selection, tuning, fold, audit, and bundle metadata, so that reports can be regenerated.
47. As a collaborator, I want one concise combined report plus model-specific records, so that I can inspect both conclusions and evidence.
48. As a maintainer, I want the workflow callable from Python and the command line, so that tests and experiments use the same implementation.

## Implementation Decisions

- The candidates are the v3 MLP, L2 Logistic Regression, and scikit-learn HistGradientBoosting. The GRU is excluded.
- The ANN remains in its current architecture. Each conventional model gets a separate package with its adapter and generated outputs.
- One shared orchestration seam owns chronological selection, optimization, expanding folds, final refitting, metrics, metadata, and reporting. Adapters provide preprocessing, fitting, probability prediction, parameter suggestion, and serialization.
- The workflow retains the 30-minute data contract, 16:00 cutoff convention, same-day Up/Down target, 15-feature pool, separate per-symbol fitting, and train-only learned preprocessing.
- Quantile transformation is fitted for MLP and Logistic Regression. HistGradientBoosting uses identity numeric preprocessing.
- Feature selection runs independently per symbol/model on an inner chronological split within the original training period.
- Backward elimination refits its training-only ranking proxy, removes the lowest-ranked feature, and retrains the actual model from scratch for each candidate.
- Candidates use selector-validation balanced accuracy at threshold 0.5. The three-feature subset is scored, and ties favor fewer features.
- Selected features are frozen before hyperparameter optimization and outer evaluation.
- Optuna runs 50 trials per symbol/model. Each trial creates fresh model and preprocessing state and optimizes balanced accuracy at threshold 0.5.
- MLP tuning covers learning rate, weight decay, dropout, hidden width, and batch size. Logistic Regression covers regularization and class weighting. HistGradientBoosting covers learning rate, iterations, leaf count, depth, minimum leaf size, and L2 regularization.
- Hyperparameters are frozen after the initial study and never retuned against outer folds.
- Outer folds train on 70%, 75%, and 80% prefixes and evaluate on the following disjoint 5% blocks.
- Each training prefix reserves its latest chronological 15% for inner decisions. Outer labels are used only for final fold metrics.
- After inner decisions, preprocessing and the model are refitted on the complete training prefix. MLP refitting uses the selected fixed epoch count.
- Recency weights use the applicable training end as their reference date. Only training weights affect fitting.
- MLP and HistGradientBoosting use three seeded probability-averaged members. Logistic Regression uses one deterministic member. Search stages use one member.
- Fold records include bounds, counts, features, hyperparameters, threshold, seeds, accuracy, balanced accuracy, F1-Up, and confusion counts.
- Final bundles are trained on the complete 85% development period. The final 15% test period is not loaded for selection, tuning, expanding evaluation, ranking, ablations, or metric reporting.
- Winners are selected independently per symbol by mean outer-fold balanced accuracy, with ties broken by lower standard deviation and then model simplicity.
- The leakage audit gates publishable comparison results. Evidence covers raw timestamp lineage, post-cutoff mutation invariance, target timing, day alignment, split boundaries, weight anchoring, shuffled and shifted targets, and intraday-feature ablations.
- Existing NumPy, pandas, scikit-learn, PyYAML, joblib, PyTorch, and Optuna dependencies are sufficient; no new model library is added.
- Generated artifacts stay local under repository ignore rules. Reusable code, configuration, tests, documentation, and small summaries are reviewable changes.

## Testing Decisions

- Tests assert externally observable behavior rather than private helper call sequences.
- The highest workflow seam uses a compact synthetic chronological dataset and lightweight settings to cover preprocessing, selection, tuning, folds, final refitting, and report generation.
- Fold tests verify exact 70/5, 75/5, and 80/5 boundaries, increasing training sizes, disjoint validation blocks, and exclusion of the final 15%.
- Selection tests verify the full-to-three-feature trace, one removal per iteration, smaller-subset tie handling, and fresh model and preprocessing state for every score.
- Isolation tests perturb selector and outer validation separately to prove they cannot alter earlier preprocessing, training weights, frozen features, frozen parameters, or prior models.
- MLP tests verify that inner validation chooses an epoch count and a fresh full-prefix fit uses that fixed count without outer labels.
- Adapter tests verify fitting, probability output, seeded behavior, feature-name preservation, and save/load prediction equivalence through the workflow seam.
- Weight tests verify training-end anchoring and invariance when later validation dates are added.
- Report tests verify fields, confusion counts, means, standard deviations, deterministic ranking, and links to configuration and study records.
- The leakage-audit seam is tested independently. Valid fixtures pass, while injected post-cutoff input, date shifts, and target contamination fail with useful evidence.
- Mutation tests alter values at and after 16:00 and assert feature invariance; a pre-cutoff control mutation must change the expected features.
- Negative-control and ablation tests record degraded or changed scores without modifying the frozen primary model specification.
- Existing v3 dataset, feature, target, evaluation, selection, model, prediction, reporting, and walk-forward tests remain passing prior art.
- Final verification includes Python syntax compilation, all affected tests, documentation review, whitespace checks, and working-tree inspection.

## Out of Scope

- Evaluating or tuning against the reserved final 15% test period.
- Replacing or re-evaluating the GRU.
- Adding XGBoost, LightGBM, or another external model dependency.
- Changing the target, cutoff, horizon, symbols, or raw-data source.
- Mutating immutable raw data or overwriting historical experiment records.
- Requiring one model family to win for both symbols.
- Publishing commits, branches, pull requests, GitHub issues, or remote artifacts.
- Deploying bundles or generating live trading decisions.

## Further Notes

- The three expanding blocks are development-validation folds, even when called an expanding-window test. The final test period remains reserved.
- Feature selection and tuning share the initial selector-validation period. Their scores are model-selection evidence, while the untouched outer folds provide comparison estimates.
- The existing high MLP score triggers stronger investigation but does not by itself prove leakage. Structural gates must pass, and negative controls and ablations must appear beside the main results.
- Model-native training differs while the task and evaluation contract remain identical. Focal loss, scheduling, and early stopping apply to MLP; conventional models use native objectives and regularization.
- The local tracker is used because repository configuration records unavailable GitHub access. The spec may be moved if the tracker changes later.
