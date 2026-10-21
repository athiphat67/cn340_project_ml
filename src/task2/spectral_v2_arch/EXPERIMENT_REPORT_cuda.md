# Signed spectral experiment

Status: complete development campaign

Original data, target, cutoff and eight outer folds are preserved. Each stock uses only its own numerical spectral inputs. Inner validation chooses the representation before the architecture study; outer scores do not choose that input.

Threshold: 0.5. Metrics are unweighted. The exposed historical test is not scored. The mean-fold >0.5 research criterion is separate from statistical significance and deployment.

| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| KBANK | reference (prior) | residual | return_power | 8 | 0.5076 | 0.5000 | 0.4998 | 6 | True |
| KBANK | representation | residual | complex_return | 8 | 0.5027 | 0.4946 | 0.5074 | 6 | True |
| KBANK | representation | residual | complex_price | 8 | 0.4950 | 0.4515 | 0.5237 | 6 | True |
| KBANK | representation | residual | signed_cwt | 8 | 0.4940 | 0.4726 | 0.5135 | 5 | True |
| KBANK | architecture | residual | inner_selected | 8 | 0.4939 | 0.4515 | 0.5169 | 7 | True |
| KBANK | architecture | inception | inner_selected | 8 | 0.4998 | 0.4490 | 0.4792 | 5 | True |
| KBANK | architecture | xception | inner_selected | 8 | 0.4995 | 0.4642 | 0.5097 | 4 | True |

## KBANK provenance and selection

Observed success: False. Provisional architecture ranking: xception.

Rows: 1398 train + 341 validation. Input audit passed: True.

Configuration `a6cd40794fb4b104b6fd7305c83d76a1595032934146a6cf886010d27aa9bc1f`; implementation `8bdeb0fce8107d8e45170718fe0b40c8186f2267c2cf9a5be279095566425539`; row identities `0cf5c4b865e83d6a3986e7c8a6317f3021e77c5ead7abeb3d4b68715101361c6`.

The previous residual reference is reused only after verifying source/configuration fingerprints, exact input hashes and fold identities. Its full-budget inner scores may win against one-trial smoke candidates; smoke ranking is not a fair full-budget comparison.

| Fold | Inner-selected representation | Inner candidate scores |
|---|---|---|
| 1 | return_power | return_power: 0.5388, complex_return: 0.5228, complex_price: 0.5000, signed_cwt: 0.5190 |
| 2 | complex_return | return_power: 0.5743, complex_return: 0.6062, complex_price: 0.6059, signed_cwt: 0.5609 |
| 3 | return_power | return_power: 0.5532, complex_return: 0.5426, complex_price: 0.5454, signed_cwt: 0.5376 |
| 4 | complex_price | return_power: 0.5792, complex_return: 0.5549, complex_price: 0.5868, signed_cwt: 0.5439 |
| 5 | complex_return | return_power: 0.5188, complex_return: 0.5707, complex_price: 0.5598, signed_cwt: 0.5470 |
| 6 | complex_return | return_power: 0.5666, complex_return: 0.5807, complex_price: 0.5717, signed_cwt: 0.5516 |
| 7 | complex_price | return_power: 0.5414, complex_return: 0.5822, complex_price: 0.5849, signed_cwt: 0.5367 |
| 8 | complex_return | return_power: 0.5626, complex_return: 0.5763, complex_price: 0.5606, signed_cwt: 0.5692 |

| Architecture | Input | Shape | Parameters | Study + refit seconds | Dataset tensor MiB |
|---|---|---|---:|---:|---:|
| residual | complex_return | [2, 17, 72] | 19425 | 53.95 | 16.24 |
| residual | complex_return | [2, 17, 22] | 75809 | 57.06 | 4.96 |
| residual | complex_return | [2, 17, 22] | 76865 | 50.69 | 4.96 |
| residual | complex_return | [2, 17, 72] | 76865 | 95.64 | 16.24 |
| residual | complex_return | [2, 17, 22] | 19425 | 57.91 | 4.96 |
| residual | complex_return | [2, 17, 22] | 19425 | 87.48 | 4.96 |
| residual | complex_return | [2, 17, 22] | 19425 | 100.20 | 4.96 |
| residual | complex_return | [2, 17, 72] | 76865 | 92.57 | 16.24 |
| residual | complex_price | [2, 17, 22] | 75809 | 43.00 | 4.96 |
| residual | complex_price | [2, 17, 22] | 19425 | 97.49 | 4.96 |
| residual | complex_price | [2, 17, 72] | 76865 | 47.00 | 16.24 |
| residual | complex_price | [2, 17, 22] | 19425 | 68.61 | 4.96 |
| residual | complex_price | [2, 17, 22] | 75809 | 94.05 | 4.96 |
| residual | complex_price | [2, 17, 22] | 75809 | 79.45 | 4.96 |
| residual | complex_price | [2, 17, 22] | 19425 | 84.01 | 4.96 |
| residual | complex_price | [2, 17, 72] | 76865 | 98.38 | 16.24 |
| residual | signed_cwt | [2, 16, 600] | 76865 | 179.10 | 127.37 |
| residual | signed_cwt | [2, 16, 200] | 19425 | 152.46 | 42.46 |
| residual | signed_cwt | [2, 16, 600] | 75809 | 168.50 | 127.37 |
| residual | signed_cwt | [2, 16, 600] | 19425 | 193.74 | 127.37 |
| residual | signed_cwt | [2, 16, 600] | 19425 | 302.55 | 127.37 |
| residual | signed_cwt | [2, 16, 600] | 19425 | 281.85 | 127.37 |
| residual | signed_cwt | [2, 16, 200] | 19425 | 286.31 | 42.46 |
| residual | signed_cwt | [2, 16, 600] | 76865 | 421.91 | 127.37 |
| inception | return_power | [1, 17, 22] | 26100 | 91.02 | 2.48 |
| inception | complex_return | [2, 17, 22] | 27161 | 104.03 | 4.96 |
| inception | return_power | [1, 17, 22] | 27156 | 58.05 | 2.48 |
| inception | complex_price | [2, 17, 72] | 6944 | 92.47 | 16.24 |
| inception | complex_return | [2, 17, 72] | 27161 | 76.54 | 16.24 |
| inception | complex_return | [2, 17, 72] | 26105 | 82.47 | 16.24 |
| inception | complex_price | [2, 17, 22] | 26105 | 85.63 | 4.96 |
| inception | complex_return | [2, 17, 22] | 26105 | 127.43 | 4.96 |
| xception | return_power | [1, 17, 72] | 14209 | 61.96 | 8.12 |
| xception | complex_return | [2, 17, 22] | 13297 | 41.31 | 4.96 |
| xception | return_power | [1, 17, 22] | 4033 | 76.74 | 2.48 |
| xception | complex_price | [2, 17, 72] | 4105 | 84.20 | 16.24 |
| xception | complex_return | [2, 17, 22] | 13297 | 65.18 | 4.96 |
| xception | complex_return | [2, 17, 22] | 4649 | 46.59 | 4.96 |
| xception | complex_price | [2, 17, 22] | 13297 | 68.66 | 4.96 |
| xception | complex_return | [2, 17, 22] | 4105 | 95.82 | 4.96 |

Detailed local records contain every trial, normalization fingerprint, seed metric, confusion matrix, score range, prediction date and model bundle. Pooled bootstrap intervals describe pooled outer predictions, not mean fold BA.

| Phase | Architecture / input | Pooled BA | Pooled 95% interval |
|---|---|---:|---|
| reference (prior) | residual / return_power | 0.5054 | [0.4719, 0.5391] |
| representation | residual / complex_return | 0.4973 | [0.4647, 0.5306] |
| representation | residual / complex_price | 0.4924 | [0.4590, 0.5266] |
| representation | residual / signed_cwt | 0.4932 | [0.4603, 0.5269] |
| architecture | residual / inner_selected | 0.4917 | [0.4584, 0.5255] |
| architecture | inception / inner_selected | 0.5119 | [0.4793, 0.5457] |
| architecture | xception / inner_selected | 0.5104 | [0.4764, 0.5449] |

| Phase | Architecture / input | Fold | TN / FP / FN / TP |
|---|---|---:|---|
| reference (prior) | residual / return_power | 1 | 0 / 58 / 0 / 39 |
| reference (prior) | residual / return_power | 2 | 53 / 0 / 45 / 0 |
| reference (prior) | residual / return_power | 3 | 54 / 0 / 44 / 0 |
| reference (prior) | residual / return_power | 4 | 53 / 0 / 45 / 0 |
| reference (prior) | residual / return_power | 5 | 55 / 0 / 41 / 2 |
| reference (prior) | residual / return_power | 6 | 21 / 36 / 12 / 29 |
| reference (prior) | residual / return_power | 7 | 0 / 52 / 0 / 46 |
| reference (prior) | residual / return_power | 8 | 0 / 51 / 0 / 47 |
| representation | residual / complex_return | 1 | 0 / 58 / 0 / 39 |
| representation | residual / complex_return | 2 | 0 / 53 / 0 / 45 |
| representation | residual / complex_return | 3 | 14 / 40 / 9 / 35 |
| representation | residual / complex_return | 4 | 53 / 0 / 45 / 0 |
| representation | residual / complex_return | 5 | 55 / 0 / 43 / 0 |
| representation | residual / complex_return | 6 | 0 / 57 / 0 / 41 |
| representation | residual / complex_return | 7 | 39 / 13 / 35 / 11 |
| representation | residual / complex_return | 8 | 0 / 51 / 0 / 47 |
| representation | residual / complex_price | 1 | 0 / 58 / 0 / 39 |
| representation | residual / complex_price | 2 | 0 / 53 / 0 / 45 |
| representation | residual / complex_price | 3 | 54 / 0 / 44 / 0 |
| representation | residual / complex_price | 4 | 53 / 0 / 45 / 0 |
| representation | residual / complex_price | 5 | 47 / 8 / 36 / 7 |
| representation | residual / complex_price | 6 | 0 / 57 / 0 / 41 |
| representation | residual / complex_price | 7 | 4 / 48 / 8 / 38 |
| representation | residual / complex_price | 8 | 0 / 51 / 0 / 47 |
| representation | residual / signed_cwt | 1 | 0 / 58 / 0 / 39 |
| representation | residual / signed_cwt | 2 | 9 / 44 / 10 / 35 |
| representation | residual / signed_cwt | 3 | 46 / 8 / 37 / 7 |
| representation | residual / signed_cwt | 4 | 53 / 0 / 45 / 0 |
| representation | residual / signed_cwt | 5 | 55 / 0 / 43 / 0 |
| representation | residual / signed_cwt | 6 | 8 / 49 / 8 / 33 |
| representation | residual / signed_cwt | 7 | 0 / 52 / 0 / 46 |
| representation | residual / signed_cwt | 8 | 0 / 51 / 0 / 47 |
| architecture | residual / inner_selected | 1 | 0 / 58 / 0 / 39 |
| architecture | residual / inner_selected | 2 | 0 / 53 / 0 / 45 |
| architecture | residual / inner_selected | 3 | 54 / 0 / 44 / 0 |
| architecture | residual / inner_selected | 4 | 53 / 0 / 45 / 0 |
| architecture | residual / inner_selected | 5 | 55 / 0 / 43 / 0 |
| architecture | residual / inner_selected | 6 | 0 / 57 / 0 / 41 |
| architecture | residual / inner_selected | 7 | 4 / 48 / 8 / 38 |
| architecture | residual / inner_selected | 8 | 0 / 51 / 0 / 47 |
| architecture | inception / inner_selected | 1 | 42 / 16 / 27 / 12 |
| architecture | inception / inner_selected | 2 | 13 / 40 / 8 / 37 |
| architecture | inception / inner_selected | 3 | 54 / 0 / 44 / 0 |
| architecture | inception / inner_selected | 4 | 53 / 0 / 45 / 0 |
| architecture | inception / inner_selected | 5 | 55 / 0 / 43 / 0 |
| architecture | inception / inner_selected | 6 | 57 / 0 / 41 / 0 |
| architecture | inception / inner_selected | 7 | 6 / 46 / 10 / 36 |
| architecture | inception / inner_selected | 8 | 0 / 51 / 0 / 47 |
| architecture | xception / inner_selected | 1 | 56 / 2 / 37 / 2 |
| architecture | xception / inner_selected | 2 | 2 / 51 / 0 / 45 |
| architecture | xception / inner_selected | 3 | 44 / 10 / 39 / 5 |
| architecture | xception / inner_selected | 4 | 53 / 0 / 45 / 0 |
| architecture | xception / inner_selected | 5 | 55 / 0 / 43 / 0 |
| architecture | xception / inner_selected | 6 | 13 / 44 / 9 / 32 |
| architecture | xception / inner_selected | 7 | 0 / 52 / 0 / 46 |
| architecture | xception / inner_selected | 8 | 0 / 51 / 0 / 47 |


| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| ADVANC | reference (prior) | residual | return_power | 8 | 0.4947 | 0.4700 | 0.4937 | 6 | True |
| ADVANC | representation | residual | complex_return | 8 | 0.5000 | 0.5000 | 0.4906 | 8 | True |
| ADVANC | representation | residual | complex_price | 8 | 0.5000 | 0.5000 | 0.5060 | 8 | True |
| ADVANC | representation | residual | signed_cwt | 8 | 0.5199 | 0.5000 | 0.5090 | 5 | True |
| ADVANC | architecture | residual | inner_selected | 8 | 0.5000 | 0.5000 | 0.5139 | 8 | True |
| ADVANC | architecture | inception | inner_selected | 8 | 0.5000 | 0.5000 | 0.5093 | 8 | True |
| ADVANC | architecture | xception | inner_selected | 8 | 0.4989 | 0.4915 | 0.4946 | 7 | True |

## ADVANC provenance and selection

Observed success: False. Provisional architecture ranking: residual.

Rows: 1406 train + 341 validation. Input audit passed: True.

Configuration `a6cd40794fb4b104b6fd7305c83d76a1595032934146a6cf886010d27aa9bc1f`; implementation `8bdeb0fce8107d8e45170718fe0b40c8186f2267c2cf9a5be279095566425539`; row identities `a64205d28583a679c0a30128610b2ec510ddb8e25f7b6fdfcae214536786c29e`.

The previous residual reference is reused only after verifying source/configuration fingerprints, exact input hashes and fold identities. Its full-budget inner scores may win against one-trial smoke candidates; smoke ranking is not a fair full-budget comparison.

| Fold | Inner-selected representation | Inner candidate scores |
|---|---|---|
| 1 | signed_cwt | return_power: 0.5980, complex_return: 0.5766, complex_price: 0.5537, signed_cwt: 0.6752 |
| 2 | complex_return | return_power: 0.5493, complex_return: 0.5539, complex_price: 0.5409, signed_cwt: 0.5527 |
| 3 | complex_return | return_power: 0.5047, complex_return: 0.5699, complex_price: 0.5000, signed_cwt: 0.5192 |
| 4 | signed_cwt | return_power: 0.5686, complex_return: 0.5657, complex_price: 0.5435, signed_cwt: 0.5763 |
| 5 | signed_cwt | return_power: 0.5302, complex_return: 0.5302, complex_price: 0.5359, signed_cwt: 0.5704 |
| 6 | return_power | return_power: 0.5638, complex_return: 0.5412, complex_price: 0.5594, signed_cwt: 0.5441 |
| 7 | complex_return | return_power: 0.5607, complex_return: 0.5646, complex_price: 0.5548, signed_cwt: 0.5623 |
| 8 | complex_price | return_power: 0.5460, complex_return: 0.5376, complex_price: 0.5713, signed_cwt: 0.5703 |

| Architecture | Input | Shape | Parameters | Study + refit seconds | Dataset tensor MiB |
|---|---|---|---:|---:|---:|
| residual | complex_return | [2, 17, 22] | 19425 | 49.78 | 4.98 |
| residual | complex_return | [2, 17, 72] | 76865 | 52.00 | 16.31 |
| residual | complex_return | [2, 17, 72] | 75809 | 42.61 | 16.31 |
| residual | complex_return | [2, 17, 22] | 76865 | 60.03 | 4.98 |
| residual | complex_return | [2, 17, 72] | 75809 | 65.27 | 16.31 |
| residual | complex_return | [2, 17, 72] | 76865 | 71.75 | 16.31 |
| residual | complex_return | [2, 17, 22] | 76865 | 68.41 | 4.98 |
| residual | complex_return | [2, 17, 72] | 76865 | 78.53 | 16.31 |
| residual | complex_price | [2, 17, 72] | 19425 | 67.34 | 16.31 |
| residual | complex_price | [2, 17, 22] | 75809 | 70.87 | 4.98 |
| residual | complex_price | [2, 17, 22] | 75809 | 47.76 | 4.98 |
| residual | complex_price | [2, 17, 22] | 19969 | 42.95 | 4.98 |
| residual | complex_price | [2, 17, 72] | 75809 | 92.09 | 16.31 |
| residual | complex_price | [2, 17, 22] | 76865 | 52.88 | 4.98 |
| residual | complex_price | [2, 17, 22] | 75809 | 58.09 | 4.98 |
| residual | complex_price | [2, 17, 22] | 75809 | 94.37 | 4.98 |
| residual | signed_cwt | [2, 16, 600] | 19425 | 221.43 | 127.95 |
| residual | signed_cwt | [2, 16, 200] | 19425 | 137.65 | 42.65 |
| residual | signed_cwt | [2, 16, 600] | 75809 | 190.74 | 127.95 |
| residual | signed_cwt | [2, 16, 600] | 75809 | 196.84 | 127.95 |
| residual | signed_cwt | [2, 16, 200] | 19425 | 157.65 | 42.65 |
| residual | signed_cwt | [2, 16, 600] | 76865 | 430.99 | 127.95 |
| residual | signed_cwt | [2, 16, 200] | 75809 | 211.89 | 42.65 |
| residual | signed_cwt | [2, 16, 600] | 19425 | 237.36 | 127.95 |
| inception | signed_cwt | [2, 16, 600] | 27161 | 256.45 | 127.95 |
| inception | complex_return | [2, 17, 22] | 27161 | 55.05 | 4.98 |
| inception | complex_return | [2, 17, 72] | 26105 | 64.89 | 16.31 |
| inception | signed_cwt | [2, 16, 600] | 27161 | 373.38 | 127.95 |
| inception | signed_cwt | [2, 16, 600] | 27161 | 264.84 | 127.95 |
| inception | return_power | [1, 17, 72] | 27156 | 94.92 | 8.16 |
| inception | complex_return | [2, 17, 22] | 26105 | 112.38 | 4.98 |
| inception | complex_price | [2, 17, 22] | 6400 | 122.66 | 4.98 |
| xception | signed_cwt | [2, 16, 600] | 13297 | 196.94 | 127.95 |
| xception | complex_return | [2, 17, 22] | 4649 | 48.68 | 4.98 |
| xception | complex_return | [2, 17, 72] | 4649 | 60.32 | 16.31 |
| xception | signed_cwt | [2, 16, 600] | 13297 | 190.72 | 127.95 |
| xception | signed_cwt | [2, 16, 200] | 13297 | 251.63 | 42.65 |
| xception | return_power | [1, 17, 72] | 4033 | 126.93 | 8.16 |
| xception | complex_return | [2, 17, 72] | 14353 | 56.67 | 16.31 |
| xception | complex_price | [2, 17, 72] | 4649 | 81.48 | 16.31 |

Detailed local records contain every trial, normalization fingerprint, seed metric, confusion matrix, score range, prediction date and model bundle. Pooled bootstrap intervals describe pooled outer predictions, not mean fold BA.

| Phase | Architecture / input | Pooled BA | Pooled 95% interval |
|---|---|---:|---|
| reference (prior) | residual / return_power | 0.4984 | [0.4661, 0.5310] |
| representation | residual / complex_return | 0.4929 | [0.4631, 0.5200] |
| representation | residual / complex_price | 0.4929 | [0.4631, 0.5200] |
| representation | residual / signed_cwt | 0.5291 | [0.4983, 0.5587] |
| architecture | residual / inner_selected | 0.4886 | [0.4642, 0.5100] |
| architecture | inception / inner_selected | 0.4886 | [0.4642, 0.5100] |
| architecture | xception / inner_selected | 0.4918 | [0.4624, 0.5188] |

| Phase | Architecture / input | Fold | TN / FP / FN / TP |
|---|---|---:|---|
| reference (prior) | residual / return_power | 1 | 55 / 0 / 43 / 0 |
| reference (prior) | residual / return_power | 2 | 48 / 19 / 23 / 8 |
| reference (prior) | residual / return_power | 3 | 53 / 0 / 46 / 0 |
| reference (prior) | residual / return_power | 4 | 0 / 58 / 0 / 40 |
| reference (prior) | residual / return_power | 5 | 1 / 58 / 3 / 36 |
| reference (prior) | residual / return_power | 6 | 0 / 59 / 0 / 40 |
| reference (prior) | residual / return_power | 7 | 0 / 51 / 0 / 47 |
| reference (prior) | residual / return_power | 8 | 0 / 54 / 0 / 45 |
| representation | residual / complex_return | 1 | 0 / 55 / 0 / 43 |
| representation | residual / complex_return | 2 | 0 / 67 / 0 / 31 |
| representation | residual / complex_return | 3 | 53 / 0 / 46 / 0 |
| representation | residual / complex_return | 4 | 0 / 58 / 0 / 40 |
| representation | residual / complex_return | 5 | 0 / 59 / 0 / 39 |
| representation | residual / complex_return | 6 | 59 / 0 / 40 / 0 |
| representation | residual / complex_return | 7 | 0 / 51 / 0 / 47 |
| representation | residual / complex_return | 8 | 0 / 54 / 0 / 45 |
| representation | residual / complex_price | 1 | 0 / 55 / 0 / 43 |
| representation | residual / complex_price | 2 | 0 / 67 / 0 / 31 |
| representation | residual / complex_price | 3 | 53 / 0 / 46 / 0 |
| representation | residual / complex_price | 4 | 0 / 58 / 0 / 40 |
| representation | residual / complex_price | 5 | 0 / 59 / 0 / 39 |
| representation | residual / complex_price | 6 | 59 / 0 / 40 / 0 |
| representation | residual / complex_price | 7 | 0 / 51 / 0 / 47 |
| representation | residual / complex_price | 8 | 0 / 54 / 0 / 45 |
| representation | residual / signed_cwt | 1 | 0 / 55 / 0 / 43 |
| representation | residual / signed_cwt | 2 | 51 / 16 / 19 / 12 |
| representation | residual / signed_cwt | 3 | 51 / 2 / 43 / 3 |
| representation | residual / signed_cwt | 4 | 0 / 58 / 0 / 40 |
| representation | residual / signed_cwt | 5 | 0 / 59 / 0 / 39 |
| representation | residual / signed_cwt | 6 | 32 / 27 / 16 / 24 |
| representation | residual / signed_cwt | 7 | 0 / 51 / 0 / 47 |
| representation | residual / signed_cwt | 8 | 0 / 54 / 0 / 45 |
| architecture | residual / inner_selected | 1 | 0 / 55 / 0 / 43 |
| architecture | residual / inner_selected | 2 | 0 / 67 / 0 / 31 |
| architecture | residual / inner_selected | 3 | 53 / 0 / 46 / 0 |
| architecture | residual / inner_selected | 4 | 0 / 58 / 0 / 40 |
| architecture | residual / inner_selected | 5 | 0 / 59 / 0 / 39 |
| architecture | residual / inner_selected | 6 | 0 / 59 / 0 / 40 |
| architecture | residual / inner_selected | 7 | 0 / 51 / 0 / 47 |
| architecture | residual / inner_selected | 8 | 0 / 54 / 0 / 45 |
| architecture | inception / inner_selected | 1 | 0 / 55 / 0 / 43 |
| architecture | inception / inner_selected | 2 | 0 / 67 / 0 / 31 |
| architecture | inception / inner_selected | 3 | 53 / 0 / 46 / 0 |
| architecture | inception / inner_selected | 4 | 0 / 58 / 0 / 40 |
| architecture | inception / inner_selected | 5 | 0 / 59 / 0 / 39 |
| architecture | inception / inner_selected | 6 | 0 / 59 / 0 / 40 |
| architecture | inception / inner_selected | 7 | 0 / 51 / 0 / 47 |
| architecture | inception / inner_selected | 8 | 0 / 54 / 0 / 45 |
| architecture | xception / inner_selected | 1 | 0 / 55 / 0 / 43 |
| architecture | xception / inner_selected | 2 | 0 / 67 / 0 / 31 |
| architecture | xception / inner_selected | 3 | 53 / 0 / 46 / 0 |
| architecture | xception / inner_selected | 4 | 0 / 58 / 0 / 40 |
| architecture | xception / inner_selected | 5 | 0 / 59 / 0 / 39 |
| architecture | xception / inner_selected | 6 | 58 / 1 / 40 / 0 |
| architecture | xception / inner_selected | 7 | 0 / 51 / 0 / 47 |
| architecture | xception / inner_selected | 8 | 0 / 54 / 0 / 45 |

Wavelet maps use fixed scales and zero extension at cutoff-bounded edges. Large-scale boundary coefficients remain affected by edge handling. No future observations, full reconstruction or calibrated-probability claim is made.

## Final verification and interpretation

Verified on 2026-10-15. The full run started at 08:52 Bangkok time and wrote its
final report at 11:37, approximately 2 hours 46 minutes later. All 4,000 new
Optuna trials completed without failure/pruning. Eighty new bundles contain
240 seeded outer models. Independent restoration reproduced every saved GPU
prediction exactly. Dataset hashes, source/configuration fingerprints, row and
fold identities, labels, inner/outer training-only normalizers and reference
provenance were checked. The historical test was not scored. The machine-readable
receipt is [full_campaign_verification.json](reports/cuda/full_campaign_verification.json).

None of the three architectures with inputs selected by inner validation
exceeded 0.5 mean fold balanced accuracy for either stock. The separate fixed
representation results have two point-criterion successes: KBANK residual with
complex-return STFT (0.5027403, below its old 0.5076406 reference), and ADVANC
residual with signed wavelets (0.5198841, above its old 0.4946568 reference).
These are descriptive candidate results, not a representation choice made from
outer outcomes. The input-selected workflow did not retain the wavelet gains.

All reported pooled 95% moving-block intervals include 0.5. They describe pooled
predictions, not mean fold balanced accuracy. ADVANC's fixed signed-wavelet
candidate has pooled interval [0.4983, 0.5587] and predicts one class in five of
eight folds. For input-selected residual/Inception/Xception, single-class fold
counts are 7/5/4 for KBANK and 8/8/7 for ADVANC. The old CPU reference remains
preserved; comparison with it also includes device/numerical differences.
These results do not establish a statistically reliable edge over random
classification. The next useful investigation is the frequent single-class
predictions and the mismatch between inner selection and outer outcomes;
no additional experiment or protocol change has been started.

Architecture sources and their design rationale:

- [He et al., ResNet](https://arxiv.org/abs/1512.03385): residual connections
  make optimization easier; this informed the skip connections.
- [Fawaz et al., InceptionTime](https://arxiv.org/abs/1909.04939): multiple
  filter lengths extract patterns at different temporal scales; this informed
  the parallel branches. The paper's architecture is 1D; our 2D spectral model
  is a compact adaptation.
- [Chollet, Xception](https://arxiv.org/abs/1610.02357): depthwise separable
  convolutions separate spatial filtering from channel mixing; this informed
  the small separable blocks.

These papers motivate architectural choices; they do not establish profitability
or above-random prediction on these stocks. No source code, dataset, target,
cutoff, split, search budget or evaluation rule changed during result verification.
No commit, push, merge or remote repository change occurred.
