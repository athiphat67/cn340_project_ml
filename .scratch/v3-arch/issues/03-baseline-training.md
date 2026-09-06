# 03: Baseline training + run seam

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective: an
MLP training run that reads the assembled dataset, scales with the quantile transform, trains against
validation, and emits metrics, a joblib bundle, an experiment JSON, and a `leaderboard_v3.csv` row —
the narrowest complete train→evaluate→artifact path, so infrastructure (scaler/device/seeding/bundle
I/O/leaderboard) is proven before the loss/scheduler upgrades.

**Blocked by:** #02 (Dataset assembly seam — features, target, VWAP, sample weights).

- [ ] `run_experiment --model mlp` trains on the train slice, evaluates train/valid, and returns exit 0.
- [ ] A joblib bundle is written containing model state, quantile-scaler state, feature names, seed,
      device, config hash, best validation loss, epochs trained, and history.
- [ ] An experiment JSON and a `leaderboard_v3.csv` row are written with task, pipeline_version v3,
      symbol, feature set, split windows/counts, seed, device, hyperparameters, and train/val metrics.
- [ ] Running the same seed twice reproduces identical train/val metrics and threshold.
- [ ] The test split is not used anywhere in training or evaluation.