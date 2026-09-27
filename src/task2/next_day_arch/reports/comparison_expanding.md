# Task 2 Next-Session Expanding-Window Comparison

Up means the next trading session's final close is strictly greater than the current session's final close. Features use only bars through 15:30 for a 16:00 prediction.

The protocol retains the chronological 70% train, 15% validation, and 15% historical test split by outcome date. Feature selection, tuning, calibration, and winner selection use only the first 85% development period through eight purged expanding windows; the initial prefix is 55% of development and the remaining rows form eight disjoint outer blocks. The final 15% is scored only after each specification is frozen.

The historical test period was already exposed during an earlier smoke run and is therefore reported transparently as previously exposed, not pristine. Production bundles are refitted separately on all labeled history after evaluation.

Training uses the same weighting and loss strategy as v3: absolute target-aligned return times exponential recency decay; weighted focal loss (gamma 2) for MLP, weighted logistic loss for Logistic Regression, and weighted binary log loss for HistGradientBoosting. Validation and test metrics are unweighted.

MLP and HistGradientBoosting retain 50-trial Optuna tuning on their original v3 feature pool. Logistic Regression uses a per-symbol official-close/peer pool, exhaustive Standard-versus-Quantile scaling and C tuning, and backward elimination. Its threshold is the median training score from the same fitted model, avoiding threshold transfer across refits.

| Symbol | Development winner | Model | Worst development BA | Mean development BA | Std | Mean AUC | Development accuracy | Development F1-Up | Test BA | Test accuracy | Test F1-Up | Selected features |
|---|:---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ADVANC | yes | logreg | 0.5324 | 0.5482 | 0.0109 | 0.5733 | 0.5502 | 0.4606 | 0.4929 | 0.4867 | 0.4852 | off_mean20, off_std20, peer_off_upfrac60, peer_off_dist_sma60 |
| ADVANC |  | mlp | 0.5000 | 0.5295 | 0.0323 | 0.5355 | 0.4979 | 0.4172 | 0.4901 | 0.4513 | 0.5714 | r1, r2, r5, mom_diff_1_5, dist_sma20, rsi14, rv5, vol_trend5, gap_rv_ratio, r_open_to_cutoff |
| ADVANC |  | histgb | 0.4341 | 0.5079 | 0.0485 | 0.4879 | 0.5222 | 0.3990 | 0.5441 | 0.5752 | 0.3628 | r5, r20, dist_sma20, vol_trend5, vwap_drift |
| KBANK | yes | logreg | 0.5058 | 0.5479 | 0.0318 | 0.5595 | 0.5543 | 0.4570 | 0.5392 | 0.5500 | 0.4436 | off_upfrac60, off_dist_ema40, off_dist_sma60, off_std20 |
| KBANK |  | histgb | 0.4482 | 0.5094 | 0.0304 | 0.4909 | 0.5095 | 0.3719 | 0.5195 | 0.4882 | 0.6360 | r2, mom_diff_1_5, rsi14, vol_z20, vol_trend5, vwap_drift |
| KBANK |  | mlp | 0.4453 | 0.4898 | 0.0274 | 0.4820 | 0.4941 | 0.2960 | 0.5000 | 0.4647 | 0.6345 | r1, r2, r5, r20, dist_sma20, rsi14, rv5, vol_trend5, gap_atr, vwap_drift |

## Fold evidence

| Symbol | Model | Fold | Training outcomes | Validation outcomes | Threshold | Balanced accuracy | ROC AUC | Accuracy | F1-Up |
|---|---|---:|---|---|---:|---:|---:|---:|---:|
| ADVANC | histgb | 1 | 2017-07-21 to 2021-12-07 (959) | 2021-12-09 to 2022-05-13 (98) | 0.370000 | 0.5091 | 0.4129 | 0.4490 | 0.6143 |
| ADVANC | histgb | 2 | 2017-07-21 to 2022-05-12 (1057) | 2022-05-18 to 2022-10-18 (98) | 0.650000 | 0.4651 | 0.4880 | 0.6122 | 0.0952 |
| ADVANC | histgb | 3 | 2017-07-21 to 2022-10-17 (1155) | 2022-10-19 to 2023-03-16 (99) | 0.570000 | 0.5275 | 0.5580 | 0.5556 | 0.2143 |
| ADVANC | histgb | 4 | 2017-07-21 to 2023-03-15 (1254) | 2023-03-17 to 2023-08-16 (98) | 0.610000 | 0.5582 | 0.5772 | 0.5918 | 0.4286 |
| ADVANC | histgb | 5 | 2017-07-21 to 2023-08-15 (1352) | 2023-08-17 to 2024-01-10 (98) | 0.510000 | 0.5248 | 0.4385 | 0.4592 | 0.5546 |
| ADVANC | histgb | 6 | 2017-07-21 to 2024-01-09 (1450) | 2024-01-11 to 2024-06-10 (99) | 0.580000 | 0.5854 | 0.5591 | 0.6162 | 0.4722 |
| ADVANC | histgb | 7 | 2017-07-21 to 2024-06-07 (1549) | 2024-06-11 to 2024-10-31 (98) | 0.490000 | 0.4341 | 0.4168 | 0.4388 | 0.3529 |
| ADVANC | histgb | 8 | 2017-07-21 to 2024-10-30 (1647) | 2024-11-01 to 2025-03-26 (99) | 0.590000 | 0.4593 | 0.4531 | 0.4545 | 0.4600 |
| ADVANC | logreg | 1 | 2017-07-21 to 2021-12-07 (959) | 2021-12-09 to 2022-05-13 (98) | 0.571088 | 0.5486 | 0.5108 | 0.5816 | 0.3692 |
| ADVANC | logreg | 2 | 2017-07-21 to 2022-05-12 (1057) | 2022-05-18 to 2022-10-18 (98) | 0.478325 | 0.5429 | 0.6143 | 0.5408 | 0.4304 |
| ADVANC | logreg | 3 | 2017-07-21 to 2022-10-17 (1155) | 2022-10-19 to 2023-03-16 (99) | 0.462403 | 0.5455 | 0.6210 | 0.5657 | 0.3582 |
| ADVANC | logreg | 4 | 2017-07-21 to 2023-03-15 (1254) | 2023-03-17 to 2023-08-16 (98) | 0.469365 | 0.5470 | 0.5741 | 0.5510 | 0.4884 |
| ADVANC | logreg | 5 | 2017-07-21 to 2023-08-15 (1352) | 2023-08-17 to 2024-01-10 (98) | 0.523646 | 0.5493 | 0.6015 | 0.5306 | 0.5208 |
| ADVANC | logreg | 6 | 2017-07-21 to 2024-01-09 (1450) | 2024-01-11 to 2024-06-10 (99) | 0.492992 | 0.5324 | 0.5547 | 0.5051 | 0.5243 |
| ADVANC | logreg | 7 | 2017-07-21 to 2024-06-07 (1549) | 2024-06-11 to 2024-10-31 (98) | 0.466318 | 0.5738 | 0.5732 | 0.5816 | 0.4675 |
| ADVANC | logreg | 8 | 2017-07-21 to 2024-10-30 (1647) | 2024-11-01 to 2025-03-26 (99) | 0.510982 | 0.5463 | 0.5370 | 0.5455 | 0.5263 |
| ADVANC | mlp | 1 | 2017-07-21 to 2021-12-07 (959) | 2021-12-09 to 2022-05-13 (98) | 0.490000 | 0.5000 | 0.5273 | 0.4388 | 0.6099 |
| ADVANC | mlp | 2 | 2017-07-21 to 2022-05-12 (1057) | 2022-05-18 to 2022-10-18 (98) | 0.390000 | 0.5000 | 0.5075 | 0.3163 | 0.4806 |
| ADVANC | mlp | 3 | 2017-07-21 to 2022-10-17 (1155) | 2022-10-19 to 2023-03-16 (99) | 0.550000 | 0.5000 | 0.4569 | 0.5354 | 0.0000 |
| ADVANC | mlp | 4 | 2017-07-21 to 2023-03-15 (1254) | 2023-03-17 to 2023-08-16 (98) | 0.520000 | 0.5862 | 0.5698 | 0.6020 | 0.5063 |
| ADVANC | mlp | 5 | 2017-07-21 to 2023-08-15 (1352) | 2023-08-17 to 2024-01-10 (98) | 0.490000 | 0.5000 | 0.5841 | 0.3980 | 0.5693 |
| ADVANC | mlp | 6 | 2017-07-21 to 2024-01-09 (1450) | 2024-01-11 to 2024-06-10 (99) | 0.530000 | 0.5572 | 0.5123 | 0.6162 | 0.3448 |
| ADVANC | mlp | 7 | 2017-07-21 to 2024-06-07 (1549) | 2024-06-11 to 2024-10-31 (98) | 0.520000 | 0.5336 | 0.6249 | 0.5510 | 0.1852 |
| ADVANC | mlp | 8 | 2017-07-21 to 2024-10-30 (1647) | 2024-11-01 to 2025-03-26 (99) | 0.490000 | 0.5593 | 0.5008 | 0.5253 | 0.6412 |
| KBANK | histgb | 1 | 2017-07-21 to 2021-12-01 (955) | 2021-12-03 to 2022-05-09 (97) | 0.480000 | 0.5349 | 0.5243 | 0.4639 | 0.5738 |
| KBANK | histgb | 2 | 2017-07-21 to 2022-05-06 (1052) | 2022-05-10 to 2022-10-20 (98) | 0.590000 | 0.5000 | 0.4786 | 0.5408 | 0.0000 |
| KBANK | histgb | 3 | 2017-07-21 to 2022-10-19 (1150) | 2022-10-25 to 2023-03-17 (98) | 0.590000 | 0.5000 | 0.4566 | 0.5510 | 0.0000 |
| KBANK | histgb | 4 | 2017-07-21 to 2023-03-16 (1248) | 2023-03-20 to 2023-08-17 (98) | 0.480000 | 0.5006 | 0.4853 | 0.5306 | 0.2069 |
| KBANK | histgb | 5 | 2017-07-21 to 2023-08-16 (1346) | 2023-08-18 to 2024-01-11 (98) | 0.450000 | 0.4482 | 0.4526 | 0.4490 | 0.4130 |
| KBANK | histgb | 6 | 2017-07-21 to 2024-01-10 (1444) | 2024-01-12 to 2024-06-10 (98) | 0.500000 | 0.5505 | 0.5730 | 0.5408 | 0.5263 |
| KBANK | histgb | 7 | 2017-07-21 to 2024-06-07 (1542) | 2024-06-11 to 2024-10-31 (98) | 0.400000 | 0.5000 | 0.4728 | 0.4694 | 0.6389 |
| KBANK | histgb | 8 | 2017-07-21 to 2024-10-30 (1640) | 2024-11-01 to 2025-03-25 (98) | 0.500000 | 0.5407 | 0.4837 | 0.5306 | 0.6167 |
| KBANK | logreg | 1 | 2017-07-21 to 2021-12-01 (955) | 2021-12-03 to 2022-05-09 (97) | 0.498935 | 0.5584 | 0.5601 | 0.5773 | 0.4675 |
| KBANK | logreg | 2 | 2017-07-21 to 2022-05-06 (1052) | 2022-05-10 to 2022-10-20 (98) | 0.499895 | 0.5419 | 0.5484 | 0.5408 | 0.5263 |
| KBANK | logreg | 3 | 2017-07-21 to 2022-10-19 (1150) | 2022-10-25 to 2023-03-17 (98) | 0.501178 | 0.5210 | 0.5000 | 0.5510 | 0.3125 |
| KBANK | logreg | 4 | 2017-07-21 to 2023-03-16 (1248) | 2023-03-20 to 2023-08-17 (98) | 0.498792 | 0.5409 | 0.5757 | 0.5306 | 0.5660 |
| KBANK | logreg | 5 | 2017-07-21 to 2023-08-16 (1346) | 2023-08-18 to 2024-01-11 (98) | 0.503431 | 0.5922 | 0.5700 | 0.6020 | 0.5301 |
| KBANK | logreg | 6 | 2017-07-21 to 2024-01-10 (1444) | 2024-01-12 to 2024-06-10 (98) | 0.501796 | 0.5223 | 0.5644 | 0.5000 | 0.5243 |
| KBANK | logreg | 7 | 2017-07-21 to 2024-06-07 (1542) | 2024-06-11 to 2024-10-31 (98) | 0.500101 | 0.6008 | 0.6095 | 0.6122 | 0.5000 |
| KBANK | logreg | 8 | 2017-07-21 to 2024-10-30 (1640) | 2024-11-01 to 2025-03-25 (98) | 0.505728 | 0.5058 | 0.5478 | 0.5204 | 0.2295 |
| KBANK | mlp | 1 | 2017-07-21 to 2021-12-01 (955) | 2021-12-03 to 2022-05-09 (97) | 0.480000 | 0.5000 | 0.4947 | 0.4021 | 0.5735 |
| KBANK | mlp | 2 | 2017-07-21 to 2022-05-06 (1052) | 2022-05-10 to 2022-10-20 (98) | 0.540000 | 0.5111 | 0.4818 | 0.5510 | 0.0435 |
| KBANK | mlp | 3 | 2017-07-21 to 2022-10-19 (1150) | 2022-10-25 to 2023-03-17 (98) | 0.540000 | 0.5000 | 0.4886 | 0.5510 | 0.0000 |
| KBANK | mlp | 4 | 2017-07-21 to 2023-03-16 (1248) | 2023-03-20 to 2023-08-17 (98) | 0.480000 | 0.4453 | 0.4709 | 0.4490 | 0.4000 |
| KBANK | mlp | 5 | 2017-07-21 to 2023-08-16 (1346) | 2023-08-18 to 2024-01-11 (98) | 0.510000 | 0.4490 | 0.4588 | 0.4898 | 0.1667 |
| KBANK | mlp | 6 | 2017-07-21 to 2024-01-10 (1444) | 2024-01-12 to 2024-06-10 (98) | 0.500000 | 0.5124 | 0.4476 | 0.5204 | 0.4471 |
| KBANK | mlp | 7 | 2017-07-21 to 2024-06-07 (1542) | 2024-06-11 to 2024-10-31 (98) | 0.470000 | 0.4783 | 0.5268 | 0.4490 | 0.6197 |
| KBANK | mlp | 8 | 2017-07-21 to 2024-10-30 (1640) | 2024-11-01 to 2025-03-25 (98) | 0.540000 | 0.5221 | 0.4869 | 0.5408 | 0.1176 |

## Fixed historical test

All candidates retain their development-selected features, parameters, thresholds, and epoch counts. Test rankings are descriptive and do not replace development winners.

| Symbol | Development winner | Model | Test outcomes | Threshold | Balanced accuracy | Accuracy | Macro-F1 | F1-Up | TN/FP/FN/TP |
|---|:---:|---|---|---:|---:|---:|---:|---:|---|
| ADVANC |  | histgb | 2025-03-27 to 2026-08-28 (339) | 0.63 | 0.5441 | 0.5752 | 0.5221 | 0.3628 | 154/35/109/41 |
| ADVANC | yes | logreg | 2025-03-27 to 2026-08-28 (339) | 0.63 | 0.4929 | 0.4867 | 0.4867 | 0.4852 | 83/106/68/82 |
| ADVANC |  | mlp | 2025-03-27 to 2026-08-28 (339) | 0.49 | 0.4901 | 0.4513 | 0.4046 | 0.5714 | 29/160/26/124 |
| KBANK |  | histgb | 2025-03-26 to 2026-08-28 (340) | 0.48 | 0.5195 | 0.4882 | 0.3873 | 0.6360 | 14/168/6/152 |
| KBANK | yes | logreg | 2025-03-26 to 2026-08-28 (340) | 0.51 | 0.5392 | 0.5500 | 0.5329 | 0.4436 | 126/56/97/61 |
| KBANK |  | mlp | 2025-03-26 to 2026-08-28 (340) | 0.46 | 0.5000 | 0.4647 | 0.3173 | 0.6345 | 0/182/0/158 |

## Historical-test baseline

The baseline predicts the majority class observed in train plus validation; no test label is used to choose it.

| Symbol | Development winner | Winner test BA | Development-majority class | Baseline test BA | Winner beats baseline |
|---|---|---:|---|---:|:---:|
| ADVANC | logreg | 0.4929 | 0 | 0.5000 | no |
| KBANK | logreg | 0.5392 | 0 | 0.5000 | yes |

## Deployment gate

The test period was previously exposed, so passing this gate permits paper trading only. No model is eligible for automatic live orders until it passes genuinely unseen forward data and transaction-cost/slippage checks.

| Symbol | Winner | Worst development BA | Test BA | Status | Live orders |
|---|---|---:|---:|---|:---:|
| ADVANC | logreg | 0.5324 | 0.4929 | no_trade | no |
| KBANK | logreg | 0.5058 | 0.5392 | paper_trade_candidate | no |

## Diagnostics and intraday ablations

| Symbol | Model | Diagnostic | Mean balanced accuracy | Change from primary |
|---|---|---|---:|---:|
| ADVANC | logreg | shuffled_target | 0.4771 | -0.0712 |
| ADVANC | logreg | prior_session_target | 0.5656 | +0.0173 |
| ADVANC | logreg | future_session_target | 0.5412 | -0.0070 |
| ADVANC | logreg | without_r_open_to_cutoff | 0.5482 | +0.0000 |
| ADVANC | logreg | without_intraday_features | 0.5482 | +0.0000 |
| KBANK | logreg | shuffled_target | 0.4788 | -0.0691 |
| KBANK | logreg | prior_session_target | 0.5359 | -0.0120 |
| KBANK | logreg | future_session_target | 0.5330 | -0.0149 |
| KBANK | logreg | without_r_open_to_cutoff | 0.5479 | +0.0000 |
| KBANK | logreg | without_intraday_features | 0.5479 | +0.0000 |
