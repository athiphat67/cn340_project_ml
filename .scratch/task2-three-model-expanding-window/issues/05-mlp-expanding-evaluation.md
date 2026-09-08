# 05: Evaluate and refit the MLP with three expanding folds

**What to build:** Evaluate the frozen MLP specification through the three agreed expanding outer folds, using inner validation only for threshold and stopping-epoch decisions. Refit fresh three-member ensembles on complete training prefixes, report untouched outer-fold performance, and create final candidate bundles from the complete 85% development history.

**Blocked by:** 04: Tune and freeze the selected MLP configuration.

**Status:** resolved

- [x] Each fold uses the frozen per-symbol feature subset and hyperparameters without consulting its outer-validation labels.
- [x] Inner validation selects the stopping epoch and probability threshold for each fold.
- [x] Three fresh seeded MLP members are refitted on the complete outer-training prefix for the fixed epoch count and their probabilities are averaged.
- [x] Outer-validation rows affect only final fold metrics and confusion-matrix counts.
- [x] Fold records contain dates, row counts, selected features, parameters, threshold, seeds, accuracy, balanced accuracy, F1-Up, and true-negative, false-positive, false-negative, and true-positive counts.
- [x] Training size grows monotonically while outer-validation blocks remain disjoint and chronological.
- [x] A final three-member bundle per symbol is refitted on all 85% development rows using an inner-selected epoch count and threshold.
- [x] Saving and restoring each final bundle preserves predictions within numerical tolerance.
- [x] The final 15% test period is never loaded or evaluated.

## Answer

Completed all six MLP outer folds, fresh three-seed full-prefix refits, inner-only epoch/threshold decisions, fold metrics, and two final 85% development bundles.
