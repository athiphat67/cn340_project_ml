# Task 3 v5.2 — Forward / backward / all-pairs feature diagnostics

- Status: `REPORT_ONLY_DIAGNOSTIC` — cannot select, promote or replace a model
- Run ID: `diag-selection-20260912`, artifacts in `artifacts/task3/v5_2/diag-selection-20260912/`
- Runner: `pipeline/diagnostics_selection.py`
- Reference model: `A0_RIDGE` (StandardScaler + Ridge alpha=1.0), the frozen v5.2 anchor
- Target: `T3_LOG_RETURN`, scored in price space
- Population: the frozen development set, 741 out-of-fold rows per symbol, 4 expanding folds
- Final test: `NOT_READ_BY_THIS_RUN`

## The protocol statement that governs this document

The deployed model was selected by the group-level M3 protocol **before** the final
test was opened, and its one untouched evaluation is already reported in
`20_M7_FINAL_REPORT.md`. Forward selection, backward elimination and the pair grid
below are reported as **diagnostics only**. None of them may change the locked
eleven-feature model. Re-selecting now would spend the final test a second time on a
model chosen with knowledge of the test result, which is a worse methodological
failure than never running forward selection at all.

Read every number below as "this is what the development folds say about individual
features", never as "this is the model we should have shipped".

## Harness equality with the accepted M3 run

The full-pool cell of this search reproduces the accepted M3 Ridge F0+F1 result to
six decimal places on both symbols, which is the check that the diagnostic sits on
the same population, folds, target and estimator as the frozen pipeline. The runner
asserts this and aborts if it drifts.

| Symbol | Rows | M3 report (11_M3) | This run | B0 no-change |
|---|---:|---:|---:|---:|
| KBANK | 741 | 0.490863 | 0.490863 | 0.493206 |
| ADVANC | 741 | 1.008408 | 1.008408 | 1.029589 |

Population digest unchanged versus the reference scoring manifest
(`population_unchanged_vs_reference_manifest: true`), eligible-dates SHA-256
`b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477`.

## Search cost

Per symbol: forward 11+10+...+1 = 66 subset evaluations, backward 66, all pairs 55,
which collapse to 155 distinct subsets after caching the overlap, at 4 Ridge fits
each — 620 fits per symbol, 1,240 in total, seconds of wall clock.

## Result 1 — both searches trace the same curve, and it is U-shaped

`rmse_vs_feature_count.png` is the single chart for the slide. Forward and backward
select **identical subsets at every size for KBANK, and at every size from 3 upward
for ADVANC**. Two searches that start from opposite ends and agree on the whole path
is the strongest statement this diagnostic can make about feature ordering.

| n features | KBANK RMSE | vs B0 | ADVANC RMSE | vs B0 |
|---:|---:|---:|---:|---:|
| 1 | 0.488363 | +0.98% | 1.011253 | +1.78% |
| 2 | 0.486340 | +1.39% | 1.007530 | +2.14% |
| 3 | 0.485987 | +1.46% | 1.000144 | +2.86% |
| 4 | 0.483641 | +1.94% | 0.997486 | +3.12% |
| **5** | **0.483155** | **+2.04%** | **0.997220** | **+3.14%** |
| 6 | 0.483206 | +2.03% | 0.997676 | +3.10% |
| 7 | 0.483612 | +1.95% | 0.998390 | +3.03% |
| 8 | 0.484221 | +1.82% | 0.999540 | +2.92% |
| 9 | 0.484839 | +1.70% | 1.001678 | +2.71% |
| 10 | 0.487665 | +1.12% | 1.005711 | +2.32% |
| 11 (locked) | 0.490863 | +0.48% | 1.008408 | +2.06% |

Both curves bottom out at five features and then degrade monotonically as the
remaining six are added. On development folds the locked eleven-feature model gives
up roughly 1.6 RMSE percentage points against B0 on KBANK and 1.1 on ADVANC relative
to a five-feature Ridge. The last two features added — `intraday_range` and
`realized_volatility_per_bar` on KBANK, `volatility_20d` and `close_position_20d` on
ADVANC — account for most of that loss.

The five features the two searches converge on:

| Rank | KBANK | ADVANC |
|---:|---|---|
| 1 | `last30m_return` | `last30m_return` |
| 2 | `return_5d` | `cutoff_position_in_session_range` |
| 3 | `cutoff_position_in_session_range` | `open_to_cutoff_return` |
| 4 | `open_to_cutoff_return` | `opening30_return` |
| 5 | `opening30_return` | `overnight_gap` |

Four of five are shared across two unrelated stocks, and three of them
(`last30m_return`, `cutoff_position_in_session_range`, `opening30_return`) are M3's
promoted F1 family. The diagnostic therefore agrees with the M3 family-level
decision about *where* the signal is, while disagreeing about how many features to
carry.

## Result 2 — the pair grid

`pair_rmse_heatmap.png` is the direct answer to "which pair is better", with single
features on the diagonal. Best pairs:

| Symbol | Best pair | Pair RMSE | Best single in the pair | Gain from pairing |
|---|---|---:|---:|---:|
| KBANK | `return_5d` + `last30m_return` | 0.486340 | 0.488363 | 0.002023 |
| ADVANC | `open_to_cutoff_return` + `cutoff_position_in_session_range` | 1.006825 | 1.016229 | 0.009405 |

Best single features, both symbols: `last30m_return` (0.488363 KBANK, 1.011253
ADVANC), then `cutoff_position_in_session_range`. Worst singles are the volatility
terms — `realized_volatility_per_bar` (0.500538 KBANK) and `close_position_20d`
(1.032986 ADVANC), both worse than B0 on their own.

The ADVANC entry is the interesting one: neither member of its best pair is the best
single feature, and the pair beats its own best member by nearly four times the
KBANK gain. That is the case for looking at pairs rather than ranking features one at
a time — but note it also means forward selection, which commits to
`last30m_return` first, never reaches that pair. Backward elimination does
(ADVANC n=2, 1.006825 versus forward's 1.007530); this is the only size at which the
two paths disagree.

## What this does and does not license

Admissible:

- Individual and pairwise feature contribution on the development folds, under Ridge.
- The statement that forward and backward agree, which is evidence the ordering is
  stable rather than an artifact of search direction.
- The statement that the locked model carries six features that hurt development RMSE.

Not admissible:

- Any change to the frozen eleven-feature model, its manifest or its reported final
  test.
- Treating the five-feature RMSE as an estimate of untouched generalisation. It is the
  minimum of 66 searched subsets on a repeatedly used population; its optimism is
  unquantified and larger than the margins in the table.
- Comparing these numbers against the final-test numbers in `20_M7_FINAL_REPORT.md`.
  Different window, different population, one of them selected on.

The honest framing for the defence: the eleven-feature pool was frozen at family
level by a pre-registered protocol, which is why it could be tested once and
honestly. Forward/backward selection run after the fact shows the pool is larger
than it needs to be, and that finding belongs in future work, not in a re-selection.

## Result 3 — the five-feature subsets under the full nested M5 procedure

Run `diag-m5-top5-20260914`, runner `pipeline/diagnostics_m5_subset.py`. The M6
nested-variation runner is reused unchanged (alpha × lambda nested selection, same
outer gates); the eleven-feature cell reproduces the accepted M5 metrics exactly or
the run aborts. 352 fits. Final test not read.

| Symbol | Features | RMSE | vs B0 | Fold wins | Worst fold | MAE harm | B0 gates |
|---|---|---:|---:|---:|---:|---:|---|
| KBANK | 11 (pinned M5) | 0.491590 | +0.328% | 4/4 | −0.117% | +0.691% | PASS |
| KBANK | 5 | 0.490716 | +0.505% | 4/4 | −0.458% | +0.821% | PASS |
| ADVANC | 11 (pinned M5) | 1.024028 | +0.540% | 4/4 | −0.374% | +0.532% | PASS |
| ADVANC | 5 | 1.015638 | +1.355% | 4/4 | −0.953% | +0.737% | PASS |

Five versus eleven: KBANK +0.18% RMSE (3/4 folds), ADVANC +0.82% (4/4 folds). Both
below the M6 1% unresolved threshold. The anchor-level gap of 1.6 / 1.1 points shrinks
to 0.18 / 0.82 once alpha and lambda are selected. With fewer features the selector
trusts the model more: ADVANC lambda moves from 0.05–0.25 to 0.25–0.50.

This cell is not an honest nested estimate. The five features were chosen by Result 1
on these same 741 outer rows, so the nesting protects alpha/lambda but not the feature
choice. The +0.18 / +0.82 margin is an upper bound, of unknown optimism.

## Reproduce

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions5.pipeline.diagnostics_selection \
  --output-dir artifacts/task3/v5_2/diag-selection-<date>
OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions5.pipeline.diagnostics_m5_subset \
  --output-dir artifacts/task3/v5_2/diag-m5-top5-<date>
```

Refuses to overwrite an existing output directory. Writes `results.json` (full paths,
per-fold metrics, every candidate evaluated at every step), `selection_paths.csv`,
`pair_rmse.csv` and the two figures. The `--no-selfcheck` flag exists only to inspect
a deliberate deviation; the default asserts equality with the accepted M3 cell.
