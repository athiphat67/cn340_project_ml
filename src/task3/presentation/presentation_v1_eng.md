# Presentation v1.1 — Task 3: Closing Price Prediction for ADVANC and KBANK

This document contains the main content for a five-slide presentation with an expected speaking time of four to five minutes. It focuses on the prediction problem, the development path, feature and model selection, and final-test performance.

## 1. Task 3 — Prediction Contract & Objective

### Main point

Task 3 is a regression problem that predicts the official same-day closing prices of `ADVANC` and `KBANK`. The system may use only information available by 15:59 and must produce each prediction before 16:00.

### Prediction contract

| Item | Contract |
|---|---|
| Stocks | ADVANC and KBANK, with a separate fitted model for each stock |
| Input cutoff | 15:59 Asia/Bangkok time |
| Forecast origin | Close of the latest one-minute bar completed by the cutoff, denoted by \(L_t\) |
| Target | Official SET closing price for the same day, denoted by \(C_t\) |
| Output | Raw, unadjusted price in Thai baht per share |
| Prediction deadline | Before 16:00 |
| Primary metric | Closing-price RMSE in Thai baht |

### Primary baseline

`B0_NO_CHANGE` predicts that the official close will equal the latest price available before the cutoff:

\[
\widehat C_t^{B0}=L_t
\]

B0 is a strong short-horizon baseline because the official close is often equal or close to the cutoff price. The ML model must lower RMSE relative to a simple prediction of no price change.

In the v5 development population, the official close equaled \(L_t\) on 40.5% of KBANK days and 36.7% of ADVANC days. The close finished within one tick of \(L_t\) on 88.5% and 89.1% of days, respectively. These frequencies explain why a baseline that fits no model remains competitive.

The system fits each stock separately. KBANK used a THB 0.50 tick throughout the sample, while ADVANC moved from the THB 0.50 band into the THB 1.00 band for most later observations. Differences in price level and tick size make a pooled error across the two stocks difficult to interpret.

### Research question

> Using only information available by 15:59, can the model predict the official closing prices of ADVANC and KBANK with lower RMSE than the B0 no-change baseline on future data that was never used for model development?

### Why the task is difficult

- The official close is formed during the closing auction after the information cutoff.
- Many trading days have a zero closing gap, so B0 predicts those days exactly without fitting a model.
- The short-horizon signal is weak and changes over time, requiring chronological evaluation.

### Suggested narration

“Task 3 predicts the same-day closing prices of ADVANC and KBANK using information available by 15:59 and produces the forecast before 16:00. RMSE is the primary metric, and the central question is whether machine learning can beat the simple rule that predicts no price change.”

---

## 2. Development v3 → v4 → v5: Signal → Trust → Generalization

### Three questions across the versions

| Version | Question | Main change | Lesson |
|---|---|---|---|
| v3 | **Can we find signal?** | Used 10-minute bars, a broad feature set, classical ML, and an MLP | Development results showed a signal worth investigating but did not establish generalization |
| v4 | **Can we trust it?** | Moved to 1-minute bars, expanded the search, and added a later chronological holdout | The advantage did not persist in the later block, so the earlier signal was not yet trustworthy |
| v5 | **Does it generalize?** | Created new evidence with sealed data, 11 scale-free features, 13 procedures, and nested tuning | Froze the system before using an untouched final test to measure out-of-sample performance |

### Technical differences

| Axis | v3 | v4 | v5 |
|---|---|---|---|
| Intraday data | 10-minute bars with the anchor completed at 15:50 | 1-minute bars completed as late as 15:59 | 1-minute bars with physical separation between development and final data |
| Target | Arithmetic closing gap \(C_t-L_t\) | Arithmetic closing gap | Evaluated T0 raw close, T1 gap, T2 simple return, and T3 log return before v5.2 adopted T3 |
| Features | Up to 37 for ADVANC and 45 for KBANK | Approximately 32–52 selected by the procedure in each block | Seven F0 plus four F1 variables, giving 11 scale-free features |
| Models | Fixed classical ladder and an MLP | Added hurdle, ordinal, Elastic Net, PLS, Huber MLP, and ensemble procedures | Thirteen procedures across Linear, Tree/Boosting, ANN, and Sequence families |
| Validation | Three forward-only walk-forward periods with 510 OOF rows per stock | Inner selection in each block followed by evaluation on the later F3 holdout | Four expanding outer folds, nested tuning, robustness, freeze, and final test |

### v3: Can we find signal?

- Ten-minute intraday data placed the latest usable anchor at a bar completed at 15:50.
- A broad feature registry covered own-price history, peer information, and wavelet features.
- Candidate models included Ridge, SVR, Extra Trees, Gradient Boosting, and an MLP.
- Development evidence suggested predictive signal, but it did not show whether the signal would survive a later period.

### v4: Can we trust it?

- One-minute data moved the forecast origin closer to the 15:59 cutoff and shortened the effective horizon.
- The search expanded to additional feature families, hurdle and ordinal models, a Huber MLP, and ensembles.
- Feature and model selection occurred inside each training block before the unchanged procedure was evaluated on a later chronological holdout.
- The advantage did not persist in the later block, showing that strong development performance could depend on the period and selection process.

### v5: Does it generalize?

- v5 created new evidence without using v3 or v4 model rankings to select the final system.
- Development data was physically separated from sealed final data, and the prediction contract was fixed before experimentation.
- Target representations, information sources, and feature families were screened in separate stages.
- The feature universe was reduced from dozens of candidates to 11 scale-free variables.
- Thirteen model procedures were compared under identical inputs and folds.
- Nested chronological tuning and robustness checks preceded one final freeze and one final-test opening.

### Why each version changed

```text
v3 found a signal in development
v4 tested whether the signal was trustworthy across time
v5 measured generalization after the complete system was frozen
```

### Suggested narration

“v3 asked whether we could find a signal. v4 asked whether that signal remained trustworthy when time moved forward. When the advantage did not persist, v5 created new evidence, reduced the feature set, froze every decision, and opened the final test once to measure generalization.”

---

## 3. From Baseline to Features: An Evidence-Driven Workflow

### Starting point after the data handoff

> Task 3 starts from the validated canonical dataset produced by the shared data pipeline, then builds ML evidence one milestone at a time.

Raw-data cleaning, schema validation, duplicate checks, and canonicalization belong to the Data team’s handoff. The ML workflow begins by establishing how to measure progress, then tests whether more information helps, and only then tests which engineered representations add value.

### The M1 → M2 → M3 decision flow

| Milestone | Question | What was tested | Output passed forward |
|---|---|---|---|
| **M1 — Measurement anchor** | How will every later idea be judged? | End-to-end baseline pipeline, B0 no-change comparator, fixed metrics, and four chronological folds | One reproducible reference for all later comparisons |
| **M2 — Information screening** | Does adding more data improve the forecast? | Target-stock data, then market, sector-composite, and individual-peer additions | `D0_TARGET_STOCK_ONLY` for both stocks |
| **M3 — Feature-family screening** | Can better transformations extract useful signal from the selected data? | F1 momentum/reversal, F2 volatility structure, and F3 activity/microstructure against the F0 parent | `F0 + F1`, totaling 11 features |

This order separates three different decisions: **how to measure**, **what data to use**, and **how to represent that data**. A later milestone changes only one layer while keeping the accepted output of the previous milestone fixed.

### M1 — Establish the measurement anchor

M1 first ran the simplest complete prediction system. `B0_NO_CHANGE` represented the rule that the official close equals the latest price available at 15:59; train-mean and linear F0 baselines checked whether a learned correction added value.

The milestone froze the comparison population, price-space RMSE, and four expanding chronological folds. Passing M1 meant that the pipeline produced complete, finite, reproducible predictions—not that a learned model had already beaten B0. Its output became the reference that every M2 and M3 challenger had to improve upon.

### M2 — Test whether more data helps

With measurement fixed, M2 varied only the **information source** while keeping the target, F0 representation, dates, folds, and decision rules unchanged. The ladder started from the target stock alone and then added market, sector-composite, and individual-peer information. Ridge and Extra Trees served as two structurally different anchor models.

- Each addition had to lower RMSE by at least 2% relative to its parent with both anchors, remain stable across folds, and beat B0 with at least one anchor.
- The KBANK sector composite was the closest challenger, but it remained below the promotion threshold and still lost to B0.
- ADVANC lacked an ICT intraday peer set that met the coverage contract. This was recorded as `DATA_UNAVAILABLE`, not as evidence that sector information can never help.
- The accepted M2 output therefore remained `D0_TARGET_STOCK_ONLY` for both stocks.

M2 answered a narrow question: the **tested additions and representations** did not provide reliable incremental value. It did not claim that external market or peer data is universally useless.

### M3 — Test whether engineered features help

After freezing the information source, M3 kept the same dates, folds, anchors, and F0 parent, then added one feature family at a time. This tested whether engineered transformations could extract signal without confusing that effect with access to more data.

| Family | Count | What it represents | Decision |
|---|---:|---|---|
| `F0_V52_SCALE_FREE` | 7 | Core returns, price position, range, and volatility from the target stock | Retained as the parent |
| `F1_MOMENTUM_REVERSAL` | 4 | Movement around the open, the latest 30 minutes, and price position within recent ranges | **Promoted** |
| `F2_VOLATILITY_STRUCTURE` | 3 | Relative and late-session volatility structure | Rejected |
| `F3_ACTIVITY_MICROSTRUCTURE` | 3 | Tick activity, zero-tick share, and source staleness | Rejected |

F1 passed the predeclared gate with both anchor models for both stocks:

| Stock | Anchor | F0 RMSE | F0 + F1 RMSE | Improvement vs parent | Fold wins |
|---|---|---:|---:|---:|---:|
| KBANK | Ridge | 0.502515 | 0.490863 | 2.32% | 4/4 |
| KBANK | Extra Trees | 0.504754 | 0.488126 | 3.29% | 4/4 |
| ADVANC | Ridge | 1.033758 | 1.008408 | 2.45% | 4/4 |
| ADVANC | Extra Trees | 1.050271 | 1.012498 | 3.60% | 3/4 |

F2 and F3 did not reach the 2% incremental gate and did not pass the B0 gate for both stocks. The conclusion is family-level: the four F1 variables added value jointly under this procedure; M3 did not use the same evidence again to select individual variables.

### Final handoff to model selection

| Seven retained F0 features | Four promoted F1 features |
|---|---|
| `overnight_gap` | `opening30_return` |
| `previous_day_return` | `last30m_return` |
| `return_5d` | `close_position_20d` |
| `volatility_20d` | `cutoff_position_in_session_range` |
| `open_to_cutoff_return` |  |
| `intraday_range` |  |
| `realized_volatility_per_bar` |  |

All 11 variables are scale-free or normalized. The same leakage controls applied throughout M1–M3: features used only bars completed by 15:59, the feature frame was constructed before the current day’s official close was joined, every candidate used identical scoring rows without imputation, and scaling was fitted on training rows only.

```text
M1: freeze how to measure
 → M2: freeze what data to use
 → M3: freeze how to represent the data
 → M4: compare models on the same frozen inputs
```

### Suggested narration

“After the Data team delivered validated canonical data, we did not jump directly into creating many features. M1 first established a reproducible baseline and a common measurement system. M2 then asked whether market, sector, or peer data improved the forecast; none of the tested additions passed, so we retained target-stock data only. M3 kept that information fixed and tested feature families one at a time. Momentum and reversal features passed for both stocks, giving the frozen 11-feature input used for model comparison.”

---

## 4. Model Selection & Time-Aware Validation

### Model families

Version 5 compared 13 procedures using the same target, 11 features, and scoring dates:

| Family | Models |
|---|---|
| **Linear** | Ridge |
| **Tree / Boosting** | Decision Tree, Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost |
| **ANN** | ANN1, ANN2, Hurdle Neural Network |
| **Sequence** | Flattened MLP, GRU, TCN |

### ANN experiment required by the course

ANN1 used the following architecture:

```text
11 features → Dense 32 ReLU → Linear output 1
```

ANN1 had 417 trainable parameters, while ANN2 had 929. Training used PyTorch on one CPU thread with AdamW, a 0.001 learning rate, batch size 64, and 300 epochs. Batches remained chronological with no shuffling, and the procedure used the fixed final epoch instead of selecting a checkpoint from validation.

| Stock | B0 RMSE | ANN1 RMSE | Result against B0 |
|---|---:|---:|---:|
| KBANK | 0.493206 | 0.525926 | **6.63% worse** |
| ADVANC | 1.029589 | 1.108278 | **7.64% worse** |

ANN1, ANN2, and the sequence models did not beat B0. Each fold contained only several hundred training rows, while the closing signal was weak. Higher-capacity models were more likely to learn noise that failed to generalize to later periods.

### From broad comparison to bounded tuning

M4 required a candidate to beat B0 on pooled RMSE, win at least three of four folds, avoid degradation above 5% in any fold, and limit MAE degradation to 1%. No procedure passed every gate. Candidates that improved RMSE still lost too much MAE on zero-move days.

M5 therefore used an owner-approved bounded exception that admitted only Ridge and Extra Trees:

| Procedure | Search space |
|---|---|
| Ridge | `alpha` = 0.001, 0.01, 0.1, 1, 10, 100, 1000 |
| Extra Trees | `min_samples_leaf` = 5, 20, 60 combined with fixed depth and `max_features` choices |
| Shrinkage | `lambda` = 0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00 |

Inner chronological folds selected the settings without outer labels. M5 Ridge beat B0 in all four outer folds for both stocks. Extra Trees failed the fold-win gate for KBANK and the MAE gate for ADVANC.

### Why Ridge was selected

- L2 regularization suits correlated numerical features.
- The small parameter count uses the available sample more efficiently than the ANN models.
- Ridge with shrinkage beat B0 in all four M5 outer folds for both stocks.
- Training and inference are fast enough to meet the deadline before 16:00.
- Price-space shrinkage used only 10% of the movement predicted by Ridge, limiting MAE harm on zero-move days.

The final procedure used Ridge `alpha = 10` for KBANK and `alpha = 100` for ADVANC. Both stocks used shrinkage `lambda = 0.10`.

### Time-aware validation

```text
4 expanding chronological folds
→ nested tuning inside each training prefix
→ fit the full-development model
→ freeze scaler, coefficients, alpha, and lambda
→ open the final test once
```

| Fold | Training rows | Validation rows |
|---|---:|---:|
| 1 | 378 | 186 |
| 2 | 564 | 185 |
| 3 | 749 | 185 |
| 4 | 934 | 185 |

The scaler, model, and hyperparameter selection use only the training side of each fold. Outer-validation and final-test labels cannot change the prediction procedure.

### Suggested narration

“We compared 13 procedures, including the required ANN models. ANN1 used an 11–32–1 architecture but performed worse than B0 for both stocks. Ridge was more stable and suited the limited sample. We tuned it on inner chronological folds and froze the complete procedure before opening the final test.”

---

## 5. Final Test Results & Interpretation

### Final RMSE

The system froze the target, features, scaler, Ridge coefficients, alpha, and shrinkage before opening the untouched final test from 26 August 2025 through 4 September 2026. The test contained 250 days per stock, and the model was not refitted during this period.

| Stock | B0 RMSE | Final Ridge RMSE | Reduction (THB) | RMSE change | OOS R² |
|---|---:|---:|---:|---:|---:|
| **KBANK** | 0.6892 | **0.6835** | 0.0057 | **−0.83%** | +0.0165 |
| **ADVANC** | 1.2490 | **1.2414** | 0.0076 | **−0.61%** | +0.0121 |

### Main findings

- Final Ridge achieved lower final-test RMSE for both stocks.
- OOS R² was positive, meaning the model reduced total squared error relative to B0.
- The improvement was small, supporting a positive edge rather than a large advantage.

### MAE trade-off

| Stock | B0 MAE | Final Ridge MAE | Interpretation |
|---|---:|---:|---|
| KBANK | 0.5060 | 0.5062 | Slightly worse |
| ADVANC | 0.8880 | 0.8929 | Slightly worse |

The model reduced some larger errors on moving days, improving RMSE. Ridge still made small adjustments on zero-move days that B0 predicted exactly, causing a slight increase in MAE.

### The gain came from moving days

| Stock | Final Ridge RMSE | B0 RMSE | Direction accuracy |
|---|---:|---:|---:|
| KBANK moving days | 0.8464 | 0.8535 | 68.7% |
| ADVANC moving days | 1.5713 | 1.5811 | 59.0% |

When \(C_t \ne L_t\), Ridge achieved lower RMSE for both stocks. This reduction offset the small additional errors on zero-move days under squared loss. MAE weights every day equally, so it shows the zero-move disadvantage more clearly than RMSE.

### Limitations

- The evidence comes from one final window with 250 observations per stock.
- The edge is approximately 0.6–0.8% and may change across market regimes.
- The feed does not include closing-auction bid/ask quotes, order-book depth, or queue imbalance.
- The final window has been opened. Future development requires a new holdout.

### Final conclusion

> The model shows a small but positive out-of-sample edge, not a large or universally stable advantage.

### Suggested narration

“On the final test, Ridge reduced RMSE by 0.83% for KBANK and 0.61% for ADVANC, with positive OOS R² for both stocks. MAE was slightly worse than B0, so the evidence supports a small out-of-sample edge rather than an advantage that will persist in every market regime.”
