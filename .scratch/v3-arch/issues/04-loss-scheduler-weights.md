# 04: Loss / scheduler / sample-weight training upgrade

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective:
training that consumes per-sample weights through a weighted binary focal loss with a
cosine-annealing-with-warm-restarts scheduler, applied to both the MLP and GRU model families, so
gradients concentrate on high-magnitude, recent signals instead of unweighted BCE.

**Blocked by:** #03 (Baseline training + run seam).

- [ ] A `WeightedBinaryFocalLoss` computes elementwise BCELogits, multiplies by
      `(1 - pt)**gamma * weight`, and reduces by mean; gamma defaults per config `focal_gamma`
      (2.0); positive-class weighting is removed.
- [ ] The MLP and GRU datasets yield `(X, y, weight)` triples so every batch carries the precomputed
      sample weight.
- [ ] Both `train_mlp` and `train_gru` use `CosineAnnealingWarmRestarts` with config-driven T_0=10,
      T_mult=2, eta_min=0 alongside early stopping.
- [ ] A training run with weights+focal+scheduler reproduces its experiment (same seed → same
      train/val metrics) and emits the updated metrics/artifacts.
- [ ] Validation loss drives early stopping and best-state selection in both model families.