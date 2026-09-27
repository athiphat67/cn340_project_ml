# Task 2 v3 Final Historical Test Report

Generated: 2026-09-12T16:52:24.552491+00:00

This is a one-shot final evaluation. Development winners remain selected even when another model has a higher observed test score. The source is the local MT5-derived extension, not an approved official SET final feed.

## Frozen protocol

- Git commit before evaluation: `122217cf226680e43739640dc38d74472b98088b`
- Configuration SHA-256: `e2068366467a6591730e0c5d0d1b89279068a8f4c223bb88ca70411fa74ac1b6`
- Primary metric: balanced accuracy
- Confidence interval: moving-block bootstrap, block length 5 trading days, 10,000 iterations
- Baselines: development-majority class and previous known daily direction
- Incomplete sessions: rejected before modeling; split date boundaries were not shifted
- Missing close comparison behavior: unchanged (`NaN > previous_close` evaluates Down before filtering)

## Test periods

| Symbol | Fixed boundary | Scored days | Rejected incomplete test days |
|---|---|---:|---:|
| ADVANC | 2025-03-27 to 2026-08-28 | 339 | 2 |
| KBANK | 2025-03-26 to 2026-08-28 | 340 | 2 |

## Model results

| Symbol | Development winner | Highest observed test score | Model | Threshold | Balanced accuracy | 95% CI | Accuracy | Macro-F1 | F1-Up | TN/FP/FN/TP |
|---|:---:|:---:|---|---:|---:|---|---:|---:|---:|---|
| ADVANC |  | yes | histgb | 0.94 | 0.8531 | [0.8148, 0.8946] | 0.8584 | 0.8554 | 0.8345 | 170/19/29/121 |
| ADVANC | yes |  | logreg | 0.66 | 0.8437 | [0.8054, 0.8827] | 0.8525 | 0.8479 | 0.8214 | 174/15/35/115 |
| ADVANC |  |  | mlp | 0.51 | 0.8360 | [0.7988, 0.8745] | 0.8348 | 0.8336 | 0.8194 | 156/33/23/127 |
| KBANK |  | yes | histgb | 0.90 | 0.8942 | [0.8612, 0.9278] | 0.8912 | 0.8911 | 0.8889 | 155/27/10/148 |
| KBANK | yes |  | mlp | 0.55 | 0.8864 | [0.8541, 0.9190] | 0.8824 | 0.8823 | 0.8817 | 151/31/9/149 |
| KBANK |  |  | logreg | 0.49 | 0.7005 | [0.6636, 0.7363] | 0.6794 | 0.6580 | 0.7435 | 73/109/0/158 |

## Baselines and acceptance

| Symbol | Development winner | Winner balanced accuracy | Majority baseline | Previous-direction baseline | CI lower > 0.50 | Beats both baselines | Accepted |
|---|---|---:|---:|---:|:---:|:---:|:---:|
| ADVANC | logreg | 0.8437 | 0.5000 | 0.4499 | yes | yes | yes |
| KBANK | mlp | 0.8864 | 0.5000 | 0.4443 | yes | yes | yes |

## Equal-weight cross-symbol summary

| Model | Mean balanced accuracy | Mean accuracy | Mean macro-F1 |
|---|---:|---:|---:|
| mlp | 0.8612 | 0.8586 | 0.8580 |
| logreg | 0.7721 | 0.7660 | 0.7530 |
| histgb | 0.8736 | 0.8748 | 0.8733 |

## Interpretation constraint

The test ranking is descriptive. It must not be used to replace either validation-selected winner. Any model or pipeline change retires this holdout from final-test status.
