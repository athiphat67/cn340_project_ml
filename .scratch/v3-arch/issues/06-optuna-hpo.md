# 06: Optuna hyperparameter optimization

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective: an
`--optimize` path runs an Optuna study that maximizes validation balanced accuracy over learning
rate, weight decay, dropout, hidden units, and the sample-weight decay; prunes unpromising trials;
saves the best configuration and study artifact; and trains + bundles the final best model as an
ensemble so the best result is immediately usable and reproducible.

**Blocked by:** #05 (Multi-seed ensemble training + averaged prediction).

- [ ] An `--optimize` entry point exists that bypasses single-run training and launches an Optuna
      study on the configured data.
- [ ] The objective maximizes validation balanced accuracy over `lr` (log 1e-5–1e-2), `weight_decay`
      (log 1e-6–1e-1), `dropout` (0.1–0.5), hidden `units` (32/64/128), and the sample-weight
      `lambda`.
- [ ] `MedianPruner(n_warmup_steps=10)` prunes trials whose validation loss at a given epoch is worse
      than the median of previous trials at that epoch.
- [ ] On completion: best hyperparameters are written to `best_hparams_{symbol}_{model}.json`, the
      study is stored for reproducibility, and the final best model is trained + bundled as an
      ensemble.
- [ ] A small `n_trials` dry run confirms pruning fires and all artifacts are produced.
- [ ] A subsequent normal training run can load the best-hparams JSON to reproduce the best config.