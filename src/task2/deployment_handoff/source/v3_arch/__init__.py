"""v3_arch: isolated intraday (30m) up/down classification pipeline for Task 2.

Self-contained implementation of the v3 architecture: resamples the local
10-minute SET extension masters into 30-minute bars, assembles one row per
trading day whose features use only bars up to the 16:00 cutoff, predicts the
same-day direction (close(day,16:30) vs close(prev_day,16:30)) of the 16:30
SET closing bar, trains MLP/GRU with a weighted
focal loss and multi-seed ensembling, optionally optimises hyperparameters with
Optuna, and emits v2-style reports. It imports only third-party libraries and
never the current Task 2 modules.
"""