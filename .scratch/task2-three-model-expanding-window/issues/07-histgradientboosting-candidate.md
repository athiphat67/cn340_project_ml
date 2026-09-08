# 07: Add HistGradientBoosting as a complete comparison candidate

**What to build:** Add scikit-learn HistGradientBoosting in its own model package and carry it through the same gated workflow: identity numeric preprocessing, fresh backward selection, 50-trial tuning, three-member expanding evaluation, final development refitting, bundle restoration, and model-specific reports.

**Blocked by:** 05: Evaluate and refit the MLP with three expanding folds.

**Status:** resolved

- [x] The adapter uses validated numeric features without scale transformation and satisfies the same fit, probability, refit, and serialization contract.
- [x] Backward selection retrains a fresh HistGradientBoosting estimator for every subset and freezes independent selected features per symbol.
- [x] Each symbol receives 50 Optuna trials over learning rate, maximum iterations, leaf count, depth, minimum leaf size, and L2 regularization.
- [x] Studies use only the initial selector period, balanced accuracy at threshold 0.5, and fresh estimator state per trial.
- [x] Frozen parameters run through all three expanding folds with inner-selected thresholds.
- [x] Each fold refits three seeded estimators on the complete training prefix and averages their probabilities before scoring.
- [x] Model-specific records match the common chronology, metric, confusion, feature, parameter, seed, and configuration schema.
- [x] Final three-member bundles use all 85% development rows and restore prediction-equivalent probabilities.
- [x] No dependency beyond the existing scikit-learn and joblib stack is added.

## Answer

Added the separate HistGradientBoosting package and completed selection, two 50-trial studies, six outer folds, three-seed ensembles, diagnostics, and reloadable final bundles.
