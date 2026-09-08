# 01: Expose the MLP through the shared model workflow contract

**What to build:** Make the existing v3 MLP available through one model-neutral workflow contract that can fit on an inner chronological split, return probabilities, report its selected stopping epoch, refit from fresh state for a fixed number of epochs on a complete training prefix, and save and restore a prediction-equivalent bundle. Preserve the current standalone MLP behavior so the shared contract is an additive prefactor for later model comparison work.

**Blocked by:** None (can start immediately).

**Status:** resolved

- [x] The workflow contract represents model-specific preprocessing, fitting, probability prediction, parameter suggestion, final refitting, and serialization without embedding MLP-specific branches in the orchestrator.
- [x] An MLP fit learns its quantile transformation from training rows only and never fits preprocessing on inner- or outer-validation rows.
- [x] Inner-validation training reports a deterministic selected epoch count for a fixed seed and compact test configuration.
- [x] Fixed-epoch refitting creates a fresh MLP and fresh preprocessing state, consumes the complete supplied training prefix, and does not require validation labels.
- [x] The restored bundle produces the same probabilities as the saved model within numerical tolerance.
- [x] Existing v3 MLP experiment, prediction, and bundle behavior remains compatible and its existing targeted tests pass.
- [x] The contract is callable from Python and can be exercised through a minimal command-line workflow.

## Answer

Added the MLP adapter, selected-epoch metadata, fresh fixed-epoch full-prefix refitting, and prediction-equivalent joblib serialization without changing the existing standalone entry points.
