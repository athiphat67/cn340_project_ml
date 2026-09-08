# Task 2 Three-Model Expanding-Window Comparison

Outer development folds only; the reserved final test period was not evaluated.

Structural raw-bar audits passed before model evaluation. Preprocessing, feature selection, hyperparameter tuning, threshold choice, and early stopping use training-prefix data only.

## Ranking

| Symbol | Winner | Model | Mean balanced accuracy | Std | Mean accuracy | Mean F1-Up | Selected features |
|---|:---:|---|---:|---:|---:|---:|---|
| ADVANC | yes | logreg | 0.8382 | 0.0276 | 0.8304 | 0.8143 | gap, r_open_to_cutoff, vwap_drift |
| ADVANC |  | mlp | 0.8232 | 0.0091 | 0.8129 | 0.7984 | gap, r_open_to_cutoff, vwap_drift |
| ADVANC |  | histgb | 0.7947 | 0.0464 | 0.7807 | 0.7801 | r1, rv5, gap, gap_atr, r_open_to_cutoff |
| KBANK | yes | mlp | 0.8320 | 0.0464 | 0.8304 | 0.8179 | r1, r2, r20, mom_diff_1_5, rsi14, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK |  | histgb | 0.8270 | 0.0231 | 0.8216 | 0.8173 | r2, r5, r20, mom_diff_1_5, rsi14, rv5, vol_z20, vol_trend5, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK |  | logreg | 0.6203 | 0.0937 | 0.5965 | 0.6863 | gap_rv_ratio, r_open_to_cutoff, vwap_drift |

## Fold evidence

| Symbol | Model | Fold | Train period | Validation period | Threshold | Balanced accuracy | Accuracy | F1-Up | TN/FP/FN/TP |
|---|---|---:|---|---|---:|---:|---:|---:|---|
| ADVANC | histgb | 1 | 2017-05-17 to 2023-11-01 (1567) | 2023-11-02 to 2024-04-22 (114) | 0.48 | 0.8243 | 0.7982 | 0.7767 | 51/20/3/40 |
| ADVANC | histgb | 2 | 2017-05-17 to 2024-04-22 (1681) | 2024-04-23 to 2024-10-08 (114) | 0.36 | 0.7292 | 0.7105 | 0.7481 | 32/30/3/49 |
| ADVANC | histgb | 3 | 2017-05-17 to 2024-10-08 (1795) | 2024-10-09 to 2025-03-26 (114) | 0.58 | 0.8306 | 0.8333 | 0.8155 | 53/7/12/42 |
| ADVANC | logreg | 1 | 2017-05-17 to 2023-11-01 (1567) | 2023-11-02 to 2024-04-22 (114) | 0.50 | 0.8056 | 0.7807 | 0.7573 | 50/21/4/39 |
| ADVANC | logreg | 2 | 2017-05-17 to 2024-04-22 (1681) | 2024-04-23 to 2024-10-08 (114) | 0.58 | 0.8359 | 0.8333 | 0.8257 | 50/12/7/45 |
| ADVANC | logreg | 3 | 2017-05-17 to 2024-10-08 (1795) | 2024-10-09 to 2025-03-26 (114) | 0.70 | 0.8731 | 0.8772 | 0.8600 | 57/3/11/43 |
| ADVANC | mlp | 1 | 2017-05-17 to 2023-11-01 (1567) | 2023-11-02 to 2024-04-22 (114) | 0.50 | 0.8172 | 0.7895 | 0.7692 | 50/21/3/40 |
| ADVANC | mlp | 2 | 2017-05-17 to 2024-04-22 (1681) | 2024-04-23 to 2024-10-08 (114) | 0.50 | 0.8164 | 0.8070 | 0.8136 | 44/18/4/48 |
| ADVANC | mlp | 3 | 2017-05-17 to 2024-10-08 (1795) | 2024-10-09 to 2025-03-26 (114) | 0.68 | 0.8361 | 0.8421 | 0.8125 | 57/3/15/39 |
| KBANK | histgb | 1 | 2017-05-12 to 2023-10-31 (1562) | 2023-11-01 to 2024-04-19 (114) | 0.42 | 0.8343 | 0.8246 | 0.8113 | 51/15/5/43 |
| KBANK | histgb | 2 | 2017-05-12 to 2024-04-19 (1676) | 2024-04-22 to 2024-10-07 (114) | 0.44 | 0.7959 | 0.7895 | 0.7966 | 43/18/6/47 |
| KBANK | histgb | 3 | 2017-05-12 to 2024-10-07 (1790) | 2024-10-08 to 2025-03-25 (114) | 0.64 | 0.8509 | 0.8509 | 0.8440 | 51/9/8/46 |
| KBANK | logreg | 1 | 2017-05-12 to 2023-10-31 (1562) | 2023-11-01 to 2024-04-19 (114) | 0.50 | 0.7377 | 0.7193 | 0.7193 | 41/25/7/41 |
| KBANK | logreg | 2 | 2017-05-12 to 2024-04-19 (1676) | 2024-04-22 to 2024-10-07 (114) | 0.46 | 0.6148 | 0.5877 | 0.6928 | 14/47/0/53 |
| KBANK | logreg | 3 | 2017-05-12 to 2024-10-07 (1790) | 2024-10-08 to 2025-03-25 (114) | 0.50 | 0.5083 | 0.4825 | 0.6467 | 1/59/0/54 |
| KBANK | mlp | 1 | 2017-05-12 to 2023-10-31 (1562) | 2023-11-01 to 2024-04-19 (114) | 0.50 | 0.8210 | 0.8158 | 0.7961 | 52/14/7/41 |
| KBANK | mlp | 2 | 2017-05-12 to 2024-04-19 (1676) | 2024-04-22 to 2024-10-07 (114) | 0.54 | 0.7815 | 0.7807 | 0.7706 | 47/14/11/42 |
| KBANK | mlp | 3 | 2017-05-12 to 2024-10-07 (1790) | 2024-10-08 to 2025-03-25 (114) | 0.58 | 0.8935 | 0.8947 | 0.8868 | 55/5/7/47 |

## Leakage controls and intraday ablations

These diagnostics reuse each frozen feature set and hyperparameters. Shifted targets are non-circular; the boundary observation without an adjacent-day label is excluded.

| Symbol | Model | Diagnostic | Mean balanced accuracy | Change from primary |
|---|---|---|---:|---:|
| ADVANC | histgb | shuffled_target | 0.5165 | -0.2782 |
| ADVANC | histgb | prior_day_target | 0.8454 | +0.0507 |
| ADVANC | histgb | future_day_target | 0.5314 | -0.2633 |
| ADVANC | histgb | prior_day_target_without_gap | 0.8237 | +0.0290 |
| ADVANC | histgb | without_r_open_to_cutoff | 0.5414 | -0.2532 |
| ADVANC | histgb | without_intraday_features | 0.5414 | -0.2532 |
| ADVANC | logreg | shuffled_target | 0.4982 | -0.3400 |
| ADVANC | logreg | prior_day_target | 0.5193 | -0.3189 |
| ADVANC | logreg | future_day_target | 0.5018 | -0.3364 |
| ADVANC | logreg | prior_day_target_without_gap | 0.4764 | -0.3618 |
| ADVANC | logreg | without_r_open_to_cutoff | 0.6865 | -0.1517 |
| ADVANC | logreg | without_intraday_features | 0.5340 | -0.3042 |
| ADVANC | mlp | shuffled_target | 0.5342 | -0.2890 |
| ADVANC | mlp | prior_day_target | 0.5173 | -0.3060 |
| ADVANC | mlp | future_day_target | 0.4795 | -0.3437 |
| ADVANC | mlp | prior_day_target_without_gap | 0.5262 | -0.2970 |
| ADVANC | mlp | without_r_open_to_cutoff | 0.6866 | -0.1366 |
| ADVANC | mlp | without_intraday_features | 0.5592 | -0.2640 |
| KBANK | histgb | shuffled_target | 0.5053 | -0.3217 |
| KBANK | histgb | prior_day_target | 0.8311 | +0.0041 |
| KBANK | histgb | future_day_target | 0.4737 | -0.3533 |
| KBANK | histgb | prior_day_target_without_gap | 0.8015 | -0.0255 |
| KBANK | histgb | without_r_open_to_cutoff | 0.6383 | -0.1887 |
| KBANK | histgb | without_intraday_features | 0.5440 | -0.2830 |
| KBANK | logreg | shuffled_target | 0.4877 | -0.1326 |
| KBANK | logreg | prior_day_target | 0.5000 | -0.1203 |
| KBANK | logreg | future_day_target | 0.5000 | -0.1203 |
| KBANK | logreg | prior_day_target_without_gap | 0.5000 | -0.1203 |
| KBANK | logreg | without_r_open_to_cutoff | 0.5442 | -0.0761 |
| KBANK | logreg | without_intraday_features | 0.5256 | -0.0947 |
| KBANK | mlp | shuffled_target | 0.5052 | -0.3268 |
| KBANK | mlp | prior_day_target | 0.8418 | +0.0098 |
| KBANK | mlp | future_day_target | 0.4929 | -0.3391 |
| KBANK | mlp | prior_day_target_without_gap | 0.8299 | -0.0021 |
| KBANK | mlp | without_r_open_to_cutoff | 0.6879 | -0.1441 |
| KBANK | mlp | without_intraday_features | 0.6386 | -0.1934 |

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
