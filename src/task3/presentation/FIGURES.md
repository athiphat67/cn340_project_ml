# Defence deck figures — what each one claims and where it comes from

Regenerate all of them with:

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.presentation.figures
```

Output lands in `artifacts/task3/v5_2/presentation-figures/`. Every figure reads a
finished artifact; no model is refit and the sealed final test is not opened.

| Figure | Slide | Source | The one claim it carries |
|---|---|---|---|
| `G1_selection_curves.png` | 4 | `diag-selection-20260912/results.json` | Forward and backward trace the same U, bottoming at 5 features; the locked 11-feature model sits on the right-hand upslope. Diagnostic only. |
| `G1_selection_KBANK.png`, `G1_selection_ADVANC.png` | 4 | same as G1 | The G1 claim, one file per symbol at the card's slot size (6.00 x 2.21 in, 300 dpi, 1800 x 663 px, fixed margins so both plot boxes align). Feature picks are printed by the runner for the caption, not drawn. Place at 864 x 318 px on a 1920 x 1080 slide. |
| `G2_rmse_mae_acceptance.png` | 5 | `m4-model-run-a-20260910/metrics.json` | All 13 M4 procedures beat or approach B0 on RMSE and every one breaches the 1% MAE ceiling. The acceptance rectangle is empty, which is why M4 produced no finalist. |
| `G3_lambda_sweep.png` | 6 | `m4-model-run-a-20260910/predictions.parquet` | lambda = 0.10 is the largest searched shrinkage that clears the same 1% MAE ceiling; the RMSE-optimal lambda (0.57 / 0.67) is rejected at MAE +4.2% / +3.9%. |
| `G4_gap_ticks_histogram.png` | 1 | frozen development snapshot | 40.5% (KBANK) and 36.7% (ADVANC) of sessions do not move a single tick after 15:59. This is the noise floor that makes the final-test +0.83% / +0.61% meaningful. |
| `G5_timeline.png` | 1 | `diag-selection-20260912/results.json` folds | Four expanding folds inside development, one sealed window after 25 Aug 2025, read once after the freeze. |
| `G6_m2_rmse_ladder.png` | 2 (backup) | `m2-intraday-run-c-20260910/metrics.json` | No information step cut RMSE by 2% against the previous step in either model, and no cell reached B0. ADVANC sector/peers are not testable. |
| `G7_m2_bootstrap_ci.png` | 2 (backup) | `m2-intraday-run-c-20260910/supporting_diagnostics.json` | Every step's 90% block-bootstrap interval touches zero and sits wholly below the 3.96% MSE equivalent of the 2% bar. Supporting only. |
| `G8_m2_fold_changes.png` | 2 (backup) | `m2-intraday-run-c-20260910/metrics.json` folds | No step wins 3 of 4 folds in both models; + sector Extra Trees is 3/4 but Ridge is 2/4. |
| `G9_m2_zero_gap_decomposition.png` | 2 (backup) | `m2-intraday-run-c-20260910/predictions.parquet` | KBANK + sector loses to B0 mostly on days the close did not move (83% Ridge, 92% Extra Trees of the extra squared error). Post-hoc explanation only. |
| `G10_peer_coverage.png` | 2 (backup) | `m2-intraday-readiness-20260910/data_quality_report.json` | 11 of 16 peer files cover all 1,119 development dates and every final-test date; KTB fails only the final window. |
| `G11_price_range_shift.png` | 2 (Feature Extraction, backup) | frozen development snapshot + `diag-selection-20260912/results.json` folds | 35.7% of ADVANC's 185 fold-3 validation rows sit above the training max cutoff price (240.00); KBANK 0.0%. Why raw price levels left the feature set (`06_V52_REVISION.md` §2.1). The runner asserts both numbers. |
| `G12_m3_family_gain.png` | 3b (Feature Screening) | `m3-feature-run-a-20260910/comparisons.json` | With data fixed at D0, only F0 + F1 clears the 2% bar over F0 with both Ridge and Extra Trees on both stocks; F2 and F3 fall short or make Ridge worse. Slide text in `slide_m3_feature_screening.md`. |
| `G13_m4_mae_split.png` | 6 (Model Selection) | `m4-model-run-a-20260910/predictions.parquet` | The M4 leader (KBANK Extra Trees, ADVANC Ridge) cuts MAE 6.3% / 8.1% on moving days but adds 0.110 / 0.257 THB on the 43.2% / 39.3% of days the close did not move, where B0 is exact. Reproduces `13_M4_MODEL_COMPARISON_REPORT.md` §4; the runner asserts it. Post-hoc only. |
| `G14_test_moving_split.png` | 7 (Evaluation, backup) | `final-test-v52-untouched/evaluated_predictions.parquet` + `m5-tuning-run-a-20260911/predictions.parquet` | On the final test the shrunk Ridge adds only 0.012 / 0.028 THB MAE on the 87 / 94 still days (unshrunk M4 Ridge in CV: 0.097 / 0.257) and is still lower on moving days. Reproduces `final_report_v5.md` §13.2 / §13.7; the runner asserts it. Post-hoc only. |
| `G15_cv_vs_test.png` | 7 (Evaluation, backup) | same as G14 | RMSE gain over B0 is positive in all 4 outer folds, pooled CV (+0.33% / +0.54%) and final test (+0.83% / +0.61%). ADVANC fold 1 MAE is +1.80%; the gate is pooled, so it does not fail. |
| `G16_actual_vs_prediction_KBANK.png`, `G16_actual_vs_prediction_ADVANC.png` | 7 (Evaluation) | `final-test-v52-untouched/evaluated_predictions.parquet` | Actual close, B0 no-change baseline and the frozen Ridge prediction across all 250 final-test sessions, one graph per symbol. |
| `diag-selection-20260912/pair_rmse_heatmap.png` | 4 (spare) | same as G1 | All 55 feature pairs; `last30m_return` and `cutoff_position_in_session_range` dominate. Tier 3. |

## Numbers a reviewer may check

- G1 reproduces the accepted M3 Ridge cell at 11 features: 0.490863 / 1.008408 on 741
  out-of-fold rows. The runner asserts it.
- G2 gate is the predeclared one from `03_PROTOCOL.md §10`: pooled MAE may degrade at
  most 1% against `B0_NO_CHANGE`. Smallest degradation achieved by any candidate: +5.00%.
- G3's feasible lambda band is computed on the M4 Ridge base (alpha 1.0), while the
  deployed procedure used the per-fold alpha selected by inner CV. The band explains the
  binding constraint; it is not the selection record. That is
  `15_M5_TUNING_REPORT.md` §4.
- G4's zero bin is exact non-movement, not "rounds to zero ticks". One ADVANC session
  sits half a tick away and belongs in bin 1; rounding it into bin 0 would report 36.8%.
- `G3_lambda_summary.json` and `G4_gap_summary.json` carry the figures' own numbers.

- G6-G9 read `m2-intraday-run-c`, never run-a/b: the run-a/b bootstrap intervals do not
  contain their own means. G7 asserts every interval brackets its mean.
- G9 zero-move share is 43.2% on the 741 scored rows, not the 40.5% of G4 (1,119 rows).

## What none of these may be used for

G1 is a post-hoc diagnostic. The deployed model was selected by the group-level M3
protocol before the final test was opened, so nothing in these figures can re-select a
model — see `21_DIAGNOSTIC_FEATURE_SELECTION.md`.
