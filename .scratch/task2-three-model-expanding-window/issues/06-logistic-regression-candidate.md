# 06: Add Logistic Regression as a complete comparison candidate

**What to build:** Add L2 Logistic Regression in its own model package and carry it through the same gated workflow as the MLP: train-only preprocessing, fresh backward selection, 50-trial tuning, three expanding outer folds, deterministic final refitting, bundle restoration, and model-specific reports.

**Blocked by:** 05: Evaluate and refit the MLP with three expanding folds.

**Status:** resolved

- [x] The model adapter uses a train-fitted quantile transformation and L2 Logistic Regression through the shared workflow contract.
- [x] Backward selection retrains a fresh preprocessing-and-model pipeline for every subset and produces independent frozen features for each symbol.
- [x] Each symbol receives 50 Optuna trials covering regularization strength and class weighting, scored on the initial selector validation at threshold 0.5.
- [x] Best hyperparameters are frozen before outer evaluation.
- [x] The candidate runs through all three expanding folds with inner-selected thresholds and one deterministic full-prefix refit per fold.
- [x] Training sample weights are anchored to the relevant prefix end and validation rows never receive fitting weight.
- [x] Model-specific records expose the same fold metrics, confusion counts, chronology, feature, hyperparameter, and configuration fields as the MLP records.
- [x] Final bundles are fitted on the full 85% development history and restore prediction-equivalent probabilities.
- [x] No dependency beyond the repository's existing scikit-learn and joblib stack is added.

## Answer

Added the separate Logistic Regression package and completed selection, two 50-trial studies, six outer folds, diagnostics, deterministic refits, and reloadable final bundles.
