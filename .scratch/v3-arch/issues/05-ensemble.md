# 05: Multi-seed ensemble training + averaged prediction

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective: a
single command trains several identical models with independent sequential seeds that ship in one
bundle with one shared scaler, and prediction averages their raw probabilities before the decision
threshold, stabilizing output.

**Blocked by:** #04 (Loss / scheduler / sample-weight training upgrade).

- [ ] `run_experiment --ensemble-size 3` trains three identical models on seeds 42, 43, 44 and stores
      all model state dictionaries plus one shared quantile-scaler state in a single joblib bundle.
- [ ] The bundle records the ensemble size and per-member seeds for reproducibility.
- [ ] Prediction loads the multi-member bundle and averages the N sigmoid probabilities before
      applying the decision threshold.
- [ ] A single-seed run (`--ensemble-size 1`) still works and produces a bundle/prediction compatible
      with the existing single-model contract.
- [ ] An experiment JSON records train/val metrics for the ensemble as a whole (or per member) and the
      leaderboard row is written.