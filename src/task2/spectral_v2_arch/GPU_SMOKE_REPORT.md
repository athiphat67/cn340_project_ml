# Signed spectral experiment

Status: smoke / partial; research success is not assessed

Original data, target, cutoff and eight outer folds are preserved. Each stock uses only its own numerical spectral inputs. Inner validation chooses the representation before the architecture study; outer scores do not choose that input.

Threshold: 0.5. Metrics are unweighted. The exposed historical test is not scored. The mean-fold >0.5 research criterion is separate from statistical significance and deployment.

| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| KBANK | reference (prior) | residual | return_power | 8 | 0.5076 | 0.5000 | 0.4998 | 6 | True |
| KBANK | representation | residual | complex_return | 1 | 0.5000 | 0.5000 | 0.4775 | 1 | False |
| KBANK | representation | residual | complex_price | 1 | 0.5000 | 0.5000 | 0.4850 | 1 | False |
| KBANK | representation | residual | signed_cwt | 1 | 0.5000 | 0.5000 | 0.5225 | 1 | False |
| KBANK | architecture | residual | inner_selected | 1 | 0.5000 | 0.5000 | 0.5115 | 1 | False |
| KBANK | architecture | inception | inner_selected | 1 | 0.5241 | 0.5241 | 0.4898 | 0 | False |
| KBANK | architecture | xception | inner_selected | 1 | 0.5000 | 0.5000 | 0.5000 | 1 | False |

## KBANK provenance and selection

Observed success: not assessed (partial). Provisional architecture ranking: inception.

Rows: 1398 train + 341 validation. Input audit passed: True.

Configuration `f1b030cad71a436cdb551281eb01e8fc7d8af0fdeca0afa3cd42b5ff8f68393c`; implementation `8bdeb0fce8107d8e45170718fe0b40c8186f2267c2cf9a5be279095566425539`; row identities `0cf5c4b865e83d6a3986e7c8a6317f3021e77c5ead7abeb3d4b68715101361c6`.

The previous residual reference is reused only after verifying source/configuration fingerprints, exact input hashes and fold identities. Its full-budget inner scores may win against one-trial smoke candidates; smoke ranking is not a fair full-budget comparison.

| Fold | Inner-selected representation | Inner candidate scores |
|---|---|---|
| 1 | return_power | return_power: 0.5388, complex_return: 0.5000, complex_price: 0.5000, signed_cwt: 0.5000 |

| Architecture | Input | Shape | Parameters | Study + refit seconds | Dataset tensor MiB |
|---|---|---|---:|---:|---:|
| residual | complex_return | [2, 17, 22] | 75809 | 2.90 | 4.96 |
| residual | complex_price | [2, 17, 22] | 75809 | 0.66 | 4.96 |
| residual | signed_cwt | [2, 16, 200] | 75809 | 1.61 | 42.46 |
| inception | return_power | [1, 17, 22] | 26100 | 1.00 | 2.48 |
| xception | return_power | [1, 17, 22] | 13153 | 0.63 | 2.48 |

Detailed local records contain every trial, normalization fingerprint, seed metric, confusion matrix, score range, prediction date and model bundle. Pooled bootstrap intervals describe pooled outer predictions, not mean fold BA.

| Phase | Architecture / input | Pooled BA | Pooled 95% interval |
|---|---|---:|---|
| reference (prior) | residual / return_power | 0.5054 | [0.4719, 0.5391] |
| representation | residual / complex_return | 0.5000 | [0.5000, 0.5000] |
| representation | residual / complex_price | 0.5000 | [0.5000, 0.5000] |
| representation | residual / signed_cwt | 0.5000 | [0.5000, 0.5000] |
| architecture | residual / inner_selected | 0.5000 | [0.5000, 0.5000] |
| architecture | inception / inner_selected | 0.5241 | [0.4325, 0.6127] |
| architecture | xception / inner_selected | 0.5000 | [0.5000, 0.5000] |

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
| representation | residual / complex_price | 1 | 0 / 58 / 0 / 39 |
| representation | residual / signed_cwt | 1 | 0 / 58 / 0 / 39 |
| architecture | residual / inner_selected | 1 | 0 / 58 / 0 / 39 |
| architecture | inception / inner_selected | 1 | 37 / 21 / 23 / 16 |
| architecture | xception / inner_selected | 1 | 0 / 58 / 0 / 39 |


| Stock | Phase | Architecture | Representation | Folds | Mean BA | Worst BA | AUC | Single-class folds | Complete |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| ADVANC | reference (prior) | residual | return_power | 8 | 0.4947 | 0.4700 | 0.4937 | 6 | True |
| ADVANC | representation | residual | complex_return | 1 | 0.5000 | 0.5000 | 0.4681 | 1 | False |
| ADVANC | representation | residual | complex_price | 1 | 0.5000 | 0.5000 | 0.4863 | 1 | False |
| ADVANC | representation | residual | signed_cwt | 1 | 0.5000 | 0.5000 | 0.5163 | 1 | False |
| ADVANC | architecture | residual | inner_selected | 1 | 0.5000 | 0.5000 | 0.4626 | 1 | False |
| ADVANC | architecture | inception | inner_selected | 1 | 0.5000 | 0.5000 | 0.4871 | 1 | False |
| ADVANC | architecture | xception | inner_selected | 1 | 0.5285 | 0.5285 | 0.5099 | 0 | False |

## ADVANC provenance and selection

Observed success: not assessed (partial). Provisional architecture ranking: xception.

Rows: 1406 train + 341 validation. Input audit passed: True.

Configuration `f1b030cad71a436cdb551281eb01e8fc7d8af0fdeca0afa3cd42b5ff8f68393c`; implementation `8bdeb0fce8107d8e45170718fe0b40c8186f2267c2cf9a5be279095566425539`; row identities `a64205d28583a679c0a30128610b2ec510ddb8e25f7b6fdfcae214536786c29e`.

The previous residual reference is reused only after verifying source/configuration fingerprints, exact input hashes and fold identities. Its full-budget inner scores may win against one-trial smoke candidates; smoke ranking is not a fair full-budget comparison.

| Fold | Inner-selected representation | Inner candidate scores |
|---|---|---|
| 1 | return_power | return_power: 0.5980, complex_return: 0.5026, complex_price: 0.5000, signed_cwt: 0.5078 |

| Architecture | Input | Shape | Parameters | Study + refit seconds | Dataset tensor MiB |
|---|---|---|---:|---:|---:|
| residual | complex_return | [2, 17, 22] | 75809 | 1.02 | 4.98 |
| residual | complex_price | [2, 17, 22] | 75809 | 0.92 | 4.98 |
| residual | signed_cwt | [2, 16, 200] | 75809 | 1.65 | 42.65 |
| inception | return_power | [1, 17, 22] | 26100 | 1.28 | 2.49 |
| xception | return_power | [1, 17, 22] | 13153 | 0.68 | 2.49 |

Detailed local records contain every trial, normalization fingerprint, seed metric, confusion matrix, score range, prediction date and model bundle. Pooled bootstrap intervals describe pooled outer predictions, not mean fold BA.

| Phase | Architecture / input | Pooled BA | Pooled 95% interval |
|---|---|---:|---|
| reference (prior) | residual / return_power | 0.4984 | [0.4661, 0.5310] |
| representation | residual / complex_return | 0.5000 | [0.5000, 0.5000] |
| representation | residual / complex_price | 0.5000 | [0.5000, 0.5000] |
| representation | residual / signed_cwt | 0.5000 | [0.5000, 0.5000] |
| architecture | residual / inner_selected | 0.5000 | [0.5000, 0.5000] |
| architecture | inception / inner_selected | 0.5000 | [0.5000, 0.5000] |
| architecture | xception / inner_selected | 0.5285 | [0.4379, 0.6221] |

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
| representation | residual / complex_price | 1 | 0 / 55 / 0 / 43 |
| representation | residual / signed_cwt | 1 | 0 / 55 / 0 / 43 |
| architecture | residual / inner_selected | 1 | 55 / 0 / 43 / 0 |
| architecture | inception / inner_selected | 1 | 0 / 55 / 0 / 43 |
| architecture | xception / inner_selected | 1 | 30 / 25 / 21 / 22 |

## CUDA runtime scenarios

Synthetic profiles use the largest configured width at both lookbacks. Models are discarded. These serial training scenarios exclude validation, input preparation and host-to-device batch transfers and are not completion-time guarantees.

| Assumed epochs per trial/refit | Serial training hours |
|---:|---:|
| 7 | 4.03 |
| 40 | 23.01 |

The planned full campaign comprises 4,000 new trials and 240 outer seeded models. The smoke budget is one trial, one fold, two epochs and one seed per new study. Full training requires separate approval.

Execution: {'device': 'cuda', 'torch': '2.13.0+cu126', 'cuda_build': '12.6', 'inference_batch_size': 128, 'precision': 'float32', 'gpu_name': 'NVIDIA GeForce RTX 3060 Laptop GPU', 'gpu_total_bytes': 6441926656, 'compute_capability': [8, 6], 'cudnn_deterministic': True}.

GPU timings synchronize CUDA before and after each measured step. GPU peak allocations are recorded in the detailed runtime profile.

Wavelet maps use fixed scales and zero extension at cutoff-bounded edges. Large-scale boundary coefficients remain affected by edge handling. No future observations, full reconstruction or calibrated-probability claim is made.
