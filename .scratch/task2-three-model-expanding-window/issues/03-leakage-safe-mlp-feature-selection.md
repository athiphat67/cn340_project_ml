# 03: Select MLP features without leaking fitted state

**What to build:** Run backward feature elimination end to end for the MLP independently for KBANK and ADVANC. Selection must occur after train-only preprocessing, refit the ranking estimator at every iteration, retrain a fresh MLP for every candidate subset, and freeze the subset with the best selector-validation balanced accuracy.

**Blocked by:** 01: Expose the MLP through the shared model workflow contract; 02: Enforce chronological partitions and structural leakage gates.

**Status:** resolved

- [x] Selection uses only the initial training period's chronological selector-training and selector-validation partitions.
- [x] The first candidate contains all 15 enabled features, one feature is removed per iteration, and the three-feature candidate is scored before stopping.
- [x] The ranking estimator and its preprocessing are freshly fitted using selector-training rows after every removal.
- [x] Every candidate subset creates fresh MLP and preprocessing state; no weights, optimizer state, scaler state, or early-stopping state carry into another iteration.
- [x] Candidate subsets are compared by selector-validation balanced accuracy at the fixed threshold 0.5.
- [x] Equal best scores select the candidate with fewer features.
- [x] The selected feature set is independent for each symbol and is frozen in a reproducible record containing the complete elimination trace, dates, seed, configuration identity, and scores.
- [x] Altering data outside the selector period cannot change the selected subset or trace.
- [x] The structural leakage audit must pass before feature selection can start.

## Answer

Completed independent real-data MLP backward elimination for both symbols from 15 through 3 features. Every candidate and ranking pass creates fresh train-only preprocessing and model state.
