# 04: Tune and freeze the selected MLP configuration

**What to build:** Tune the selected MLP feature subset for each symbol with a reproducible 50-trial Optuna study confined to the initial selector period. Freeze the best parameters for later expanding evaluation and preserve enough study metadata to reproduce and audit the decision.

**Blocked by:** 03: Select MLP features without leaking fitted state.

**Status:** resolved

- [x] Each symbol receives an independent 50-trial study over learning rate, weight decay, dropout, hidden width, and batch size.
- [x] Every trial starts with fresh MLP, optimizer, preprocessing, and random state.
- [x] Trials train on selector-training data and optimize selector-validation balanced accuracy at threshold 0.5 using only the frozen selected features.
- [x] No outer-fold or reserved-test observation can affect a trial, pruning decision, or winning parameters.
- [x] The best parameters are frozen after the study and later workflow stages cannot retune them.
- [x] Study output records symbol, model, chronological boundaries, selected features, search space, trial count, seed, best objective, best parameters, configuration identity, and completed trial summaries.
- [x] Repeating a compact seeded study produces the same winning trial and parameters.
- [x] A command-line run and a Python call produce equivalent study records.

## Answer

Completed two seeded 50-trial MLP Optuna studies on the frozen selector periods and stored their trials, boundaries, features, objective, seed, best parameters, and configuration identity.
