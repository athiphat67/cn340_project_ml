# Presentation v2 — Task 3 v5 Technical Pipeline

This document contains the main content for a dense six-slide presentation to a technical academic audience. The story follows the actual research decisions: data, features, model procedures, time-aware selection, tuning and robustness, and the untouched final test.

## 1. Data Contract, Quality & Information Screening

### Main point

The project first fixed a point-in-time contract—meaning that only information already available at prediction time could be used—and one common set of scored dates. It then tested whether market, sector, and peer data added measurable signal. More data did not automatically improve the forecast: the accepted input remained the target stock alone.

### Prediction and data contract

| Item | Finalized definition |
|---|---|
| Task | Predict the official same-day closing price of KBANK and ADVANC separately |
| Forecast origin | Close of the latest one-minute bar completed by 15:59, denoted by \(L_t\) |
| Output | Official SET close \(C_t\), in Thai baht without corporate-action adjustment, produced before 16:00 |
| Target used by the model | `T3_LOG_RETURN` = \(\log(C_t/L_t)\); inverse \(\widehat C_t=L_t\exp(\widehat y_t)\) |
| Primary metric | RMSE after converting predictions back to THB prices, calculated separately by stock |
| Core sources | KBANK/ADVANC one-minute OHLCV bars plus official daily closes and prior-close history |
| Development | 4 January 2021–25 August 2025 |
| Final test | 26 August 2025–4 September 2026, physically stored under `sealed/` |

When the four target forms were compared, the predefined selection criteria gave `T1_GAP` a slightly lower error. The project nevertheless chose `T3_LOG_RETURN` for better scale stability and documented that decision explicitly. Regardless of target representation, every prediction was converted back to a raw price before evaluation.

### How data entered the experiment

```text
Immutable source + checksum + timezone + price-basis contract
→ physical development / sealed split
→ one record per stock and trading day using only information available by 15:59
→ ten data-quality checks (DQ01–DQ10)
→ locked list of eligible dates, with a digital fingerprint, and chronological folds
→ staged data-source comparisons on identical rows
```

Data-quality rules that could remove a day used only information observable by 15:59: age of the latest price, delay of the first bar, gaps inside the session, and minimum number of bars before cutoff. Official close and daily volume were diagnostic only and could not decide which dates were scored.

| Readiness evidence | Result |
|---|---|
| Intraday schema | 586,746 bars; no duplicate timestamps, invalid OHLC, nulls, non-positive prices, or negative volumes |
| Cross-source price basis | ATC bar equaled the official close on all 2,220 available comparisons |
| Trading-day filtering | 1,124 official development days → 1,119 days passing all checks; four feed failures and one early market halt removed |
| No-future-data tests | Full data vs data cut at 15:59; changes to post-cutoff bars; changes to the same-day label; prior-only rolling windows; exact cutoff boundary |
| Fair-comparison dates | 741 held-out validation predictions per stock for every stock–model–data combination; no imputation or model-specific row deletion |

### Additional information considered

Sixteen peer-stock data files were audited under the same coverage and no-future-data rules. Eleven passed: BBL, BDMS, CPALL, CPN, IVL, KKP, MINT, PTT, PTTEP, SCC, and TISCO. KTB did not cover the full final period; SCB, TRUE, TTB, and TU had incomplete development coverage or failed trading-day quality checks.

The peer groups available for testing were therefore:

- market proxy: equal-weight intraday basket of the 11 eligible stocks;
- KBANK sector composite: BBL, KKP, and TISCO;
- KBANK individual-peer blocks: the same eligible banking constituents;
- ADVANC sector/peer comparisons: not testable because no delivered ICT stock passed the full data contract;
- daily context experiments: market, sector, and liquidity families, evaluated separately.

### How additional data was accepted or rejected

Ridge and Extra Trees served as two reference models with different learning behavior. An added data group had to improve the previous data set by at least 2% with both reference models, remain stable across time folds, and beat the no-change baseline with at least one reference model.

| Stock | Information set | Ridge RMSE | Extra Trees RMSE | Decision |
|---|---|---:|---:|---|
| KBANK | Target-stock data only (`D0`) | 0.502515 | 0.504754 | Reference data set |
| KBANK | + market basket | 0.504630 | 0.503622 | Not selected |
| KBANK | + banking-sector composite | 0.502085 | 0.499909 | Not selected |
| KBANK | + individual banking peers | 0.505365 | 0.500853 | Not selected |
| ADVANC | Target-stock data only (`D0`) | 1.033758 | 1.050271 | Reference data set |
| ADVANC | + market basket | 1.041414 | 1.050426 | Not selected |
| ADVANC | + ICT sector / peers | — | — | Not testable with available data |

The no-change baseline (`B0_NO_CHANGE`) RMSE was 0.493206 for KBANK and 1.029589 for ADVANC, so every tested stock–model–data combination still performed worse. The closest addition—KBANK’s sector composite—improved only 0.50% with Ridge and 0.74% with Extra Trees, below the required 2%. Feature engineering therefore continued with each target stock’s own price history only (`D0_TARGET_STOCK_ONLY`).

### Suggested narration

“We began by fixing the data contract, not by fitting models. Every usable feature had to exist by 15:59, and the later test period was stored separately and could not be opened during development. Ten data-quality checks reduced 1,124 sessions to one common 1,119-session population. We then added market, sector, and peer information one group at a time. None met the required improvement and baseline criteria, so we continued with target-stock data only.”

---

## 2. Feature Engineering & Group-Based Selection

### Main point

Feature engineering was separated from data selection. With the data source, dates, chronological splits, and two reference models held constant, the experiment added one economically motivated feature group at a time. The final representation contained 11 scale-free variables: seven core features plus four momentum/reversal features selected together.

### Why v5.2 used scale-free features

Raw price levels made cross-period generalization difficult, especially for ADVANC: 35.7% of its fold-3 validation prices lay above the training price range, where Extra Trees cannot extrapolate. v5.2 therefore removed raw `cutoff_price` and `previous_official_close` from model X and normalized realized volatility by the number of observed return intervals.

`cutoff_price` remained only as the reference price for the no-change baseline and for deterministic target inversion; it never entered the model feature matrix.

### Seven core features (internal label: F0)

| Feature | Construction available by 15:59 | Technical role |
|---|---|---|
| `overnight_gap` | \(L_t/C_{t-1}-1\) | Cutoff move relative to the previous official close; despite its legacy name, it is not an open-only overnight gap |
| `previous_day_return` | \(C_{t-1}/C_{t-2}-1\) | One-day lagged return |
| `return_5d` | \(C_{t-1}/C_{t-6}-1\) | Medium-horizon momentum/reversal context |
| `volatility_20d` | Volatility from the 20 prior official closes | Recent historical volatility level; current close excluded |
| `open_to_cutoff_return` | \(L_t/O_t-1\) | Same-day movement from the first eligible open to cutoff |
| `intraday_range` | \((\max H_i-\min L_i)/L_t\), bars completed by cutoff | Scale-free observed session range |
| `realized_volatility_per_bar` | \(\sqrt{\sum_i(\Delta\log p_i)^2/n}\) | Intraday volatility normalized by observed return count |

### Additional feature groups tested

| Family | Variables | Hypothesis | Outcome |
|---|---|---|---|
| Momentum and price position (`F1`) | `opening30_return`, `last30m_return`, `close_position_20d`, `cutoff_position_in_session_range` | Opening information, fresh late-session momentum, and position-dependent continuation/reversal | **Selected** |
| Volatility structure (`F2`) | `rv_ratio_20d`, `late_vol_share`, `session_move_z` | Whether current/late volatility is abnormal relative to history | Not selected |
| Trading activity and data freshness (`F3`) | `price_signed_tick_volume_imbalance`, `zero_tick_share`, `origin_staleness_minutes` | Directional tick activity, trading inactivity, and freshness of the last observed price | Not selected |

The four selected momentum and price-position variables were computed as:

- `opening30_return`: last price within 30 elapsed minutes of the first eligible bar divided by that bar’s open, minus one;
- `last30m_return`: \(L_t\) divided by the latest price available by 15:29, minus one;
- `close_position_20d`: the previous official close positioned inside the min–max range of the prior 20 official closes;
- `cutoff_position_in_session_range`: \((L_t-\min low_i)/(\max high_i-\min low_i)\) using only completed same-day bars.

### How features were selected

```text
Target-stock data + seven core features as the reference
→ add exactly one feature group
→ build all features before joining the same-day label
→ fit any scaler on each training prefix only
→ score Ridge and Extra Trees on the same 741 held-out validation rows
→ apply the predefined improvement, baseline, and time-fold stability criteria
```

Selection was performed at group level. The experiment could not inspect the four momentum variables individually and then retain only the best ones, because that would reuse the same validation labels for a second selection decision. Individual removal was postponed to a separately planned robustness test.

### Promotion evidence

| Stock | Reference model | Core-only RMSE | Core + momentum RMSE | Gain vs core | Gain vs no-change | Fold wins |
|---|---|---:|---:|---:|---:|---:|
| KBANK | Ridge | 0.502515 | **0.490863** | 2.32% | 0.48% | 4/4 |
| KBANK | Extra Trees | 0.504754 | **0.488126** | 3.29% | 1.03% | 4/4 |
| ADVANC | Ridge | 1.033758 | **1.008408** | 2.45% | 2.06% | 4/4 |
| ADVANC | Extra Trees | 1.050271 | **1.012498** | 3.60% | 1.66% | 3/4 |

The volatility and trading-activity groups failed the required incremental improvement and no-change-baseline criteria. Combining every candidate variable was evaluated only as a diagnostic and did not outperform the selected representation consistently. Every model in the next stage therefore received the same ordered vector of seven core plus four momentum/price-position features, totaling 11 variables.

### Suggested narration

“We did not select individual variables by repeatedly checking validation scores. We defined three feature groups and changed only one group per experiment. The four momentum-and-price-position variables improved the seven-feature reference by 2.3 to 3.6 percent under both Ridge and Extra Trees, while the volatility and trading-activity groups did not meet the criteria. The four successful variables were therefore kept together, producing one fixed 11-column input for fair model comparison.”

---

## 3. Models Tested & Model-Specific Input Processing

### Main point

The model-comparison stage evaluated 13 complete prediction procedures, not just estimator names. Every model received the same information and scoring dates, but its input representation and permitted preprocessing matched the model family and were finalized before any score was observed.

### Two model input formats

```text
Single-session tabular models (`Track A`)
current eligible session → ordered 11-feature vector x_t ∈ R¹¹

Twenty-session sequence models (`Track B`)
last 20 eligible sessions, including t → X_t ∈ R²⁰ˣ¹¹
19 earliest rows are context-only; validation endpoints remain the same 741 dates
```

The sequence input used eligible trading sessions rather than calendar days, with no padding or imputation. Each window was assigned to a time fold using its final date. A validation window could contain features observed on earlier validation dates, but no validation label could update the model or scaler.

### Candidate procedures and initial settings

| ID / model | Input and preprocessing | Initial procedure fixed before comparison |
|---|---|---|
| `A01_RIDGE` | 11-vector; StandardScaler(X) | Ridge alpha 1, intercept, SVD |
| `A02_DT` | Raw 11-vector | squared error, depth 3, minimum leaf 20 |
| `A03_ET` | Raw 11-vector | 300 trees, unlimited depth, minimum leaf 5, all features, no bootstrap |
| `A04_RF` | Raw 11-vector | 300 trees, unlimited depth, minimum leaf 5, all features, bootstrap |
| `A05_XGB` | Raw 11-vector | 300 rounds, depth 2, learning rate 0.03, histogram tree method |
| `A06_LGBM` | Raw 11-vector | 300 rounds, 7 leaves, depth 3, minimum child 30, learning rate 0.03 |
| `A07_CAT` | Raw numeric 11-vector | 300 iterations, depth 3, learning rate 0.03, ordered input, no best-model selection |
| `A08_ANN1` | Scaled 11-vector | 11 → 32 ReLU → 1 Linear; 417 parameters |
| `A09_ANN2` | Scaled 11-vector | 11 → 32 ReLU → 16 ReLU → 1; 929 parameters |
| `A10_HURDLE` | Scaled 11-vector, two training subsets | Move classifier plus signed-return regressor; each 11 → 32 ReLU → 1 |
| `B01_FLAT_MLP` | Scaled 20×11 window flattened to 220 inputs | 220 → 32 ReLU → 1; 7,105 parameters |
| `B02_GRU` | Scaled ordered 20×11 window | One unidirectional GRU layer, hidden size 8, last output → Linear 1 |
| `B03_TCN` | Scaled ordered 20×11 window | 8 channels, causal residual blocks, dilations 1/2/4, receptive field 29 |

### Shared versus model-specific processing

| Stage | Linear / neural procedures | Tree / boosting procedures | Temporal procedures |
|---|---|---|---|
| X input | Standardized using only the current fold’s training rows | Raw finite feature values | Standardized using each distinct training context row once, not repeated overlapping-window occurrences |
| y input | Standardized T3 with training mean and population SD | Same standardized T3 contract | y statistics from supervised training endpoints only |
| Missing data | Stop and report an error; never fill missing values | Same rule, even when the library can handle missing values | No padded or synthetic sessions |
| Validation use | Scoring only | No early stopping or best-iteration selection | No state or parameter update from validation labels |
| Output | Undo y scaling → inverse T3 to price | Same | Same |
| Postprocessing | No clipping, tick rounding, or fallback | Same | Same |

For Hurdle, the move label was \(z_t=1[C_t\ne L_t]\). A classifier used all training rows, while the signed-return regressor used moving rows only. At inference:

\[
\widehat p_t=\sigma(\text{classifier logit}),\qquad
\widehat r_t=\widehat p_t\,\widehat m_t,\qquad
\widehat C_t=L_t\exp(\widehat r_t)
\]

The regressor output was unscaled before probability mixing; no tuned hard threshold was used.

### Neural-network training configuration

All neural procedures used PyTorch, AdamW with learning rate 0.001 and weight decay 0.001, batch size 64, 300 fixed epochs, chronological batches, `shuffle=false`, no dropout, gradient-norm clipping at 1.0, deterministic CPU execution, and fold seeds 340–343. The final epoch was used; validation did not select a checkpoint or extend the budget.

### Suggested narration

“The comparison controlled the available information, but different model families require different input shapes. Single-session models used the current 11-feature vector, while sequence models used twenty ordered sessions of the same features. Trees received raw numerical inputs, whereas Ridge and neural models used scaling learned from training data only. Hurdle used separate move-classification and return-regression stages. We compared complete end-to-end procedures while preventing preprocessing or validation access from becoming a hidden advantage.”

---

## 4. Time-Aware Training, Validation & Model Selection

### Main point

All development decisions used expanding walk-forward validation. The primary objective was future price RMSE, while fold stability and MAE limited procedures that improved large errors by creating too much error on the many zero-move days.

### Chronological split

| Fold | Training period | Train rows | Validation period | Validation rows |
|---:|---|---:|---|---:|
| 1 | 4 Jan 2021–4 Aug 2022 | 378 | 5 Aug 2022–11 May 2023 | 186 |
| 2 | 4 Jan 2021–11 May 2023 | 564 | 12 May 2023–8 Feb 2024 | 185 |
| 3 | 4 Jan 2021–8 Feb 2024 | 749 | 9 Feb 2024–13 Nov 2024 | 185 |
| 4 | 4 Jan 2021–13 Nov 2024 | 934 | 14 Nov 2024–25 Aug 2025 | 185 |

There was no random split and no test-set tuning. For every fold, feature scaling, target scaling, estimator fitting, and model-specific statistics used only the earlier training period. The four validation blocks contributed 741 combined held-out predictions per stock.

### Metrics and model-advancement criteria

The primary metric was RMSE calculated after every prediction had been converted back to a THB closing price:

\[
\operatorname{RMSE}=\sqrt{\frac{1}{N}\sum_{t=1}^{N}(C_t-\widehat C_t)^2}
\]

`B0_NO_CHANGE` predicted \(\widehat C_t=L_t\). Secondary diagnostics included MAE and

\[
R^2_{\mathrm{OOS}}=1-\frac{\sum_t(C_t-\widehat C_t)^2}
{\sum_t(C_t-L_t)^2}.
\]

A model could advance to hyperparameter tuning only if it satisfied all four criteria against the no-change baseline:

1. pooled RMSE strictly below B0;
2. lower RMSE in at least three of four folds;
3. no single-fold RMSE degradation above 5%;
4. pooled MAE degradation no greater than 1%.

GRU and TCN additionally had to beat the matched flattened-history MLP to demonstrate value from the sequence architecture itself.

### Why B0 is a strong comparator

Across the full 1,119-session development population, the official close equaled \(L_t\) on 40.5% of KBANK days and 36.7% of ADVANC days; it was within one tick on approximately 89% of days. B0 therefore has exactly zero error on a large part of the population without estimating any parameters.

### Model-comparison results

| Procedure | KBANK RMSE | ADVANC RMSE | Why it did or did not advance |
|---|---:|---:|---|
| B0 reference | **0.493206** | **1.029589** | Baseline retained as the reference |
| Ridge | 0.490863 | **1.008408** | Lower RMSE; exceeds the absolute-error limit |
| Decision Tree | 0.501732 | 1.052789 | Loses to B0 |
| Extra Trees | **0.488189** | 1.012439 | Best KBANK RMSE; exceeds the absolute-error limit |
| Random Forest | 0.492013 | 1.032716 | Small KBANK RMSE gain; does not meet all criteria |
| XGBoost | 0.496755 | 1.016721 | ADVANC RMSE improves; exceeds the absolute-error limit |
| LightGBM | 0.509728 | 1.029960 | Loses to B0 |
| CatBoost | 0.491148 | 1.015338 | Lower RMSE; exceeds the absolute-error limit |
| ANN1 | 0.525926 | 1.108278 | 6.63% / 7.64% worse than B0 |
| ANN2 | 0.613184 | 1.328740 | Worse than ANN1 |
| Hurdle NN | 0.532305 | 1.093741 | Does not beat B0 |
| Flattened MLP | 0.583236 | 1.236618 | Best of the temporal-input neural procedures |
| GRU | 0.609303 | 1.308084 | Does not beat flattened MLP |
| TCN | 0.761142 | 1.682285 | Does not beat flattened MLP |

### How the selected procedure evolved

```text
No-change prediction established as the reference
→ four momentum/price-position features show development value with Ridge and Extra Trees
→ 13 complete procedures compared on identical chronological validation blocks
→ no procedure meets all four advancement criteria
→ no model advances automatically; no-change remains the reference
```

The limiting criterion was MAE: even the best candidate on this measure degraded MAE by 5.00%, above the 1% limit. Leading models reduced large errors on moving days but introduced small non-zero errors when the no-change prediction was exact. Squared error rewarded the moving-day improvement, while absolute error exposed the zero-move cost.

### Suggested narration

“The four expanding folds simulate repeated deployment into later periods. RMSE was the optimization target, but a model also had to win most time blocks, avoid serious deterioration in any block, and keep MAE harm below one percent. Extra Trees led KBANK and Ridge led ADVANC on RMSE, yet all thirteen procedures exceeded the MAE limit. Therefore, no model automatically advanced to tuning under the original criteria.”

---

## 5. Nested Tuning, Shrinkage, Robustness & Final Lock

### Main point

After no model met all four original advancement criteria, the project separately approved one limited follow-up experiment using only Ridge and Extra Trees. Nested chronological selection and shrinking the predicted price movement toward the no-change baseline produced a conservative Ridge correction that passed every main validation criterion, survived robustness checks, and was fully locked before final-test access.

### Limited search space defined before tuning

| Procedure component | Values considered |
|---|---|
| Ridge | alpha = 0.001, 0.01, 0.1, 1, 10, 100, 1000; intercept; SVD solver |
| Extra Trees | minimum leaf = 5/20/60; depth = 3/unlimited; max features = 0.5/1.0; 300 trees |
| Fraction of the model’s predicted price movement retained | lambda = 0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00 |

Shrinkage moved the model forecast toward B0 after the inverse target transform:

\[
\widehat C^{\mathrm{shrunk}}_t
=L_t+\lambda\left(\widehat C^{\mathrm{model}}_t-L_t\right).
\]

Thus \(\lambda=0\) is B0, \(\lambda=1\) is the full model, and the final \(\lambda=0.10\) retains only 10% of Ridge’s predicted movement.

### Nested selection procedure: settings chosen inside training data

```text
For each main training period (commonly called the outer split):
  create 3 smaller chronological validation blocks inside it, after 189 initial sessions
  → fit every registered model-setting × lambda pair only on each smaller split’s training portion
  → apply RMSE, time-block win, worst-block, and MAE criteria inside the training period
  → choose one setting without reading the main validation labels
  → refit on the complete main training period
  → evaluate once on its untouched main validation block

After performance is confirmed across all four main validation blocks:
  repeat the same internal selection algorithm on all development data
  → produce one static full-development model for the final lock
```

Each primary pass used 515 physical fits, below the approved 546-fit maximum; a second pass reproduced predictions and selections exactly.

### Performance on the four main validation blocks

| Stock | Procedure | RMSE | Gain vs no-change | Block wins | Worst block | MAE harm | Meets all criteria |
|---|---|---:|---:|---:|---:|---:|---|
| KBANK | tuned/shrunk Ridge | **0.491590** | 0.328% | 4/4 | 0.117% better | 0.691% | **Yes** |
| KBANK | tuned/shrunk Extra Trees | 0.492089 | 0.227% | 2/4 | 0.124% worse | 0.571% | No: fold wins |
| ADVANC | tuned/shrunk Ridge | 1.024028 | 0.540% | 4/4 | 0.374% better | 0.532% | **Yes** |
| ADVANC | tuned/shrunk Extra Trees | 1.021418 | 0.794% | 3/4 | 0.169% worse | 2.212% | No: MAE |

The full-development selector chose:

| Stock | Final model | Alpha | Lambda | Final-period behavior |
|---|---|---:|---:|---|
| KBANK | Ridge | 10 | 0.10 | Static fitted state; no final-label updates |
| ADVANC | Ridge | 100 | 0.10 | Static fitted state; no final-label updates |

### Robustness checks before locking the system

| Audit | Evidence |
|---|---|
| Remove all four momentum/price-position features | Full model improved RMSE by 0.365% for KBANK and 0.538% for ADVANC; 4/4 paired time-block wins |
| Remove one selected feature at a time | No removal improved the chosen model by the predefined 1% threshold for reconsidering the design |
| Target sensitivity | T2 and T3 were practically equivalent; T0 and T1 selected B0 in all four folds |
| Local alpha/lambda sensitivity | No nearby setting both improved at least 1% and retained every original acceptance criterion |
| Market-condition checks | Candidate beat the no-change baseline in every adequately sized volatility and cutoff-price group; groups with too few observations were reported but not used as evidence |
| Repeated execution test | Thirty repeated two-stock predictions stayed below five seconds; maximum observed compute time 0.00155 s, excluding data-provider latency |
| Integrity and reproduction | Two independent robustness runs passed all 25 technical checks and reproduced deterministic evidence exactly |

The final-lock stage then fixed the T3 target, target-stock-only data, exact 11-feature order, both scalers and fitted Ridge states, alpha/lambda, digital fingerprints of the data/code/environment, execution command, no-refit policy, failure behavior, and report template. Two development-only trial runs passed all 17 technical checks before a separate one-time authorization was issued for the final test.

### Suggested narration

“Because no model met every original criterion, we documented and separately approved one limited follow-up using only Ridge and Extra Trees. Smaller time splits inside each training period selected model complexity and how much predicted movement to retain; the main validation labels only measured the finished procedure. Ridge using ten percent of its predicted movement passed all four criteria for both stocks. Feature-removal, target, hyperparameter, market-condition, repeatability, and no-future-data checks found no unresolved design choice, so the complete executable system—not just the model name—was locked.”

---

## 6. Previously Unseen Final Test & Technical Conclusions

### Main point

The finalized static Ridge system was evaluated once on 250 future sessions per stock. It achieved a small RMSE improvement over the no-change baseline for both stocks with complete coverage and no technical deviation, while slightly worsening MAE because the no-change prediction remains exact on zero-move days.

### One-time evaluation controls

| Control | Final-test evidence |
|---|---|
| Locked configuration | The digital fingerprint of every finalized setting matched one single-use authorization and one exact run ID |
| Population | 26 August 2025–4 September 2026; 250 eligible dates per stock |
| Model state | Static full-development Ridge and scaler; no refit or final-label update |
| Label isolation | Feature-only prediction artifact written and hashed before official-close labels were joined |
| Fair comparison | Ridge and the no-change baseline were scored on identical dates |
| Missing/failure policy | No missing or nonfinite predictions, imputation, fallback, rounding, clipping, or excluded feature rows |
| Verification | All 17 technical checks passed; no deviation or technical failure |

### Primary final-test result

| Stock | Rows | Final Ridge RMSE | No-change RMSE | RMSE improvement | OOS R² |
|---|---:|---:|---:|---:|---:|
| KBANK | 250 | **0.683479** | 0.689202 | **0.830%** | 0.016541 |
| ADVANC | 250 | **1.241437** | 1.249000 | **0.606%** | 0.012074 |

The final gains remained in the same sub-1% order of magnitude as development: walk-forward validation improvement was 0.328% for KBANK and 0.540% for ADVANC, while the untouched test produced 0.830% and 0.606%, respectively. The evidence supports a small edge, not a large forecasting breakthrough.

### Where the gain and cost occurred

| Stock | Ridge MAE | No-change MAE | Moving-day Ridge/no-change RMSE | Direction accuracy on moving days | Zero-move rows |
|---|---:|---:|---|---:|---:|
| KBANK | 0.506235 | **0.506000** | **0.846367** / 0.853538 | 68.7% | 87/250 |
| ADVANC | 0.892892 | **0.888000** | **1.571328** / 1.581139 | 59.0% | 94/250 |

On zero-move days, B0 RMSE was exactly zero, while the continuous Ridge correction produced small errors: 0.016222 for KBANK and 0.035098 for ADVANC. On moving days, the candidate lowered RMSE for both stocks. ADVANC negative-move days were the single report-only direction slice with slightly worse RMSE than B0, 1.452923 versus 1.450022.

### Technical conclusion

```text
Validated result:
  static target-stock Ridge + 11 scale-free features + 10% of its predicted movement
  beats no-change RMSE on both untouched stock-specific tests.

Not established:
  a large economic gain, superiority on MAE, usefulness of rejected data under every
  possible representation, or generalization beyond these two stocks and this period.
```

- The useful development contribution came from the four momentum/price-position features, not from adding the tested external information.
- Simpler regularized linear structure generalized better than the tested high-capacity ANN and sequence procedures under the available sample size.
- Shrinkage was essential for satisfying the predefined MAE guard during development.
- The final test is now used. The model cannot be tuned or rerun in response to this result; further research requires a new version and a new future holdout.

### Suggested narration

“The separately stored future test was opened once after the executable system was fully locked. On 250 future days per stock, Ridge reduced RMSE by 0.83 percent for KBANK and 0.61 percent for ADVANC, with full coverage and no technical failure. The gain came from moving days; MAE remained slightly worse because the no-change prediction is exact when the close does not move. The correct conclusion is narrow: this static Ridge procedure, using only ten percent of its predicted movement, has a small out-of-sample RMSE edge for these two stocks—not that every metric or every market condition is solved.”
