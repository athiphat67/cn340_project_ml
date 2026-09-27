# Academic Report: Task 2 Up/Down Classification

## Executive Summary

This report explains Task 2 of the Thai Stock Machine Learning Project. The task is a binary classification problem: at 16:00 on a trading day, the system estimates whether the final SET closing price will be higher than the previous trading day's final closing price. An increase is represented by class 1, called **Up**. A tie or decrease is represented by class 0, called **Down**.

The current v3 experiment studies two Thai stocks, KBANK and ADVANC, and compares three machine-learning algorithms:

1. L2 Logistic Regression, which is the simple linear baseline.
2. HistGradientBoosting, which represents nonlinear tree-based learning.
3. A multilayer perceptron (MLP), which satisfies the project's artificial-neural-network requirement.

The comparison uses local MetaTrader 5 ten-minute OHLCV data. The ten-minute bars are converted to a canonical thirty-minute session grid. Features use only information available before the prediction cutoff: bars from 09:30 through 15:30. The final daily close is taken from the separate canonical 16:00 label bar, which includes the closing-auction observation and is never used as a feature.

The pipeline begins with 15 engineered features. It applies model-specific backward feature elimination, performs 50 Optuna hyperparameter trials, chooses probability thresholds using chronological inner validation, and evaluates the frozen choices with three expanding-window development folds. The final 15% of the history has not been evaluated and remains reserved for a separately approved final test. Therefore, every score in this report is a **development-validation result**, not a final test result.

The development comparison selects a different model for each stock:

| Stock | Selected model | Mean balanced accuracy | Mean accuracy | Mean F1-Up | Selected features |
|---|---|---:|---:|---:|---|
| ADVANC | Logistic Regression | 0.8382 | 0.8304 | 0.8143 | gap, r_open_to_cutoff, vwap_drift |
| KBANK | MLP | 0.8320 | 0.8304 | 0.8179 | 10 features |

This stock-specific result is reasonable. Different securities may have different price dynamics, so one algorithm is not assumed to be best for both.

The strongest limitation concerns absent intraday bars. The resampler does not create or impute bars that are absent from the source. Partial trading days can remain in the data, and the current schema validator does not require all 11 canonical bars. In addition, the single missing label bar observed on 31 March 2021 is temporarily converted to a Down comparison instead of being marked missing explicitly. The row is ultimately removed because its return-based sample weight is missing, and the following comparable row is also removed because its previous close is unavailable. This fragile behavior must be disclosed and should be made explicit in a separately approved data-quality change, followed by complete feature selection, tuning, and evaluation reruns.

## Project Objective and Prediction Contract

For trading day \(d\), let \(L_d\) be the final SET close taken from the canonical 16:00 label bar. The target is

\[
y_d =
\begin{cases}
1 & \text{if } L_d > L_{d-1} \quad \text{(Up)}\\
0 & \text{if } L_d \leq L_{d-1} \quad \text{(Down)}
\end{cases}
\]

The model must produce its estimate at 16:00. Consequently, the final closing price \(L_d\), which becomes known after the cutoff, cannot be part of the input. The feature-building code instead uses the day's bars through 15:30. This separation between the **feature cutoff** and the **label time** is the central protection against time-series data leakage.

The project does not ask, “Will tomorrow's price rise?” It asks, “Given information observed by 16:00 today, will today's final close be above the previous trading day's final close?” This distinction is essential when interpreting both the features and the reported scores.

## 1. Data Preprocessing

### 1.1 Input: Where Is the Data?

#### Original development input

The current v3 comparison reads two local Parquet master files:

- [data_10m/KBANK_10M_20170407_20260828.parquet](data_10m/KBANK_10M_20170407_20260828.parquet)
- [data_10m/ADVANC_10M_20170412_20260828.parquet](data_10m/ADVANC_10M_20170412_20260828.parquet)

The corresponding human-readable CSV files are stored in the same directory. Parquet is used by the pipeline because it preserves data types and timezone information better than CSV.

| Stock | Ten-minute rows | Coverage |
|---|---:|---|
| KBANK | 69,962 | 7 April 2017 to 28 August 2026 |
| ADVANC | 69,861 | 12 April 2017 to 28 August 2026 |

According to [data_10m/README.md](data_10m/README.md), these files were derived from tab-delimited MetaTrader 5 M10 exports. They are local development datasets, not an official SET master feed. Prices are raw and unadjusted. The timezone is assigned as Asia/Bangkok because the source export does not contain timezone metadata.

The principal source columns are:

| Column | Meaning |
|---|---|
| timestamp | Beginning time of the ten-minute bar |
| trade_date | Trading date in Asia/Bangkok |
| symbol | KBANK or ADVANC |
| open | First price in the bar |
| high | Highest price in the bar |
| low | Lowest price in the bar |
| close | Last price in the bar |
| volume | Volume value reported by the MT5 source |

The source also contains provenance fields, including the raw filename, file hash, and record identifier. These fields support traceability but are not model features.

#### Important source limitations

The ten-minute dataset is described as a local contract extension. The project's canonical data documentation had approved daily and thirty-minute intervals, but not this ten-minute source as a production feed. The report therefore treats the data as suitable for model development, not as proof that the same results will transfer directly to official live SET data.

The MT5 volume field also requires caution. It should not automatically be interpreted as official total SET trading volume, and its scale may vary by source period. The models use patterns derived from this field, but the meaning and consistency of volume should be checked before production deployment.

#### Derived thirty-minute input

The code in [v3_arch/build_splits_30m.py](v3_arch/build_splits_30m.py) maps observed ten-minute rows into the following canonical thirty-minute labels:

\[
09{:}30,\ 10{:}00,\ 10{:}30,\ 11{:}00,\ 11{:}30,\ 12{:}00,
14{:}00,\ 14{:}30,\ 15{:}00,\ 15{:}30,\ 16{:}00
\]

The market's lunch interval is skipped. The 16:30 closing-auction source row is folded into the canonical 16:00 bar so that this bar's close represents the final daily close. The generated split files and their manifest are under [v3_arch/data-30m-splits](v3_arch/data-30m-splits).

| Stock | Split | Thirty-minute rows | Trading days | Date range |
|---|---|---:|---:|---|
| KBANK | Train | 17,433 | 1,596 | 7 Apr 2017–31 Oct 2023 |
| KBANK | Validation | 3,761 | 342 | 1 Nov 2023–25 Mar 2025 |
| ADVANC | Train | 17,407 | 1,594 | 12 Apr 2017–1 Nov 2023 |
| ADVANC | Validation | 3,761 | 342 | 2 Nov 2023–26 Mar 2025 |

The derived-file counts, date boundaries, hashes, timezone, and session grid are recorded in [v3_arch/data-30m-splits/split_manifest.json](v3_arch/data-30m-splits/split_manifest.json).

### 1.2 How the Data Was Cleaned, Processed, Normalized, and Checked for Missing Values

#### Stage A: upstream master-data checks

The ten-minute master documentation records the following gates:

- Required fields and types must exist.
- The key formed by symbol, interval, and timestamp must be unique.
- Timestamps must be chronological.
- OHLC prices must be positive.
- High must be at least as large as open, close, and low.
- Low must be at most as small as open, close, and high.
- Volume must be non-negative.
- Rows must fall inside the broad SET session-label window.
- Historical bars must be marked complete.

The documented build reported zero excluded rows for both stocks. This does not prove that every theoretically expected timestamp exists. It means the rows that were present passed the stated gates.

#### Stage B: conversion from ten-minute to thirty-minute bars

For each observed group of ten-minute rows assigned to one thirty-minute bin, the resampler computes:

- open = the first observed open;
- high = the maximum observed high;
- low = the minimum observed low;
- close = the last observed close;
- volume = the sum of observed volume.

Rows during the lunch gap or outside the configured session boundaries are dropped. The data is then sorted chronologically. No random ordering is introduced.

#### Stage C: loading and schema validation

The loader in [v3_arch/load_data.py](v3_arch/load_data.py) converts timestamps and numeric columns to standard representations, then checks:

- timezone-aware timestamps with UTC+07:00 offsets;
- numeric, finite OHLCV values;
- positive prices and non-negative volume;
- valid OHLC relationships;
- only the permitted symbols;
- no duplicate timestamps per symbol;
- no bars outside the canonical grid;
- no more than one 16:00 label bar per day.

If one of these enforced conditions fails, loading stops with a data-contract error rather than silently continuing.

#### How absent time is handled

“Absent time” must be separated into three cases.

##### Case 1: scheduled non-trading time

The lunch break and time outside the SET session are not treated as missing observations. They are intentionally outside the canonical feature grid. The pipeline does not invent rows for these periods.

##### Case 2: an expected source or canonical bar is absent

The pipeline does not forward-fill, interpolate, insert a zero-volume row, or copy the previous price. The resampler groups only rows that actually exist. If no source row is assigned to a thirty-minute bin, that bin is absent from the output.

The present validator allows partial sessions. It checks that observed times belong to the permitted grid, but it does not require every day to contain all 11 bars. Direct inspection of the generated artifacts found:

| Stock | Included days | Partial days | Total absent canonical slots | Days missing 16:00 label |
|---|---:|---:|---:|---:|
| KBANK | 1,938 | 112 | 124 | 1 |
| ADVANC | 1,936 | 115 | 128 | 1 |

Most partial days lack one or more feature-time bars. The daily aggregation still uses whatever permitted pre-cutoff bars are present. Therefore, for example, a day's “open” means the first available feature bar, which may not always be the normally expected first bar. This can make a partial day's feature values less comparable with a complete day's values.

This actual behavior differs from the introductory module description in the loader, which says there are exactly 11 bars per day. The executable validation logic is the authoritative description of current behavior: partial sessions are allowed.

##### Case 3: the 16:00 label bar is absent

Both stocks lack the 16:00 label bar on 31 March 2021. The current target expression compares the missing current close with the previous close. In pandas, that comparison evaluates to False, so the intermediate target is encoded as Down instead of being marked missing explicitly. However, the daily return and its sample weight remain missing, so the complete-case filter ultimately removes this row. Because the missing close also becomes the “previous close” for the next comparable day, that following target is undefined and its row is removed as well. Neither row enters model fitting.

This is a known preprocessing limitation because exclusion currently depends partly on the sample-weight calculation rather than one explicit target-validity rule. The academically safer rule would be to mark any target with a missing current or previous label close as unavailable and exclude it directly. However, making that change could alter the modeling dataset and should be followed by feature selection, hyperparameter optimization, and comparison reruns. This report documents the current results and does not silently rewrite them.

#### Missing values created by feature engineering

Rolling indicators require historical observations. A twenty-day moving statistic cannot be computed reliably on the first few rows of a symbol's history. Most such warm-up values are represented as missing.

There is one special initialization rule: RSI is filled with the neutral value 50 while its gain/loss history is not yet sufficient. This does not amount to general imputation across the dataset.

After all features, targets, and sample weights are built, a row is retained only when:

- all 15 engineered features are present;
- the target is present; and
- the sample weight is present.

This complete-case filter produces:

| Stock | Final modeling rows | Train rows | Development-validation rows | Up-class share |
|---|---:|---:|---:|---:|
| KBANK | 1,904 | 1,562 | 342 | 43.59% |
| ADVANC | 1,909 | 1,567 | 342 | 43.16% |

The final feature matrices contain no missing or infinite values. No mean, median, k-nearest-neighbor, or forward-fill imputer is used.

#### Normalization

Normalization is model-specific rather than universal.

For the MLP and Logistic Regression, each feature is transformed with a QuantileTransformer whose output distribution is normal. In simple terms, the transformer:

1. ranks values using the training data;
2. maps their empirical ranks to quantiles; and
3. maps those quantiles onto an approximately standard normal distribution.

This reduces the influence of extreme scales and highly skewed financial indicators. The transformer is fitted only on the applicable training prefix and then applied unchanged to validation data. Fitting it on validation or test values would reveal future distribution information and create leakage.

HistGradientBoosting receives the engineered numeric values without this quantile transformation because decision trees split feature ranges and do not require features to share one numerical scale.

#### Training sample weights

Normalization changes feature values; sample weighting changes how strongly observations influence learning. They are different operations.

For a training day \(t\), the weight is

\[
w_t = |r_t^{SET}| \exp[-\lambda(T-t)],
\]

where \(r_t^{SET}\) is the absolute daily SET-close return, \(T\) is the most recent date in the current training prefix, and \(\lambda=0.01\). Large-movement and recent observations receive more influence. The time reference is recalculated for each training fold, preventing later validation dates from affecting earlier weights. Weights are used during fitting, but validation metrics remain unweighted.

## 2. Feature Extraction

### 2.1 How Features Were Extracted

Feature construction is implemented in [v3_arch/features.py](v3_arch/features.py). For each symbol and trading day, the pipeline first creates a cutoff-visible daily summary from canonical bars 09:30 through 15:30:

- \(O_d\): first available pre-cutoff open;
- \(H_d\): maximum pre-cutoff high;
- \(Lo_d\): minimum pre-cutoff low;
- \(C_d\): final available pre-cutoff close, normally the 15:30 close;
- \(V_d\): sum of pre-cutoff volume;
- \(VWAP_d\): volume-weighted average of each bar's high-low midpoint.

The implemented VWAP approximation is

\[
VWAP_d =
\frac{\sum_b \left(\frac{H_{d,b}+Lo_{d,b}}{2}\right)V_{d,b}}
{\sum_b V_{d,b}},
\]

where \(b\) runs only over observed pre-cutoff bars.

The separate final-close series \(L_d\) is extracted from the canonical 16:00 label bar. It is used to create the target and sample weight, not the feature matrix.

#### The 15 original features

| Group | Feature | Implemented idea | Information used |
|---|---|---|---|
| Momentum | r1 | \(C_{d-1}/C_{d-2}-1\) | One-day return observed one trading day earlier |
| Momentum | r2 | \(C_{d-2}/C_{d-3}-1\) | One-day return observed two trading days earlier |
| Momentum | r5 | \(C_{d-5}/C_{d-6}-1\) | One-day return observed five trading days earlier |
| Momentum | r20 | \(C_{d-20}/C_{d-21}-1\) | One-day return observed twenty trading days earlier |
| Momentum | mom_diff_1_5 | \(r1-r5\) | Difference between recent and older lagged momentum |
| Trend | dist_sma20 | \(C_{d-1}/SMA20_{d-1}-1\) | Previous cutoff close relative to its 20-day mean |
| Oscillator | rsi14 | Wilder's 14-day RSI, shifted one day | Previous momentum balance on a 0–100 scale |
| Volatility | rv5 | Five-day standard deviation of cutoff-close returns, shifted one day | Recent realized volatility |
| Volume | vol_z20 | Previous day's volume minus 20-day mean, divided by 20-day standard deviation | Whether volume was unusually high or low |
| Volume | vol_trend5 | Previous 5-day mean log-volume minus previous 20-day mean log-volume | Short-versus-long volume trend |
| Gap | gap | \(O_d/C_{d-1}-1\) | Current opening move relative to the previous day's pre-cutoff close |
| Gap | gap_atr | \(gap/ATR\%_{d-1}\) | Gap size relative to recent true-range volatility |
| Gap | gap_rv_ratio | \(gap/(rv5+\epsilon)\) | Gap size relative to recent return volatility |
| Intraday | r_open_to_cutoff | \(C_d/O_d-1\) | Current day's observed movement from open to cutoff |
| Intraday | vwap_drift | \(C_d/VWAP_d-1\) | Cutoff close above or below the day's pre-cutoff VWAP |

Here, \(\epsilon=10^{-8}\) prevents division by zero. All rolling calculations move backward in time, and statistics that must represent prior-day information are shifted by one trading row.

A subtle but important point is that r5 and r20 are implemented as lagged one-day returns, not five-day and twenty-day cumulative returns. Their names indicate the lag at which the one-day return is observed.

### 2.2 Were Raw Values Used, or Were They Transformed into Features?

The models do not directly receive raw timestamp, open, high, low, close, and volume columns. Those columns are intermediate ingredients.

The transformation path is:

\[
\text{10-minute OHLCV}
\rightarrow \text{30-minute OHLCV}
\rightarrow \text{daily pre-cutoff summary}
\rightarrow \text{15 engineered indicators}
\rightarrow \text{model-specific selected subset}.
\]

This transformation has three benefits:

1. **Comparability:** Returns and ratios are easier to compare across time than absolute stock prices.
2. **Domain meaning:** Momentum, volatility, gaps, volume behavior, and intraday direction represent interpretable market behavior.
3. **Timing safety:** Each feature has a defined information boundary, which is easier to audit than an unrestricted raw sequence.

The design also loses information. Reducing intraday bars to daily summaries removes detailed within-day order and microstructure patterns. The pipeline accepts this trade-off to obtain a compact, explainable feature set.

### 2.3 Backward Feature Elimination: How and Why Features Were Selected

Backward elimination starts with all 15 features and repeatedly removes the least useful feature until only three remain. At every subset size, the actual candidate model is freshly fitted and scored on chronological inner-validation data using balanced accuracy at a fixed threshold of 0.5.

The procedure is:

1. Fit a ranking model on the training portion only.
2. Rank current features from least to most important.
3. Fit and validate the actual candidate using the complete current subset.
4. Record its validation balanced accuracy at threshold 0.5.
5. Remove the lowest-ranked feature.
6. Repeat until three features remain.
7. Select the best-scoring subset seen anywhere in the path; if scores are exactly tied, prefer the smaller subset.

Ranking is model-specific:

- MLP uses absolute coefficients from a quantile-scaled Logistic Regression proxy.
- Logistic Regression uses its own absolute coefficient magnitudes.
- HistGradientBoosting uses repeated permutation importance on training data.

The proxy makes MLP ranking cheaper than retraining many neural networks merely to estimate importance. However, the MLP itself still judges each proposed subset. Tree permutation importance is used for HistGradientBoosting because nonlinear tree relationships are not represented well by linear coefficients.

#### Selected subsets

| Stock | Model | Full-set score | Selected score | Features retained |
|---|---|---:|---:|---|
| ADVANC | MLP | 0.8198 | 0.8409 | gap, r_open_to_cutoff, vwap_drift |
| ADVANC | Logistic Regression | 0.7070 | 0.7657 | gap, r_open_to_cutoff, vwap_drift |
| ADVANC | HistGradientBoosting | 0.8002 | 0.8128 | r1, rv5, gap, gap_atr, r_open_to_cutoff |
| KBANK | MLP | 0.8519 | 0.8817 | r1, r2, r20, mom_diff_1_5, rsi14, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK | Logistic Regression | 0.8017 | 0.8325 | gap_rv_ratio, r_open_to_cutoff, vwap_drift |
| KBANK | HistGradientBoosting | 0.8480 | 0.8519 | r2, r5, r20, mom_diff_1_5, rsi14, rv5, vol_z20, vol_trend5, gap, gap_atr, gap_rv_ratio, r_open_to_cutoff, vwap_drift |

These are feature-selection scores from the initial inner split, not the later outer-fold performance estimates.

A removed feature should not be described as “useless.” It means only that, under this stock, model, training period, base configuration, ranking path, and validation criterion, a smaller subset performed as well as or better. Correlated features can substitute for each other, and a feature removed for one model can remain valuable to another. Complete elimination traces are stored in the six machine-readable comparison records listed in the evidence appendix.

## 3. Model Selection

### 3.1 Why These Models Were Selected

The three candidates represent increasing flexibility and different assumptions.

#### Logistic Regression: interpretable linear baseline

Logistic Regression calculates a linear score

\[
z = \beta_0 + \beta_1x_1 + \cdots + \beta_px_p
\]

and converts it to an Up probability with the sigmoid function

\[
\sigma(z)=\frac{1}{1+e^{-z}}.
\]

It is a valuable baseline because it is fast, stable on modest datasets, and easy to interpret. If a complex model cannot reliably outperform it, the extra complexity may not be justified.

#### HistGradientBoosting: nonlinear tree model

HistGradientBoosting first bins continuous feature values into intervals. It then builds a sequence of decision trees. Each new tree tries to correct errors made by the current ensemble by following the gradient of binary log loss.

This model can learn conditions such as, “A positive opening gap matters only when volatility is low and the current intraday return is already positive.” Logistic Regression cannot naturally express this interaction without manually created interaction terms.

Histogram binning makes training efficient, while maximum depth, number of leaves, minimum samples per leaf, learning rate, and L2 regularization limit overfitting.

#### MLP: artificial neural network

The MLP is a feed-forward neural network. It learns nonlinear combinations of all selected features jointly. The exact structure is:

\[
\text{Input}
\rightarrow \text{Dense}(128)
\rightarrow \text{ReLU}
\rightarrow \text{Dropout}
\rightarrow \text{Dense}(64)
\rightarrow \text{ReLU}
\rightarrow \text{Dense}(1).
\]

There are three trainable Dense layers and two hidden layers. “Three-layer neural network” can be ambiguous, so this report always states both counts.

| Layer | ADVANC shape | KBANK shape | Purpose |
|---|---|---|---|
| Input | 3 features | 10 features | Receives the selected normalized feature vector |
| Dense hidden 1 | 3 → 128 | 10 → 128 | Learns 128 weighted combinations |
| ReLU | 128 | 128 | Introduces nonlinearity |
| Dropout | 25.42% | 24.20% | Randomly masks part of hidden representation during training |
| Dense hidden 2 | 128 → 64 | 128 → 64 | Compresses the representation into 64 learned signals |
| ReLU | 64 | 64 | Adds a second nonlinear transformation |
| Dense output | 64 → 1 | 64 → 1 | Produces one raw logit |
| Sigmoid at prediction | 1 probability | 1 probability | Converts the logit to \(P(Up)\) |

The Rectified Linear Unit is

\[
ReLU(a)=\max(0,a).
\]

Negative inputs become zero and positive inputs remain unchanged. Without an activation such as ReLU, stacking Dense layers would collapse into one linear transformation, so the network could not learn useful nonlinear boundaries.

Dropout is active only during training. For each training pass, it randomly sets a proportion of the first hidden layer's values to zero. This discourages the network from depending too heavily on one pathway. It is disabled during prediction.

The last Dense layer has no explicit ReLU, sigmoid, or softmax inside the network. It outputs a raw logit. The loss implementation uses logits directly for numerical stability, and sigmoid is applied when a probability is required. Softmax is unnecessary because this binary task uses one output probability rather than two independent output nodes.

#### Node and parameter counts

A Dense layer with \(m\) inputs and \(n\) outputs has \(mn\) weights and \(n\) bias values.

For ADVANC:

\[
(3\times128+128)+(128\times64+64)+(64\times1+1)=8{,}833.
\]

For KBANK:

\[
(10\times128+128)+(128\times64+64)+(64\times1+1)=9{,}729.
\]

ReLU and dropout have no trainable parameters. Thus the tuned ADVANC MLP has 8,833 trainable parameters, and the tuned KBANK MLP has 9,729.

#### Probability ensembles

MLP and HistGradientBoosting each train three members with seeds 42, 43, and 44. Their Up probabilities are averaged:

\[
\hat p=\frac{\hat p_{42}+\hat p_{43}+\hat p_{44}}{3}.
\]

This reduces sensitivity to one random initialization or randomized model fit. Logistic Regression uses one fitted model because, under its fixed solver and data, repeating seeds adds little diversity.

### 3.2 How Train, Validation, Test, and Expanding Folds Were Split

#### Master chronological division

Random k-fold cross-validation is inappropriate here. If future rows are randomly placed in training while older rows are in validation, the experiment no longer represents real prediction.

Each symbol's trading days are sorted and divided chronologically:

\[
\underbrace{\text{first 70\%}}_{\text{base train}}
\rightarrow
\underbrace{\text{next 15\%}}_{\text{development validation}}
\rightarrow
\underbrace{\text{final 15\%}}_{\text{reserved final test}}.
\]

The split builder currently writes only the first 85%. The reserved final portion is deliberately omitted from the model-comparison inputs.

| Stock | Base train | Development validation | Reserved and not evaluated |
|---|---|---|---|
| KBANK | 1,596 raw trading days | 342 raw trading days | 342 days, 26 Mar 2025–28 Aug 2026 |
| ADVANC | 1,594 raw trading days | 342 raw trading days | 341 days, 27 Mar 2025–28 Aug 2026 |

Rolling-feature warm-up and unavailable-row filtering reduce the base modeling rows to 1,562 for KBANK and 1,567 for ADVANC. Each stock retains 342 development-validation modeling rows.

#### Three expanding outer folds

The 342-row development-validation period is divided into three consecutive blocks of 114 rows. Training grows after each fold:

\[
\begin{aligned}
\text{Fold 1: } & T_0 \rightarrow V_1\\
\text{Fold 2: } & (T_0+V_1) \rightarrow V_2\\
\text{Fold 3: } & (T_0+V_1+V_2) \rightarrow V_3.
\end{aligned}
\]

The arrow means “fit on the left, evaluate on the later block on the right.” No future validation block enters an earlier fold's training data.

| Stock | Fold | Training dates and rows | Validation dates and rows |
|---|---:|---|---|
| KBANK | 1 | 12 May 2017–31 Oct 2023, 1,562 | 1 Nov 2023–19 Apr 2024, 114 |
| KBANK | 2 | 12 May 2017–19 Apr 2024, 1,676 | 22 Apr 2024–7 Oct 2024, 114 |
| KBANK | 3 | 12 May 2017–7 Oct 2024, 1,790 | 8 Oct 2024–25 Mar 2025, 114 |
| ADVANC | 1 | 17 May 2017–1 Nov 2023, 1,567 | 2 Nov 2023–22 Apr 2024, 114 |
| ADVANC | 2 | 17 May 2017–22 Apr 2024, 1,681 | 23 Apr 2024–8 Oct 2024, 114 |
| ADVANC | 3 | 17 May 2017–8 Oct 2024, 1,795 | 9 Oct 2024–26 Mar 2025, 114 |

#### Inner validation

Each outer training prefix is divided again. Its latest 15% becomes an inner chronological validation tail. This inner tail selects the decision threshold and, for the MLP, the epoch count used for full-prefix refitting. The outer 114-row block remains untouched until scoring.

Feature selection and the 50-trial Optuna search are first performed inside the original 70% base-training period. Their selected feature subset and hyperparameters are then frozen for the three outer-fold comparison. This organization separates model decisions from the outer generalization estimate.

#### Final development refit

After comparison, the selected specification is refitted on the complete available 85% development history. A final inner tail selects the stored decision threshold and MLP epoch count; the model is then trained on all development rows. This creates a development bundle for future use, but it does not produce a final-test score.

## 4. Metrics

### 4.1 How Classification Performance Was Measured

Let:

- TP = an Up day predicted as Up;
- TN = a Down day predicted as Down;
- FP = a Down day incorrectly predicted as Up;
- FN = an Up day incorrectly predicted as Down.

These four counts form the confusion matrix:

| | Predicted Down | Predicted Up |
|---|---:|---:|
| Actual Down | TN | FP |
| Actual Up | FN | TP |

#### Accuracy

\[
Accuracy=\frac{TP+TN}{TP+TN+FP+FN}.
\]

Accuracy is the proportion of all predictions that are correct. It is intuitive, but it can hide poor performance on a minority class.

#### Balanced accuracy

\[
Balanced\ Accuracy=
\frac{1}{2}
\left(
\frac{TP}{TP+FN}
+
\frac{TN}{TN+FP}
\right).
\]

The first fraction is Up recall, and the second is Down recall. Balanced accuracy gives both classes equal importance. This matters because Up days form only about 43% of the modeling rows. It is the primary feature-selection, hyperparameter, threshold, and model-ranking metric.

A balanced accuracy of 0.5 is approximately chance performance for a binary problem. A value above 0.5 indicates that the model recognizes both classes better than a constant-class rule.

#### F1 score for Up

Up precision and recall are

\[
Precision_{Up}=\frac{TP}{TP+FP},
\qquad
Recall_{Up}=\frac{TP}{TP+FN}.
\]

Their harmonic mean is

\[
F1_{Up}=
\frac{2\cdot Precision_{Up}\cdot Recall_{Up}}
{Precision_{Up}+Recall_{Up}}.
\]

F1-Up emphasizes the quality of Up predictions. It becomes low if the model misses many Up days or generates many false Up alarms.

#### Decision threshold

Each model outputs \(P(Up)\). The predicted class is

\[
\hat y =
\begin{cases}
1 & \text{if } P(Up)\geq \tau\\
0 & \text{otherwise},
\end{cases}
\]

where \(\tau\) is the probability threshold.

Feature selection and Optuna tuning use the fixed threshold 0.5 so that candidate comparisons are consistent. Later, the inner validation split searches thresholds from 0.30 to 0.70 in steps of 0.02. It first maximizes balanced accuracy and uses accuracy as the tie-breaker. An outer validation block never chooses its own threshold.

#### Development comparison

| Stock | Rank | Model | Mean balanced accuracy | Standard deviation | Mean accuracy | Mean F1-Up |
|---|---:|---|---:|---:|---:|---:|
| ADVANC | 1 | Logistic Regression | 0.8382 | 0.0276 | 0.8304 | 0.8143 |
| ADVANC | 2 | MLP | 0.8232 | 0.0091 | 0.8129 | 0.7984 |
| ADVANC | 3 | HistGradientBoosting | 0.7947 | 0.0464 | 0.7807 | 0.7801 |
| KBANK | 1 | MLP | 0.8320 | 0.0464 | 0.8304 | 0.8179 |
| KBANK | 2 | HistGradientBoosting | 0.8270 | 0.0231 | 0.8216 | 0.8173 |
| KBANK | 3 | Logistic Regression | 0.6203 | 0.0937 | 0.5965 | 0.6863 |

Logistic Regression wins for ADVANC because it has the highest mean balanced accuracy, 0.8382. MLP wins for KBANK with 0.8320. HistGradientBoosting is close to the KBANK MLP, but its mean is lower by approximately 0.005.

Standard deviation measures fold-to-fold variability. The KBANK MLP has stronger variation than KBANK HistGradientBoosting. Therefore, the winner should not be interpreted as guaranteed superiority under every market condition.

#### Leakage controls and ablations

The project runs tests beyond ordinary metrics:

- **Structural cutoff audit:** changing post-cutoff values must not change features, while it should change the target control.
- **Shuffled target:** randomly reordered labels should reduce performance toward chance.
- **Future-day target:** deliberately misaligned future labels should reduce performance toward chance.
- **Prior-day target:** checks whether lagged features make earlier direction unusually easy to reconstruct.
- **Without r_open_to_cutoff:** measures dependence on the current day's open-to-cutoff movement.
- **Without both intraday features:** removes r_open_to_cutoff and vwap_drift.

Shuffled and future-day controls are near chance for all candidates. This supports the absence of direct future-label leakage. Removing same-day intraday features reduces balanced accuracy materially, showing that the main results depend heavily on movement genuinely observed before 16:00.

Some prior-day controls remain strong, especially for models that selected r1. This is expected to some degree because r1 is closely related to the preceding day's direction. It is reported as a diagnostic limitation rather than evidence that future information was used. Structural mutation tests and the future-day control are the more direct future-access checks.

## 5. Hyperparameters and Loss Functions

### 5.1 How Hyperparameters Were Selected

A model parameter is learned from data, such as a Logistic Regression coefficient or a neural-network weight. A **hyperparameter** is chosen outside the ordinary fitting process, such as learning rate, hidden-layer width, or tree depth.

The pipeline uses Optuna's seeded Tree-structured Parzen Estimator sampler. For each stock-model pair, Optuna runs 50 trials. Every trial:

1. proposes a hyperparameter combination;
2. trains on the chronological inner-training data;
3. predicts the later inner-validation data;
4. converts probability to class at threshold 0.5; and
5. returns balanced accuracy for optimization.

The seed is 42, which makes the search sampling reproducible. The held-out outer folds and reserved final test do not select hyperparameters.

#### Search spaces

| Model | Hyperparameter | Search space |
|---|---|---|
| MLP | learning rate | \(10^{-4}\) to \(5\times10^{-3}\), logarithmic |
| MLP | weight decay | \(10^{-6}\) to \(10^{-2}\), logarithmic |
| MLP | dropout | 0.10 to 0.50 |
| MLP | first hidden units | 32, 64, or 128 |
| MLP | batch size | 32, 64, or 128 |
| Logistic Regression | C | \(10^{-3}\) to \(10^2\), logarithmic |
| Logistic Regression | class weighting | none or balanced |
| HistGradientBoosting | learning rate | 0.02 to 0.20, logarithmic |
| HistGradientBoosting | boosting iterations | 100 to 400 |
| HistGradientBoosting | maximum leaf nodes | 7 to 63 |
| HistGradientBoosting | maximum depth | unlimited, 3, 5, or 7 |
| HistGradientBoosting | minimum samples per leaf | 10 to 50 |
| HistGradientBoosting | L2 regularization | \(10^{-6}\) to 10, logarithmic |

For the MLP, maximum epochs 200, early-stopping patience 20, focal-loss gamma 2, and the cosine scheduler configuration are fixed. HistGradientBoosting keeps maximum feature sampling at 0.9.

#### Selected configurations for all six experiments

| Stock and model | Selected hyperparameters | Stored development threshold |
|---|---|---:|
| ADVANC MLP | lr 0.00227685; weight decay 0.000684135; batch 32; dropout 0.2542; hidden 128 | 0.70 |
| KBANK MLP | lr 0.00146241; weight decay 0.0000243614; batch 64; dropout 0.2420; hidden 128 | 0.56 |
| ADVANC Logistic Regression | C 70.2186; no class weighting; max iterations 2,000 | 0.70 |
| KBANK Logistic Regression | C 0.390882; no class weighting; max iterations 2,000 | 0.46 |
| ADVANC HistGradientBoosting | lr 0.108498; 363 iterations; 50 leaves; unlimited depth; min leaf 17; L2 0.0492276; max features 0.9 | 0.46 |
| KBANK HistGradientBoosting | lr 0.129385; 238 iterations; 24 leaves; depth 7; min leaf 32; L2 0.000001191; max features 0.9 | 0.70 |

The stored thresholds belong to the final development bundles. Individual outer folds used thresholds selected from their own training-prefix inner validations, as shown in [v3_arch/reports/comparison_expanding.md](v3_arch/reports/comparison_expanding.md).

#### MLP optimizer, scheduler, and stopping rule

The neural network uses AdamW. Adam adapts the update size separately for each parameter using running estimates of gradient direction and magnitude. AdamW applies weight decay separately from the adaptive gradient update, encouraging smaller weights and reducing overfitting.

The learning rate follows cosine annealing with warm restarts:

- first restart period \(T_0=10\);
- later periods multiply by \(T_{mult}=2\);
- minimum learning rate \(0\).

Training may run for at most 200 epochs. After each epoch, unweighted inner-validation focal loss is calculated. If it does not improve for 20 consecutive epochs, training stops and restores the best epoch's parameters. For a full outer-fold refit, a fresh MLP is trained on the entire outer training prefix for the epoch count previously chosen by inner validation.

### 5.2 How Loss Functions Were Used

Metrics judge a completed model; a loss function supplies the numerical signal used to fit it. Lower loss means the model's probabilities better match the labels, subject to model-specific regularization.

#### MLP: weighted binary focal loss

For target \(y_i\), logit \(z_i\), and probability \(p_i=\sigma(z_i)\), binary cross-entropy is

\[
BCE_i=-[y_i\log(p_i)+(1-y_i)\log(1-p_i)].
\]

Define the probability assigned to the true class as

\[
p_{t,i}=
\begin{cases}
p_i & \text{if } y_i=1\\
1-p_i & \text{if } y_i=0.
\end{cases}
\]

The implemented focal loss is

\[
\mathcal{L}_{MLP}
=
\frac{1}{N}\sum_{i=1}^{N}
w_i(1-p_{t,i})^\gamma BCE_i,
\qquad \gamma=2.
\]

The factor \((1-p_t)^2\) reduces the contribution of easy examples and retains more influence for difficult mistakes.

For example:

- If the correct-class probability is 0.90, the focal factor is \((1-0.90)^2=0.01\).
- If the correct-class probability is 0.20, the focal factor is \((1-0.20)^2=0.64\).

Before applying the sample weight, the difficult example receives 64 times the focal multiplier of the easy example. This helps the network focus on observations it currently classifies poorly.

The additional sample weight \(w_i\) emphasizes recent days with large absolute returns. A zero-return tie receives zero training weight under the present formula even though it is labeled Down. This is another reason to distinguish the label definition from the training emphasis.

The loss operates directly on logits through a numerically stable binary-cross-entropy-with-logits calculation. Sigmoid is computed internally when the focal factor is formed. The optimizer differentiates this loss and moves every neural-network weight in the direction that reduces it.

#### Logistic Regression: weighted log loss plus L2 regularization

Logistic Regression minimizes binary log loss with an L2 penalty:

\[
\mathcal{L}_{LR}
=
\sum_i w_i BCE_i
+
\lambda_{L2}\sum_{j=1}^{p}\beta_j^2.
\]

The first part rewards probabilities that agree with the observed classes. The second discourages excessively large coefficients. In scikit-learn, C is the inverse regularization-strength control: a large C means weaker regularization, while a small C means stronger regularization.

The selected ADVANC value, C = 70.2186, permits a relatively flexible linear boundary. The selected KBANK value, C = 0.3909, applies stronger shrinkage. Both searches selected no additional class weighting; the time-and-return sample weights still apply.

#### HistGradientBoosting: weighted binary log loss

HistGradientBoosting also minimizes binary log loss. Instead of adjusting one coefficient vector, it adds decision trees sequentially. Each tree approximates a step that reduces the current loss:

\[
F_m(x)=F_{m-1}(x)+\eta h_m(x),
\]

where \(h_m\) is the new tree and \(\eta\) is the learning rate.

Sample weights determine how strongly rows contribute. L2 regularization discourages extreme leaf values. A small learning rate makes each tree's correction more conservative and usually requires more boosting iterations.

The model disables its own automatic early stopping because the comparison workflow controls the chronological validation protocol externally. This avoids allowing a library-generated internal random validation partition to violate the time ordering.

## Limitations and Threats to Validity

1. **No final-test result:** The final 15% is untouched. The reported winner can change after one-shot final evaluation.
2. **Local data source:** MT5 files are not an official production SET feed, and source-timezone metadata was absent.
3. **Raw, unadjusted prices:** Corporate actions may create discontinuities unless handled elsewhere.
4. **Volume interpretation:** MT5 volume may not equal official SET total volume and may have period-dependent scale.
5. **Partial trading days:** Missing canonical feature bars are not imputed or universally rejected; daily aggregates may use incomplete sessions.
6. **Missing-label behavior:** The 31 March 2021 comparison temporarily produces Down, but the row is removed because its sample weight is missing; the following comparable row is also removed. Exclusion should be enforced through an explicit target-validity rule rather than this indirect interaction.
7. **Development reuse:** Feature selection and hyperparameter tuning make repeated use of the base development period. Outer expanding folds reduce optimism but do not replace a final untouched test.
8. **Same-day dependence:** Much of the predictive score comes from price movement already observed by 16:00. This is valid under the task's cutoff, but the result should not be interpreted as a morning or previous-day forecast.
9. **Market change:** Financial relationships are non-stationary. Historical performance may not continue under future regimes.
10. **No profitability claim:** Classification accuracy does not include transaction costs, bid-ask spreads, market impact, position sizing, or risk-adjusted returns.

## Conclusion

Task 2 is a carefully timed binary-classification experiment rather than a generic random-split prediction exercise. Ten-minute MT5 bars are resampled into thirty-minute session bars, summarized using only pre-16:00 observations, and transformed into 15 interpretable momentum, trend, volatility, volume, gap, and intraday features. Backward elimination then chooses a stock-and-model-specific subset.

Three complementary models are compared. Logistic Regression provides a strong and interpretable baseline, HistGradientBoosting learns nonlinear rules and interactions, and the two-hidden-layer MLP learns nonlinear distributed representations with ReLU activations and focal-loss training. Fifty-trial Optuna searches and chronological inner validation choose hyperparameters without consulting the outer evaluation blocks.

Across three expanding development folds, ADVANC is best modeled by Logistic Regression with mean balanced accuracy 0.8382, while KBANK is best modeled by the MLP with 0.8320. These are promising development results, but they are not final test scores. Correct handling of incomplete sessions and missing label bars should be resolved and the experiments rerun before final testing.

## Beginner Glossary

**Activation function:** A mathematical operation applied inside a neural network. ReLU gives hidden layers nonlinear learning ability.

**Backward feature elimination:** A selection method that begins with all features and removes the least useful one at each step.

**Balanced accuracy:** The average of Up recall and Down recall. It is less misleading than ordinary accuracy when classes are unequal.

**Cutoff:** The latest time from which model inputs may be used. Here it is 16:00, with feature bars ending at 15:30.

**Development validation:** Data later than training data that estimates performance and supports model development, but is not the final test.

**Dense layer:** A neural-network layer in which every input connects to every output node.

**Dropout:** A training regularizer that temporarily masks random hidden values.

**Epoch:** One complete training pass through the training observations.

**Feature:** A numeric input presented to a model, such as opening gap or recent volatility.

**Fold:** One train-and-validation arrangement used during cross-validation.

**Hyperparameter:** A setting chosen around model fitting, such as learning rate, tree depth, or hidden-layer width.

**Label or target:** The correct answer the model is trained to predict; here, Up or Down.

**Logit:** An unrestricted real-valued model output that sigmoid converts into a probability.

**Loss function:** The differentiable error signal minimized while fitting a model.

**Model parameter:** A value learned directly during fitting, such as a regression coefficient or neural-network weight.

**Quantile normalization:** A rank-based transformation that maps feature distributions to a common target distribution.

**ReLU:** The function \(max(0,x)\), used after each MLP hidden Dense layer.

**Sigmoid:** A function that maps a logit to a probability between zero and one.

**Test set:** The final untouched data used once for reporting generalization after all choices are frozen.

## Repository Evidence

The report is grounded in the following project artifacts:

- Project goals and evaluation rules: [repository README](../../README.md)
- Task 2 overview: [Task 2 README](README.md)
- Ten-minute data provenance and cleaning policy: [data_10m/README.md](data_10m/README.md)
- Comparison configuration: [v3_arch/config_task2_comparison.yaml](v3_arch/config_task2_comparison.yaml)
- Resampling and split construction: [v3_arch/build_splits_30m.py](v3_arch/build_splits_30m.py)
- Thirty-minute manifest: [v3_arch/data-30m-splits/split_manifest.json](v3_arch/data-30m-splits/split_manifest.json)
- Schema validation: [v3_arch/load_data.py](v3_arch/load_data.py)
- Dataset assembly and cutoff checks: [v3_arch/dataset.py](v3_arch/dataset.py)
- Feature formulas: [v3_arch/features.py](v3_arch/features.py)
- Target definition: [v3_arch/target.py](v3_arch/target.py)
- Expanding comparison and Optuna workflow: [v3_arch/comparison.py](v3_arch/comparison.py)
- Metrics and threshold selection: [v3_arch/evaluate.py](v3_arch/evaluate.py)
- MLP structure: [v3_arch/models/torch_mlp.py](v3_arch/models/torch_mlp.py)
- MLP loss and training: [v3_arch/models/torch_training.py](v3_arch/models/torch_training.py)
- Logistic Regression adapter: [logreg_arch/model.py](logreg_arch/model.py)
- HistGradientBoosting adapter: [histgb_arch/model.py](histgb_arch/model.py)
- Combined results: [v3_arch/reports/comparison_expanding.md](v3_arch/reports/comparison_expanding.md)
- ADVANC MLP record: [v3_arch/reports/comparison_ADVANC_mlp.json](v3_arch/reports/comparison_ADVANC_mlp.json)
- KBANK MLP record: [v3_arch/reports/comparison_KBANK_mlp.json](v3_arch/reports/comparison_KBANK_mlp.json)
- ADVANC Logistic Regression record: [logreg_arch/reports/comparison_ADVANC_logreg.json](logreg_arch/reports/comparison_ADVANC_logreg.json)
- KBANK Logistic Regression record: [logreg_arch/reports/comparison_KBANK_logreg.json](logreg_arch/reports/comparison_KBANK_logreg.json)
- ADVANC HistGradientBoosting record: [histgb_arch/reports/comparison_ADVANC_histgb.json](histgb_arch/reports/comparison_ADVANC_histgb.json)
- KBANK HistGradientBoosting record: [histgb_arch/reports/comparison_KBANK_histgb.json](histgb_arch/reports/comparison_KBANK_histgb.json)
- Structural leakage audit for ADVANC: [v3_arch/reports/leakage_audit_ADVANC.md](v3_arch/reports/leakage_audit_ADVANC.md)
- Structural leakage audit for KBANK: [v3_arch/reports/leakage_audit_KBANK.md](v3_arch/reports/leakage_audit_KBANK.md)

## Appendix A: Next-Trading-Session Variant

The separate implementation in `next_day_arch` predicts whether the next
trading session's official final close will be strictly greater than the current
session's official final close. It preserves the chronological 70%/15%/15%
train/validation/test protocol and assigns rows by outcome date. Inputs are
available at 16:00: intraday bars stop at 15:30, and official-close features use
closes only through the previous session.

The revised feature family adds 20- to 60-session trend, direction-frequency,
and volatility measures. Peer features use the other configured stock's lagged
official-close history on the same prediction date. A structural mutation audit
confirmed that changing either stock's post-cutoff close cannot alter the
current feature row and becomes visible only on the following session.

All feature selection, hyperparameter tuning, threshold calibration, and model
selection use only the first 85% development period. Eight purged expanding
windows begin with 55% of development and evaluate the remaining observations
in disjoint chronological blocks. Logistic Regression searches Standard and
Quantile scaling and six values of C, then performs exhaustive one-feature-at-a-
time backward elimination. Specifications are ranked first by their worst
window, then mean, stability, ROC AUC, and smaller feature count. The decision
threshold is the median training score from the same fitted model, avoiding the
previous transfer of a threshold between different refits.

The original sample-weight formula and weighted logistic loss remain unchanged:

\[
w_i=|r_{i,next}|\exp[-0.01(T-t_i)].
\]

Logistic Regression is the development-selected winner for both stocks.

| Symbol | Retained features | C | Worst development BA | Mean development BA | Mean AUC | Historical-test BA |
|---|---|---:|---:|---:|---:|---:|
| KBANK | `off_upfrac60`, `off_dist_ema40`, `off_dist_sma60`, `off_std20` | 1 | 0.5058 | 0.5479 | 0.5595 | 0.5392 |
| ADVANC | `off_mean20`, `off_std20`, `peer_off_upfrac60`, `peer_off_dist_sma60` | 100 | 0.5324 | 0.5482 | 0.5733 | 0.4929 |

The final 15% does not participate in selection. It was nevertheless exposed by
earlier experiments, so its present scores are descriptive rather than a
pristine estimate. KBANK exceeds the 0.50 baseline in every development window
and on that descriptive test, qualifying it only as a paper-trading candidate.
ADVANC is development-consistent but fails to beat the test baseline and is
therefore assigned `no_trade`. The stronger ADVANC HistGradientBoosting test
score cannot replace Logistic Regression because its development windows are
inconsistent and test-based reselection would violate the protocol.

Neither model is authorized for automatic live orders. Genuinely unseen forward
observations plus transaction-cost, spread, slippage, position-sizing, and risk
testing remain necessary. The latest generated row is dated 28 August 2026 and
is historical rather than a current recommendation.

Supporting evidence is in
[next_day_arch/reports/comparison_expanding.md](next_day_arch/reports/comparison_expanding.md),
with feature formulas in [next_day_arch/features.py](next_day_arch/features.py)
and the selection workflow in
[next_day_arch/comparison.py](next_day_arch/comparison.py).
