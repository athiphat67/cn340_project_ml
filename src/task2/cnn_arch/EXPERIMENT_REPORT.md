# Spectrogram-only Next-session Up CNN experiment

Status: complete development campaign

Each stock uses only its own log-return log-power spectrogram. Original saved row identities and eight outer folds are preserved. Inner validation adds a one-row purge. The classification threshold is fixed at 0.5; metrics are unweighted.

The historical test is not scored. Above-chance research success means the selected architecture's mean development balanced accuracy is strictly above 0.5. It does not imply statistical significance or trading eligibility.

Input audit passed: True. Original split hashes: train `ba64596b1f005a8b2eec7124bcfdb67d9c18432fdef5695286192ff341cc02ac`, valid `56420f5bc96d6ba5f11a3ed41ee702e953b6e2f3eec4fa011e69f63a2b670f66`, test `1edbdd25a1a55c13b4ab8965693585c19747584a5d7f62aaed8edbfcc0e75f99`

| Stock | Architecture | Folds | Mean BA | Worst BA | Std BA | Mean AUC | Pooled accuracy | Pooled F1-Up | Complete |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| KBANK | compact | 8 | 0.4999 | 0.4550 | 0.0329 | 0.4879 | 0.5249 | 0.3586 | True |
| KBANK | residual | 8 | 0.5076 | 0.5000 | 0.0137 | 0.4998 | 0.5096 | 0.4592 | True |
| ADVANC | compact | 8 | 0.4914 | 0.4287 | 0.0262 | 0.5151 | 0.4816 | 0.4674 | True |
| ADVANC | residual | 8 | 0.4947 | 0.4700 | 0.0102 | 0.4937 | 0.4740 | 0.5106 | True |

## Per-stock selection

- ADVANC: residual selected by worst fold, mean, variability, AUC and simplicity; observed research success: False. Live orders: ineligible.
- KBANK: residual selected by worst fold, mean, variability, AUC and simplicity; observed research success: True. Live orders: ineligible.

## Fold evidence

| Stock | Model | Fold | Train / inner train / inner valid / outer valid | Lookback | Epochs | Parameters | BA | TN / FP / FN / TP |
|---|---|---:|---|---:|---:|---:|---:|---|
| KBANK | compact | 1 | 955 / 811 / 143 / 97 | 20 | 11 | 6489 | 0.5155 | 36 / 22 / 23 / 16 |
| KBANK | compact | 2 | 1052 / 893 / 158 / 98 | 20 | 2 | 7033 | 0.4597 | 24 / 29 / 24 / 21 |
| KBANK | compact | 3 | 1150 / 977 / 172 / 98 | 20 | 10 | 24465 | 0.4550 | 43 / 11 / 39 / 5 |
| KBANK | compact | 4 | 1248 / 1060 / 187 / 98 | 60 | 7 | 6489 | 0.5000 | 53 / 0 / 45 / 0 |
| KBANK | compact | 5 | 1346 / 1143 / 202 / 98 | 20 | 4 | 24465 | 0.5000 | 55 / 0 / 43 / 0 |
| KBANK | compact | 6 | 1444 / 1226 / 217 / 98 | 20 | 4 | 6489 | 0.5689 | 44 / 13 / 26 / 15 |
| KBANK | compact | 7 | 1542 / 1310 / 231 / 98 | 20 | 2 | 7033 | 0.5000 | 52 / 0 / 46 / 0 |
| KBANK | compact | 8 | 1640 / 1393 / 246 / 98 | 20 | 12 | 7033 | 0.5000 | 0 / 51 / 0 / 47 |
| KBANK | residual | 1 | 955 / 811 / 143 / 97 | 20 | 2 | 75649 | 0.5000 | 0 / 58 / 0 / 39 |
| KBANK | residual | 2 | 1052 / 893 / 158 / 98 | 20 | 13 | 19889 | 0.5000 | 53 / 0 / 45 / 0 |
| KBANK | residual | 3 | 1150 / 977 / 172 / 98 | 20 | 5 | 19345 | 0.5000 | 54 / 0 / 44 / 0 |
| KBANK | residual | 4 | 1248 / 1060 / 187 / 98 | 60 | 10 | 76705 | 0.5000 | 53 / 0 / 45 / 0 |
| KBANK | residual | 5 | 1346 / 1143 / 202 / 98 | 20 | 7 | 19345 | 0.5233 | 55 / 0 / 41 / 2 |
| KBANK | residual | 6 | 1444 / 1226 / 217 / 98 | 20 | 13 | 75649 | 0.5379 | 21 / 36 / 12 / 29 |
| KBANK | residual | 7 | 1542 / 1310 / 231 / 98 | 20 | 11 | 75649 | 0.5000 | 0 / 52 / 0 / 46 |
| KBANK | residual | 8 | 1640 / 1393 / 246 / 98 | 20 | 12 | 19345 | 0.5000 | 0 / 51 / 0 / 47 |
| ADVANC | compact | 1 | 959 / 814 / 144 / 98 | 20 | 4 | 7033 | 0.5008 | 18 / 37 / 14 / 29 |
| ADVANC | compact | 2 | 1057 / 897 / 159 / 98 | 20 | 5 | 25521 | 0.4287 | 38 / 29 / 22 / 9 |
| ADVANC | compact | 3 | 1155 / 981 / 173 / 99 | 20 | 1 | 7033 | 0.5000 | 53 / 0 / 46 / 0 |
| ADVANC | compact | 4 | 1254 / 1065 / 188 / 98 | 60 | 3 | 24465 | 0.5000 | 0 / 58 / 0 / 40 |
| ADVANC | compact | 5 | 1352 / 1148 / 203 / 98 | 20 | 7 | 25521 | 0.5000 | 0 / 59 / 0 / 39 |
| ADVANC | compact | 6 | 1450 / 1231 / 218 / 99 | 60 | 20 | 25521 | 0.4786 | 55 / 4 / 39 / 1 |
| ADVANC | compact | 7 | 1549 / 1316 / 232 / 98 | 20 | 8 | 6489 | 0.5232 | 36 / 15 / 31 / 16 |
| ADVANC | compact | 8 | 1647 / 1399 / 247 / 99 | 20 | 7 | 6489 | 0.5000 | 0 / 54 / 0 / 45 |
| ADVANC | residual | 1 | 959 / 814 / 144 / 98 | 20 | 15 | 19345 | 0.5000 | 55 / 0 / 43 / 0 |
| ADVANC | residual | 2 | 1057 / 897 / 159 / 98 | 20 | 2 | 19889 | 0.4872 | 48 / 19 / 23 / 8 |
| ADVANC | residual | 3 | 1155 / 981 / 173 / 99 | 20 | 5 | 19889 | 0.5000 | 53 / 0 / 46 / 0 |
| ADVANC | residual | 4 | 1254 / 1065 / 188 / 98 | 20 | 15 | 19345 | 0.5000 | 0 / 58 / 0 / 40 |
| ADVANC | residual | 5 | 1352 / 1148 / 203 / 98 | 20 | 13 | 19889 | 0.4700 | 1 / 58 / 3 / 36 |
| ADVANC | residual | 6 | 1450 / 1231 / 218 / 99 | 20 | 4 | 75649 | 0.5000 | 0 / 59 / 0 / 40 |
| ADVANC | residual | 7 | 1549 / 1316 / 232 / 98 | 20 | 2 | 19345 | 0.5000 | 0 / 51 / 0 / 47 |
| ADVANC | residual | 8 | 1647 / 1399 / 247 / 99 | 20 | 13 | 19345 | 0.5000 | 0 / 54 / 0 / 45 |

## Uncertainty and reproduction

- KBANK compact: pooled BA 0.5031, 95% moving-block interval [0.4726, 0.5342], blocks 5, 10000 bootstrap samples. This interval describes pooled chronological outer predictions, not mean fold BA.
- KBANK compact: config `ba9bb19a3ac94cb3b9eb2d7f5d3f09c13843ae11ed06a1e68490d446fb274ba9`, implementation `e6c2ff0fbf31439cc089c499c97fb94c33ad558667e3a2e2e1d7217f8e8fac45`, row identities `0cf5c4b865e83d6a3986e7c8a6317f3021e77c5ead7abeb3d4b68715101361c6`. Seed-level metrics, full settings, trial traces and prediction dates are in the matching local JSON record.
- KBANK residual: pooled BA 0.5054, 95% moving-block interval [0.4719, 0.5391], blocks 5, 10000 bootstrap samples. This interval describes pooled chronological outer predictions, not mean fold BA.
- KBANK residual: config `ba9bb19a3ac94cb3b9eb2d7f5d3f09c13843ae11ed06a1e68490d446fb274ba9`, implementation `e6c2ff0fbf31439cc089c499c97fb94c33ad558667e3a2e2e1d7217f8e8fac45`, row identities `0cf5c4b865e83d6a3986e7c8a6317f3021e77c5ead7abeb3d4b68715101361c6`. Seed-level metrics, full settings, trial traces and prediction dates are in the matching local JSON record.
- ADVANC compact: pooled BA 0.4897, 95% moving-block interval [0.4560, 0.5234], blocks 5, 10000 bootstrap samples. This interval describes pooled chronological outer predictions, not mean fold BA.
- ADVANC compact: config `ba9bb19a3ac94cb3b9eb2d7f5d3f09c13843ae11ed06a1e68490d446fb274ba9`, implementation `e6c2ff0fbf31439cc089c499c97fb94c33ad558667e3a2e2e1d7217f8e8fac45`, row identities `a64205d28583a679c0a30128610b2ec510ddb8e25f7b6fdfcae214536786c29e`. Seed-level metrics, full settings, trial traces and prediction dates are in the matching local JSON record.
- ADVANC residual: pooled BA 0.4984, 95% moving-block interval [0.4661, 0.5310], blocks 5, 10000 bootstrap samples. This interval describes pooled chronological outer predictions, not mean fold BA.
- ADVANC residual: config `ba9bb19a3ac94cb3b9eb2d7f5d3f09c13843ae11ed06a1e68490d446fb274ba9`, implementation `e6c2ff0fbf31439cc089c499c97fb94c33ad558667e3a2e2e1d7217f8e8fac45`, row identities `a64205d28583a679c0a30128610b2ec510ddb8e25f7b6fdfcae214536786c29e`. Seed-level metrics, full settings, trial traces and prediction dates are in the matching local JSON record.

Power spectra cannot distinguish global return sign inversion. These results compare spectral candidates; they do not establish that spectral inputs add value beyond the previous tabular experiment. The prior experiment remains unchanged.
