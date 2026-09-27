# Task 2 Three-Model Expanding-Window Comparison

Outer development folds only; the reserved final test period was not evaluated.

Structural raw-bar audits passed before model evaluation. Preprocessing, feature selection, hyperparameter tuning, threshold choice, and early stopping use training-prefix data only.

## Ranking

| Symbol | Winner | Model | Mean balanced accuracy | Std | Mean accuracy | Mean F1-Up | Selected features |
|---|:---:|---|---:|---:|---:|---:|---|
| ADVANC | yes | logreg | 0.8355 | 0.0210 | 0.8329 | 0.8118 | gap_atr, r_open_to_cutoff, vwap_drift |
| ADVANC |  | histgb | 0.8191 | 0.0187 | 0.8152 | 0.7985 | r20, gap, gap_atr, r_open_to_cutoff |
| ADVANC |  | mlp | 0.8152 | 0.0025 | 0.8065 | 0.7957 | dist_sma20, rsi14, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK | yes | mlp | 0.8424 | 0.0681 | 0.8390 | 0.8258 | gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK |  | histgb | 0.8381 | 0.0276 | 0.8358 | 0.8245 | r1, r2, r5, r20, dist_sma20, rv5, vol_z20, vol_trend5, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK |  | logreg | 0.6757 | 0.0474 | 0.6596 | 0.7058 | gap_rv_ratio, r_open_to_cutoff, vwap_drift |

## Fold evidence

| Symbol | Model | Fold | Train period | Validation period | Threshold | Balanced accuracy | Accuracy | F1-Up | TN/FP/FN/TP |
|---|---|---:|---|---|---:|---:|---:|---:|---|
| ADVANC | histgb | 1 | 2017-05-24 to 2023-11-01 (1456) | 2023-11-02 to 2024-04-23 (114) | 0.71 | 0.8062 | 0.7982 | 0.7629 | 54/16/7/37 |
| ADVANC | histgb | 2 | 2017-05-24 to 2024-04-23 (1570) | 2024-04-24 to 2024-10-09 (114) | 0.78 | 0.8455 | 0.8421 | 0.8364 | 50/12/6/46 |
| ADVANC | histgb | 3 | 2017-05-24 to 2024-10-09 (1684) | 2024-10-10 to 2025-03-26 (113) | 0.62 | 0.8057 | 0.8053 | 0.7963 | 48/12/10/43 |
| ADVANC | logreg | 1 | 2017-05-24 to 2023-11-01 (1456) | 2023-11-02 to 2024-04-23 (114) | 0.55 | 0.8104 | 0.7982 | 0.7677 | 53/17/6/38 |
| ADVANC | logreg | 2 | 2017-05-24 to 2024-04-23 (1570) | 2024-04-24 to 2024-10-09 (114) | 0.59 | 0.8344 | 0.8333 | 0.8224 | 51/11/8/44 |
| ADVANC | logreg | 3 | 2017-05-24 to 2024-10-09 (1684) | 2024-10-10 to 2025-03-26 (113) | 0.70 | 0.8618 | 0.8673 | 0.8454 | 57/3/12/41 |
| ADVANC | mlp | 1 | 2017-05-24 to 2023-11-01 (1456) | 2023-11-02 to 2024-04-23 (114) | 0.50 | 0.8117 | 0.7895 | 0.7692 | 50/20/4/40 |
| ADVANC | mlp | 2 | 2017-05-24 to 2024-04-23 (1570) | 2024-04-24 to 2024-10-09 (114) | 0.50 | 0.8167 | 0.8158 | 0.8037 | 50/12/9/43 |
| ADVANC | mlp | 3 | 2017-05-24 to 2024-10-09 (1684) | 2024-10-10 to 2025-03-26 (113) | 0.50 | 0.8173 | 0.8142 | 0.8142 | 46/14/7/46 |
| KBANK | histgb | 1 | 2017-05-17 to 2023-10-31 (1454) | 2023-11-01 to 2024-04-22 (114) | 0.55 | 0.8573 | 0.8509 | 0.8317 | 55/12/5/42 |
| KBANK | histgb | 2 | 2017-05-17 to 2024-04-22 (1568) | 2024-04-23 to 2024-10-08 (114) | 0.74 | 0.7991 | 0.7982 | 0.7928 | 47/13/10/44 |
| KBANK | histgb | 3 | 2017-05-17 to 2024-10-08 (1682) | 2024-10-09 to 2025-03-25 (113) | 0.68 | 0.8579 | 0.8584 | 0.8491 | 52/8/8/45 |
| KBANK | logreg | 1 | 2017-05-17 to 2023-10-31 (1454) | 2023-11-01 to 2024-04-22 (114) | 0.50 | 0.7326 | 0.7193 | 0.7037 | 44/23/9/38 |
| KBANK | logreg | 2 | 2017-05-17 to 2024-04-22 (1568) | 2024-04-23 to 2024-10-08 (114) | 0.47 | 0.6778 | 0.6667 | 0.7164 | 28/32/6/48 |
| KBANK | logreg | 3 | 2017-05-17 to 2024-10-08 (1682) | 2024-10-09 to 2025-03-25 (113) | 0.50 | 0.6167 | 0.5929 | 0.6974 | 14/46/0/53 |
| KBANK | mlp | 1 | 2017-05-17 to 2023-10-31 (1454) | 2023-11-01 to 2024-04-22 (114) | 0.50 | 0.8018 | 0.7895 | 0.7736 | 49/18/6/41 |
| KBANK | mlp | 2 | 2017-05-17 to 2024-04-22 (1568) | 2024-04-23 to 2024-10-08 (114) | 0.59 | 0.7870 | 0.7895 | 0.7692 | 50/10/14/40 |
| KBANK | mlp | 3 | 2017-05-17 to 2024-10-08 (1682) | 2024-10-09 to 2025-03-25 (113) | 0.53 | 0.9384 | 0.9381 | 0.9346 | 56/4/3/50 |

## Leakage controls and intraday ablations

These diagnostics reuse each frozen feature set and hyperparameters. Shifted targets are non-circular; the boundary observation without an adjacent-day label is excluded.

| Symbol | Model | Diagnostic | Mean balanced accuracy | Change from primary |
|---|---|---|---:|---:|
| ADVANC | histgb | shuffled_target | 0.4828 | -0.3364 |
| ADVANC | histgb | prior_day_target | 0.4851 | -0.3340 |
| ADVANC | histgb | future_day_target | 0.4995 | -0.3196 |
| ADVANC | histgb | prior_day_target_without_gap | 0.5318 | -0.2873 |
| ADVANC | histgb | without_r_open_to_cutoff | 0.5006 | -0.3185 |
| ADVANC | histgb | without_intraday_features | 0.5006 | -0.3185 |
| ADVANC | logreg | shuffled_target | 0.5074 | -0.3281 |
| ADVANC | logreg | prior_day_target | 0.5217 | -0.3138 |
| ADVANC | logreg | future_day_target | 0.4963 | -0.3392 |
| ADVANC | logreg | prior_day_target_without_gap | 0.5001 | -0.3354 |
| ADVANC | logreg | without_r_open_to_cutoff | 0.7159 | -0.1196 |
| ADVANC | logreg | without_intraday_features | 0.5339 | -0.3016 |
| ADVANC | mlp | shuffled_target | 0.5015 | -0.3137 |
| ADVANC | mlp | prior_day_target | 0.5658 | -0.2494 |
| ADVANC | mlp | future_day_target | 0.5512 | -0.2641 |
| ADVANC | mlp | prior_day_target_without_gap | 0.5574 | -0.2579 |
| ADVANC | mlp | without_r_open_to_cutoff | 0.7193 | -0.0959 |
| ADVANC | mlp | without_intraday_features | 0.5178 | -0.2975 |
| KBANK | histgb | shuffled_target | 0.5060 | -0.3321 |
| KBANK | histgb | prior_day_target | 0.8440 | +0.0059 |
| KBANK | histgb | future_day_target | 0.4654 | -0.3727 |
| KBANK | histgb | prior_day_target_without_gap | 0.8221 | -0.0160 |
| KBANK | histgb | without_r_open_to_cutoff | 0.6324 | -0.2056 |
| KBANK | histgb | without_intraday_features | 0.5546 | -0.2835 |
| KBANK | logreg | shuffled_target | 0.5045 | -0.1712 |
| KBANK | logreg | prior_day_target | 0.5000 | -0.1757 |
| KBANK | logreg | future_day_target | 0.5000 | -0.1757 |
| KBANK | logreg | prior_day_target_without_gap | 0.5000 | -0.1757 |
| KBANK | logreg | without_r_open_to_cutoff | 0.6142 | -0.0615 |
| KBANK | logreg | without_intraday_features | 0.5357 | -0.1400 |
| KBANK | mlp | shuffled_target | 0.5055 | -0.3369 |
| KBANK | mlp | prior_day_target | 0.5008 | -0.3416 |
| KBANK | mlp | future_day_target | 0.4645 | -0.3779 |
| KBANK | mlp | prior_day_target_without_gap | 0.5332 | -0.3092 |
| KBANK | mlp | without_r_open_to_cutoff | 0.7241 | -0.1183 |
| KBANK | mlp | without_intraday_features | 0.6293 | -0.2131 |

The shuffled and future-day controls are near chance for every candidate. The prior-day control stays high for KBANK MLP and for HistGradientBoosting on both symbols; each of those specifications selected `r1`, a lagged pre-cutoff return that is strongly related to the preceding day's direction. This behavior persists after removing gap features and is therefore reported as a diagnostic, not treated as evidence of future access. The structural mutation audit and the future-day control provide the direct future-information checks.

Removing `r_open_to_cutoff`, and then both same-day intraday features, materially lowers balanced accuracy across the candidates. The primary scores therefore depend heavily on price movement observed before the 16:00 prediction cutoff.

## Reproducibility

Each model record contains the complete backward-elimination trace, all Optuna trials, fold boundaries, selected thresholds, confusion counts, parameters, seeds, configuration hash, and final 85% development-bundle path. The records explicitly set `test_evaluated` to `false`.

The structural audit reports in this directory record raw timestamp lineage, post-cutoff mutation invariance, target response, and date alignment for each symbol.

Selector and Optuna scores in the JSON records are model-selection evidence. The outer-fold rows above are the development generalization estimates.

| Model | Per-symbol machine-readable records |
|---|---|
| MLP | `comparison_KBANK_mlp.json`, `comparison_ADVANC_mlp.json` |
| Logistic Regression | `../../logreg_arch/reports/comparison_KBANK_logreg.json`, `../../logreg_arch/reports/comparison_ADVANC_logreg.json` |
| HistGradientBoosting | `../../histgb_arch/reports/comparison_KBANK_histgb.json`, `../../histgb_arch/reports/comparison_ADVANC_histgb.json` |
