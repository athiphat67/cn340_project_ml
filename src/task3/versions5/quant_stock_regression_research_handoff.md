# Quant Stock Regression Research Handoff
## Research Design, Experiment Workflow, and AI-Assisted Implementation Guide

**Purpose:** เอกสารนี้เป็น handoff หลักสำหรับการออกแบบและดำเนินงานวิจัย Machine Learning Regression เพื่อทำนายหุ้น โดยเน้นโจทย์ **ใช้ข้อมูลที่มีอยู่ก่อนเวลาตัดสินใจ (cutoff) เพื่อทำนายผลในอนาคต เช่น ราคาปิดวันเดียวกัน** เอกสารนี้สรุป methodology ที่ควรใช้เป็นค่าเริ่มต้น, วิธีทดลอง Target / Data / Feature / Model อย่างควบคุม, วิธีแบ่งข้อมูล, metrics, baseline, ablation, robustness, final test และ Human-in-the-loop workflow สำหรับใช้ AI ช่วย implement โดยไม่ให้ AI เป็นผู้กำหนดกติกาหลังเห็นผล

> **Core principle:**<br>
> `Research question → pre-declared experiment → AI implementation → validation result → human review → promote / park / reject → next experiment → freeze → final test`

---

## 0. Reference Map และคำย่อที่ใช้ในเอกสาร

### งานอ้างอิงหลัก

1. **Shihao Gu, Bryan Kelly, and Dacheng Xiu (2020), “Empirical Asset Pricing via Machine Learning,” The Review of Financial Studies.**<br>
   ต่อไปอ้างเป็น **Gu, Kelly, and Xiu (2020)** หรือ **GKX (2020)**<br>
   DOI: https://doi.org/10.1093/rfs/hhaa009<br>
   ประเด็นที่ใช้: return prediction, nonlinear interactions, price trends / momentum / reversal, liquidity, volatility, valuation, out-of-sample evaluation.

2. **Jeremy Bejarano, Viren Desai, Kausthub Keshava, Arsh Kumar, Zixiao Wang, Vincent Hanyang Xu, and Yangge Xu (2026), “An Open Benchmark for Evaluating Time Series Forecasting Methods across Financial Markets,” Office of Financial Research.**<br>
   ต่อไปอ้างเป็น **Bejarano et al. (2026)** หรือ **OFR Benchmark (2026)**<br>
   URL: https://www.financialresearch.gov/working-papers/2026/08/25/time-series-forecasting-methods-financial-markets/<br>
   ประเด็นที่ใช้: fair model comparison ต้องตรึงข้อมูลและ preprocessing rules, asset returns ยังคาดการณ์ยากมากเมื่อใช้เพียงประวัติของ series ตัวเอง, benchmark สำคัญกว่าการไล่โมเดลซับซ้อน.

3. **Aya Nabil, Sherif Barakat, Ahmed Aboelfetouh, et al. (2026), “Integrating Macroeconomic and Technical Indicators into Forecasting the Stock Market: A Hybrid Approach for Efficient Feature Selection,” Scientific Reports.**<br>
   ต่อไปอ้างเป็น **Nabil et al. (2026)**<br>
   DOI: https://doi.org/10.1038/s41598-026-67696-3<br>
   ประเด็นที่ใช้: daily log-return target, historical + technical + macroeconomic data, time-series cross-validation, untouched holdout, feature selection, ablation, statistical + economic evaluation.

4. **M. Khemka, K. Haddad, T. Redwan, et al. (2026), “Machine Learning in Stock Market Forecasting: A Comprehensive Review,” Discover Computing.**<br>
   ต่อไปอ้างเป็น **Khemka et al. (2026)**<br>
   DOI: https://doi.org/10.1007/s10791-026-10491-5<br>
   ประเด็นที่ใช้: ไม่มี model family ใดชนะ universally; ผลขึ้นกับ target, horizon, data, validation, leakage control, regime และ economic evaluation.

5. **Zhiguang Wang (2025), “Machine Learning for Stock Return Prediction: Transformers or Simple Neural Networks,” Finance Research Letters.**<br>
   ต่อไปอ้างเป็น **Wang (2025)**<br>
   DOI: https://doi.org/10.1016/j.frl.2025.108783<br>
   ประเด็นที่ใช้: excess-return forecasting ด้วย firm characteristics, industry variables และ macro variables; Transformer สามารถช่วยใน data regime ขนาดใหญ่และ horizon ยาว แต่ไม่ควรสรุปว่าซับซ้อนกว่าจึงดีกว่าเสมอ.

6. **Miquel Noguer I Alonso and Rodolfo Pereira Franklin (2026), “Pretrained Time-Series Foundation Models for Financial Return Forecasting.”**<br>
   ต่อไปอ้างเป็น **Noguer I Alonso and Pereira Franklin (2026)**<br>
   arXiv: https://arxiv.org/abs/2606.27100<br>
   **หมายเหตุ:** เป็น preprint ไม่ใช่งาน peer-reviewed หลัก<br>
   ประเด็นที่ใช้: rolling-origin evaluation, random-walk benchmark, foundation models อาจจัดอันดับดีแต่ improvement เหนือ naive benchmark ยังเล็กและไม่สม่ำเสมอ.

7. **Rajesh Kumar Ghosh, Bhupendra Kumar Gupta, Ajit Kumar Nayak, et al. (2026), “Multi-Horizon Stock Price Prediction with an Informer-Based Framework Leveraging Inter-Stock Correlations and Commodity Inputs,” Scientific Reports.**<br>
   ต่อไปอ้างเป็น **Ghosh et al. (2026)**<br>
   DOI: https://doi.org/10.1038/s41598-026-68963-z<br>
   ประเด็นที่ใช้: related-stock information และ exogenous inputs สามารถเพิ่มข้อมูลเหนือประวัติหุ้นเดี่ยวในบาง setting; สนับสนุนการทดลอง peer / cross-asset information.

### คำย่อ

- **OHLCV** = Open, High, Low, Close, Volume
- **OOS** = Out-of-Sample
- **OOS R²** = Out-of-Sample R-squared
- **RMSE** = Root Mean Squared Error
- **MAE** = Mean Absolute Error
- **DA** = Directional Accuracy
- **TSCV** = Time-Series Cross-Validation
- **DM test** = Diebold–Mariano test
- **SHAP** = Shapley Additive Explanations

---

# 1. Research Question ก่อน Model

โจทย์ต้องถูกเขียนให้ชัดก่อนเริ่มทดลอง เช่น:

> **Given all information available at cutoff time \(t\), can the model predict the remaining same-day return from cutoff to the official close better than a no-change baseline on unseen future data?**

ห้ามเริ่มจากคำถามว่า “XGBoost หรือ Transformer ตัวไหนดีที่สุด” เพราะ model เป็นเพียงส่วนหนึ่งของระบบ และผล model comparison จะไม่มีความหมายหาก Target, Data, Split หรือ preprocessing เปลี่ยนพร้อมกัน

---

# 2. Recommended Target

สำหรับโจทย์ **cutoff → same-day official close** ค่าเริ่มต้นที่แนะนำคือ **future log return**

\[
y_t = \ln\left(\frac{P_{close,t}}{P_{cutoff,t}}\right)
\]

แล้วแปลงกลับเป็นราคาปิดเมื่อจำเป็น:

\[
\hat P_{close,t} = P_{cutoff,t}\exp(\hat y_t)
\]

เหตุผล:
- ลดปัญหา nonstationary price level
- มีความหมายเชิงการเงินมากกว่า raw close
- สอดคล้องกับแนวทาง return forecasting ใน GKX (2020), Nabil et al. (2026) และ OFR Benchmark (2026)

### Target experiment ที่เหมาะสม

ทำ **Target Stage ก่อน** แล้ว freeze target:

| Target ID | Target | บทบาท |
|---|---|---|
| T0 | Raw close price | historical/reference only |
| T1 | Simple return: \((P_{close}-P_{cutoff})/P_{cutoff}\) | candidate |
| **T2** | **Log return: \(\ln(P_{close}/P_{cutoff})\)** | recommended default |
| T3 | Market/sector residual return | advanced extension |

**Rule:** เมื่อเลือก target หลักแล้ว ห้ามเปลี่ยน target ระหว่าง feature/model experiments เพราะจะเปลี่ยน research question

---

# 3. Point-in-Time Data Rule

ทุก feature ต้องเป็นข้อมูลที่รู้ได้จริง ณ เวลาทำนาย:

\[
timestamp(feature) \le cutoff
\]

รวมถึงข้อมูล external:
- ราคาหุ้น/ดัชนี
- volume
- corporate action
- macroeconomic release
- news
- analyst/fundamental data

ต้องใช้ **actual availability timestamp** ไม่ใช่แค่ calendar date

### Data ladder ที่แนะนำ

ไม่ทำ full Cartesian product ทุกชุด ให้เพิ่มเป็น information layers:

| Stage | Data family | ตัวอย่าง |
|---|---|---|
| D0 | Target stock | KBANK / ADVANC intraday OHLCV |
| D1 | Market | SET / SET50 / market breadth |
| D2 | Sector | Banking / ICT sector |
| D3 | Peers | BBL, KTB หรือ peer ที่มีเหตุผล |
| D4 | Liquidity / volatility context | volume, volatility, spreads ถ้ามี |
| D5 | Macro | rates, currency, commodities, volatility index เมื่อเวลาและตลาดเหมาะสม |
| D6 | Text / events | news, filings, sentiment เมื่อ timestamp เชื่อถือได้ |

OFR Benchmark (2026) ชี้ว่าการ forecast return ด้วย history ของ series เดี่ยวอย่างเดียวเป็นโจทย์ที่ยากมาก จึงควรให้ความสำคัญกับ **better information set** มากกว่าการเพิ่ม model complexity อย่างเดียว ส่วน Ghosh et al. (2026) สนับสนุนแนวคิดทดลอง inter-stock และ exogenous inputs ใน forecasting framework

---

# 4. Feature Families

เริ่มจาก feature ที่มี economic meaning ก่อน technical-indicator collection ขนาดใหญ่

## F0 — Core price / return
- intraday returns หลาย horizon เช่น 10, 30, 60, 120 นาที
- gap จาก previous close
- position within intraday high-low range
- distance from open / previous close

## F1 — Momentum / reversal
\[
Mom_h = \ln(P_t/P_{t-h})
\]

ใช้หลาย horizon ที่สอดคล้องกับโจทย์

## F2 — Volatility
ตัวอย่าง realized volatility:

\[
RV = \sqrt{\sum_{j=1}^{n} r_j^2}
\]

หรือ rolling standard deviation หลาย horizon

## F3 — Liquidity / volume
- cumulative volume
- relative volume เทียบ historical same-time distribution
- turnover
- VWAP distance ถ้าคำนวณจากข้อมูลก่อน cutoff
- spread / order-flow features ถ้ามีคุณภาพข้อมูลเพียงพอ

## F4 — Market-relative
\[
RelMarket_h = r^{stock}_h - r^{market}_h
\]

## F5 — Sector / peer-relative
ตัวอย่าง:

\[
PeerMean_h = mean(r^{peer_1}_h,\ldots,r^{peer_k}_h)
\]

\[
RelPeer_h = r^{stock}_h - PeerMean_h
\]

## F6 — Fundamentals / macro
เหมาะกว่าเมื่อ horizon และ publication timing รองรับ เช่น:
- interest rate
- term spread
- currency
- commodity prices
- volatility regime
- valuation / profitability variablesสำหรับ horizon ยาวกว่า

GKX (2020) พบ predictor families ที่เด่นซ้ำ ได้แก่ price trends เช่น momentum/reversal ตามด้วย liquidity, volatility และ valuation ส่วน Nabil et al. (2026) พบว่าการรวม macroeconomic information และ feature selection สามารถช่วย economic performance ได้ใน setting ของงาน

---

# 5. Baseline Pipeline ต้องมี “ทั้งระบบ” ก่อนเริ่ม Experiment

Baseline ไม่ใช่ baseline model อย่างเดียว แต่เป็น **reference configuration ทั้ง pipeline**

ตัวอย่าง:

```yaml
BASELINE_V0:
  target: cutoff_to_close_log_return

  data:
    target_stock: true
    market: false
    sector: false
    peers: false

  features:
    core_price_return: true
    momentum: minimal
    volatility: minimal

  model:
    anchor_linear: ridge_regression
    anchor_nonlinear: gradient_boosted_trees_fixed_config

  validation:
    chronological: true
    walk_forward: true

  metrics:
    primary: out_of_sample_r_squared
    secondary:
      - root_mean_squared_error
      - mean_absolute_error
      - directional_accuracy
```

### Naive forecast baselines

สำหรับ log-return target:

**No-change / persistence**
\[
\hat y_t = 0
\]

เทียบเท่ากับ:
\[
\hat P_{close,t}=P_{cutoff,t}
\]

ควรมีเพิ่ม:
- historical mean return
- simple linear regularized model

OFR Benchmark (2026) และ Noguer I Alonso and Pereira Franklin (2026) เน้นความสำคัญของ naive/random-walk-type benchmarks เพราะ model สมัยใหม่อาจดูดีกว่า model อื่น แต่ยังไม่สร้าง gain ที่มีนัยสำคัญเหนือ benchmark ง่าย ๆ

---

# 6. Data Split และ Validation

## 6.1 ห้าม Random Split

ใช้ chronological order เท่านั้น:

```text
PAST ---------------------------------------------------- FUTURE

TRAIN ------------------ VALIDATION ---------------- TEST
```

Test ต้องเป็นช่วงอนาคตที่ไม่ถูกใช้ในการ:
- เลือก feature
- เลือก data
- เลือก model
- tune hyperparameter
- เปลี่ยน target
- เลือก threshold

## 6.2 Development ใช้ Walk-Forward

แนะนำ expanding-window เป็นค่าเริ่มต้น:

```text
Fold 1: Train [past................] -> Validate [next period]
Fold 2: Train [past......................] -> Validate [next period]
Fold 3: Train [past............................] -> Validate [next period]
```

Rolling window ใช้เมื่อมีเหตุผลเรื่อง regime decay / old-data irrelevance

Nabil et al. (2026) ใช้ TSCV ร่วมกับ holdout test และ OFR Benchmark (2026) เน้น standardized evaluation rules เพื่อให้ model comparison ยุติธรรม

## 6.3 Intraday overlap rule

ถ้ามีหลาย prediction points ต่อวันและ labels overlap:
- split/group ตาม **trading day** ไม่ให้วันเดียวกระจายไปหลาย partitions
- purge observations ใกล้ boundary หาก label window overlap ข้าม split
- gap อย่างน้อยเท่ากับ forecast horizon เมื่อจำเป็น

## 6.4 Train-only transformations

สิ่งต่อไปนี้ต้อง `fit` เฉพาะ training fold:
- scaler
- imputer
- winsorization threshold
- normalization
- Principal Component Analysis
- correlation filtering
- feature selection
- SHAP-based selection หากใช้เพื่อเลือก feature
- hyperparameter tuning

Validation/Test ใช้เฉพาะ `transform` / `predict`

---

# 7. Metrics

## Primary: OOS R² เทียบ Naive Baseline

\[
R^2_{OOS}
=
1-
\frac{\sum_t(y_t-\hat y_t)^2}
{\sum_t(y_t-\hat y^{baseline}_t)^2}
\]

สำหรับ no-change baseline:

\[
\hat y^{baseline}=0
\]

ตีความ:
- \(R^2_{OOS}>0\): ชนะ baseline ใน squared-error sense
- \(R^2_{OOS}\le 0\): ยังไม่มี evidence ว่า model ดีกว่า baseline ตาม metric นี้

## Secondary
\[
RMSE = \sqrt{\frac{1}{N}\sum(y-\hat y)^2}
\]

\[
MAE = \frac{1}{N}\sum|y-\hat y|
\]

\[
DA = \frac{\#\{sign(\hat y)=sign(y)\}}{N}
\]

หากมี trading interpretation ให้รายงานเพิ่ม:
- return หลัง transaction cost
- Sharpe ratio
- maximum drawdown
- turnover

Nabil et al. (2026) แสดงให้เห็นว่า forecast error ต่ำกว่าไม่ได้หมายความว่า trading performance ดีกว่าเสมอ จึงควรแยก **statistical performance** ออกจาก **economic performance**

---

# 8. Experiment Strategy: ไม่ทำ 10 × 10 × 5 Full Grid

ถ้ามี:
- 10 dataset variants
- 10 feature families
- 5 models

full Cartesian search = 500 combinations ก่อน tuning และ robustness ซึ่งทั้งแพงและตีความยาก

ให้ใช้ **staged controlled experiments**

---

## Stage 0 — Freeze Research Protocol

Human ต้องกำหนดก่อนเห็นผล:
- research question
- cutoff
- target candidates และขั้นตอนเลือก target
- development period
- final test period
- split / walk-forward folds
- primary metric
- baseline
- leakage rules
- pass / park / fail logic

เมื่อ Stage 0 จบ สิ่งเหล่านี้เปลี่ยนได้เฉพาะเมื่อเปิด research version ใหม่

---

## Stage 1 — Target Selection

ตรึง:
- data
- minimal feature set
- anchor models
- folds

เปลี่ยนเฉพาะ target candidate

เลือก target แล้ว **freeze**

---

## Stage 2 — Data / Information Screening

คำถามตัวอย่าง:

> “การเพิ่ม SET information ให้ predictive information เพิ่มเหนือ target-stock-only หรือไม่?”

ตรึง:
- target
- feature transformations ที่ใช้เทียบ data source
- anchor models
- folds
- metrics

เปลี่ยน:
- data family เท่านั้น

ตัวอย่าง:

```text
E01 D0: stock only
E02 D0 + market
E03 D0 + market + sector
E04 D0 + market + sector + peers
```

เพื่อแยกผลของ “ข้อมูลใหม่” จาก “feature engineering ใหม่” ให้ใช้ feature transformations มาตรฐานเดียวกันกับ data source ที่เพิ่ม เช่น return, volatility, relative return

---

## Stage 3 — Feature Family Screening

เมื่อ information sources ค่อนข้างนิ่ง:

```text
F0 Core
→ + Momentum
→ + Volatility
→ + Liquidity
→ + Market-relative
→ + Peer-relative
```

### Anchor models

เพื่อลด compute แต่ไม่ให้ feature screening ผูกติดกับ model ตัวเดียว แนะนำใช้ **สอง anchor models ที่ config คงที่**
1. regularized linear model เช่น Ridge / Elastic Net
2. nonlinear tabular model เช่น XGBoost / LightGBM fixed configuration

ยังไม่ tune หนักใน stage นี้

เหตุผล: feature บาง family อาจไม่มีประโยชน์กับ linear model แต่มี interaction ที่ nonlinear model จับได้

---

## Stage 4 — Model Comparison

เมื่อ target + data + feature pool ถูกคัดกรองแล้ว ให้ freeze information set และเปรียบเทียบ model อย่างยุติธรรม:

```text
M0 Naive / persistence
M1 Ridge / Elastic Net
M2 Random Forest
M3 XGBoost / LightGBM
M4 Shallow neural network
M5 Sequence model เช่น LSTM / GRU
M6 Transformer — เฉพาะเมื่อ data regime มีเหตุผลรองรับ
```

ทุก model ต้องใช้:
- same target
- same information set
- same folds
- same evaluation protocol

GKX (2020) พบ gains จาก nonlinear interactions แต่ shallow learning สามารถเหมาะกับ low signal-to-noise asset-pricing data ได้ ขณะที่ Wang (2025) พบ Transformer ช่วยได้ใน U.S. stock panel ขนาดใหญ่ที่มี 920 features และ horizon ระดับเดือน ดังนั้น **model complexity ต้องพิสูจน์ด้วย OOS evidence ไม่ใช่สมมติว่ารุ่นใหม่กว่าจึงดีกว่า**

---

## Stage 5 — Hyperparameter Tuning

Tune เฉพาะ 1–2 finalists

ไม่ควร:
- Optuna ทุก model
- tune ก่อนรู้ว่า information set มี signal
- tune บน test set

ใช้ walk-forward validation objective เดิม

---

## Stage 6 — Ablation และ Interaction Check

การเพิ่มทีละ family มีข้อจำกัด เพราะ feature อาจมีประโยชน์เมื่ออยู่ร่วมกับอีก family

เมื่อได้ champion configuration ให้ทำ leave-one-family-out ablation:

```text
Champion
- Momentum
- Volatility
- Liquidity
- Market
- Sector
- Peers
```

วัด performance drop:

\[
\Delta Metric = Metric_{champion} - Metric_{without\ family}
\]

หาก family ที่ screening เดี่ยวไม่ผ่านแต่มีเหตุผลทางเศรษฐศาสตร์ ให้ใส่สถานะ **PARK** และอนุญาต interaction check จำกัดจำนวน แทนการ brute-force ทุก combination

---

## Stage 7 — Robustness

ก่อน final test ตรวจอย่างน้อย:
- per-fold performance
- high/low volatility regime
- different calendar periods
- worst-fold degradation
- residual/error distribution
- stability ของ feature importance
- sensitivity ต่อ reasonable hyperparameter changes
- leakage audit
- data quality audit

สำหรับ shortlisted forecast comparisons อาจใช้ **DM test** หรือ statistical tests อื่นตามความเหมาะสม โดย Nabil et al. (2026) ใช้ทั้ง DM test และ nonparametric tests เพิ่มความน่าเชื่อถือของผล

---

## Stage 8 — Freeze และ Final Test

เมื่อ development เสร็จ ให้ freeze:

```text
Target
Data sources
Feature definitions
Model
Hyperparameters
Preprocessing
Cutoff logic
Validation policy
```

ประกาศ configuration เป็น final ก่อนเปิด test

จากนั้น:

```text
FINAL TEST = ONE UNTOUCHED FUTURE HOLDOUT
```

ถ้าผล test ไม่ดี:
- รายงานตามจริง
- ห้ามกลับไปปรับแล้วใช้ test เดิมเรียกว่า test อีก
- หากพัฒนาต่อ ต้องถือ test เดิมเป็น development information แล้วใช้ future period ใหม่เป็น test / live evaluation

---

# 9. Champion–Challenger Logic

ทุก experiment ต้องมี parent/champion ที่ชัดเจน

```text
Current Champion
      |
      +--> Challenger: change ONE major hypothesis
                 |
              evaluate
            /          \
         PROMOTE       REJECT
            |             |
      new champion    keep record
```

เพิ่มสถานะ **PARK** สำหรับผลที่:
- mixed across folds
- model-dependent
- อาจมี interaction
- มี economic rationale แต่ evidence ยังไม่พอ

### Pass criteria ต้องเขียนก่อนรัน

ไม่มี threshold ตัวเลขเดียวที่เป็นมาตรฐานสำหรับทุก dataset แต่ gate ควรประกอบด้วย:

1. ชนะ naive baseline ตาม primary metric
2. mean validation performance ดีกว่า champion
3. improvement ไม่เกิดจาก fold เดียว
4. worst-period performance ไม่พังโดยไม่มีเหตุผล
5. ไม่มี leakage / timestamp / data-quality violation
6. complexity ที่เพิ่มต้องมี incremental benefit ที่สมเหตุผล

**ห้ามตั้งเกณฑ์หลังเห็นผล**

---

# 10. Experiment Record ที่ AI และ Human อ่านง่าย

ทุก experiment ต้องบันทึกอย่างน้อย:

```yaml
experiment_id: EXP_XXX
parent: EXP_YYY

question: >
  Does adding peer-relative information improve same-day return forecasts?

hypothesis: >
  Peer-relative returns contain incremental information beyond market and sector returns.

change:
  add_feature_family: peer_relative

frozen:
  target: cutoff_to_close_log_return
  data_split: fixed_walk_forward_v1
  model_config: fixed_anchor_models
  metrics: fixed

pass_criteria:
  declared_before_run: true

result:
  mean_oos_r2:
  rmse:
  mae:
  directional_accuracy:
  folds_improved:
  worst_fold:

decision: PROMOTE | PARK | REJECT

provenance:
  data_version:
  git_commit:
  config_hash:
```

### Registry กลาง

| Experiment | Parent | Change | OOS R² | RMSE | DA | Decision |
|---|---|---|---:|---:|---:|---|
| EXP001 | V0 | log-return target | | | | |
| EXP002 | EXP001 | + market data | | | | |
| EXP003 | EXP002 | + volatility family | | | | |
| EXP004 | EXP003 | + peer family | | | | |

Failing experiments **ห้ามลบ** เพราะเป็น research evidence

---

# 11. Human-in-the-Loop / AI Division of Responsibility

## Human owns
- research question
- hypothesis
- economic rationale
- data allowed / cutoff rule
- target definition
- split / final test policy
- primary metric
- pass / park / fail criteria
- final interpretation
- final promotion decision

## AI owns execution assistance
- implement data pipeline
- implement feature functions
- generate configs
- run folds
- cache intermediate data
- train models
- aggregate metrics
- create tables / plots
- detect obvious inconsistencies
- generate draft experiment summary
- update registry after human decision

## AI must NOT
- change target silently
- use test set for tuning
- relax pass criteria after seeing result
- promote a model automatically because one metric looks best
- add future data or post-cutoff information
- delete failed experiments
- rewrite history of experiments

---

# 12. Compute-Efficient Workflow

เพื่อไม่ให้ incremental experiments แพงเกินไป:

1. **Cache point-in-time datasets และ deterministic features**
2. **Reuse identical walk-forward folds ทุก experiment ใน stage เดียวกัน**
3. **ใช้ fixed cheap anchor models ใน data/feature screening**
4. **Tune เฉพาะ finalists**
5. **Deep learning / Transformer เป็น later-stage experiment ไม่ใช่ baseline**
6. **Parallelize independent challenger experiments ได้ แต่ต้องใช้ frozen protocol เดียวกัน**
7. **Save per-fold predictions** เพื่อคำนวณ metrics / tests ใหม่โดยไม่ต้อง retrain
8. **Run ablation เฉพาะ champion/finalist ไม่ใช่ทุก model**
9. **Avoid full grid across Data × Feature × Model**

ภาพรวมจำนวนงานควรใกล้:

```text
Target screening       : few controlled runs
Data families          : ~ one challenger per family
Feature families       : ~ one challenger per family × 2 anchor models
Model comparison       : ~ 4–6 models
Tuning                 : finalists only
Ablation               : champion only
Robustness             : champion/finalists only
Final test             : once
```

ไม่ใช่ `10 datasets × 10 feature families × 5 models`

---

# 13. Recommended End-to-End Pipeline

```text
RESEARCH PROTOCOL
  |
  |-- define target
  |-- define cutoff
  |-- define baseline
  |-- define metrics
  |-- define walk-forward folds
  |-- lock final test
  |
  v
BASELINE PIPELINE
  |
  v
TARGET SCREENING
  |
  v
INFORMATION / DATA SCREENING
  |  stock
  |  + market
  |  + sector
  |  + peers
  |  + macro / external if justified
  |
  v
FEATURE FAMILY SCREENING
  |  price/return
  |  momentum/reversal
  |  volatility
  |  liquidity/volume
  |  relative features
  |
  v
MODEL COMPARISON
  |  naive
  |  linear regularized
  |  tree/boosting
  |  neural/sequence only if justified
  |
  v
TUNE FINALISTS
  |
  v
ABLATION + INTERACTION CHECK
  |
  v
ROBUSTNESS + LEAKAGE AUDIT
  |
  v
FREEZE FINAL CONFIGURATION
  |
  v
UNTOUCHED FINAL TEST
  |
  v
REPORT + LIVE / PAPER EVALUATION
```

---

# 14. Recommended Starting Configuration for Same-Day Thai Stock Regression

สำหรับโจทย์ประเภท KBANK / ADVANC:

### Target
\[
\ln(P_{official\ close}/P_{cutoff})
\]

### Baseline
- zero future return / persistence
- historical mean
- Ridge Regression

### Initial data
- target-stock intraday OHLCV
- later challenge with SET / sector / peers

### Initial features
- multi-horizon returns
- gap
- intraday range position
- realized volatility
- cumulative / relative volume
- VWAP distance
- market-relative return
- sector-relative return
- peer-relative return

### Development models
- Ridge / Elastic Net
- XGBoost or LightGBM fixed configuration

### Validation
- chronological expanding walk-forward
- grouping by trading day
- purge boundary overlap when required
- untouched future holdout

### Primary metric
- OOS R² against zero-return baseline

### Secondary
- RMSE
- MAE
- DA

### Later stages
- feature selection
- Random Forest / alternative boosting
- shallow neural network
- sequence / Transformer only after tabular signal and data scale justify the added complexity

---

# 15. Research Narrative ที่ Final Report ควรตอบให้ได้

Final report ไม่ควรเป็นเพียง:

> “XGBoost มี RMSE ต่ำที่สุด”

แต่ควรตอบเป็นลำดับ causal research story:

1. Baseline ยากแค่ไหน?
2. Return target เหมาะกว่า raw-price target หรือไม่?
3. Target-stock history มี predictive signal หรือไม่?
4. Market context เพิ่ม information หรือไม่?
5. Sector / peers เพิ่ม information เหนือ market หรือไม่?
6. Momentum / volatility / liquidity families เพิ่ม incremental information หรือไม่?
7. Nonlinear model เพิ่ม value เหนือ linear model หรือไม่?
8. Gain stable ข้าม walk-forward folds / regimes หรือไม่?
9. Ablation ยืนยันว่า accepted components มี contribution จริงหรือไม่?
10. Frozen pipeline ยังชนะ baseline บน untouched final test หรือไม่?

นี่ทำให้รายงานอธิบาย **“ทำไมระบบดีขึ้น”** ไม่ใช่เพียง **“ตัวเลขสุดท้ายเท่าไร”**

---

# 16. Final Operating Rules

1. **Baseline first**
2. **Target first, then freeze**
3. **Point-in-time data only**
4. **Chronological / walk-forward validation only**
5. **Final test remains untouched**
6. **Change one major research hypothesis at a time**
7. **Do not brute-force full Data × Feature × Model matrix**
8. **Screen information first, compare models later**
9. **Use at least linear + nonlinear fixed anchor models during feature screening**
10. **Tune finalists only**
11. **Ablate the champion to detect dependence and interactions**
12. **Keep every failed experiment**
13. **Pass criteria are declared before results**
14. **AI implements and summarizes; Human owns scientific decisions**
15. **Better information and validation are higher priority than a more fashionable model**
16. **Statistical improvement and economic usefulness are separate questions**
17. **Freeze everything before final test**
18. **If final test fails, report it; do not tune against it**

---

## One-Line Handoff

> **Build one leakage-safe baseline pipeline, freeze the research protocol, improve it through staged champion–challenger experiments on Target → Data → Feature → Model → Tuning → Ablation/Robustness, record every decision, let AI automate implementation and evaluation, and open the untouched final test only after the complete configuration is frozen.**

---

## References

- Gu, S., Kelly, B., & Xiu, D. (2020). *Empirical Asset Pricing via Machine Learning*. The Review of Financial Studies, 33(5), 2223–2273. https://doi.org/10.1093/rfs/hhaa009
- Bejarano, J., Desai, V., Keshava, K., Kumar, A., Wang, Z., Xu, V. H., & Xu, Y. (2026). *An Open Benchmark for Evaluating Time Series Forecasting Methods across Financial Markets*. Office of Financial Research. https://www.financialresearch.gov/working-papers/2026/08/25/time-series-forecasting-methods-financial-markets/
- Nabil, A., Barakat, S., Aboelfetouh, A., et al. (2026). *Integrating Macroeconomic and Technical Indicators into Forecasting the Stock Market: A Hybrid Approach for Efficient Feature Selection*. Scientific Reports, 16, 27553. https://doi.org/10.1038/s41598-026-67696-3
- Khemka, M., Haddad, K., Redwan, T., et al. (2026). *Machine Learning in Stock Market Forecasting: A Comprehensive Review*. Discover Computing, 29, 599. https://doi.org/10.1007/s10791-026-10491-5
- Wang, Z. (2025). *Machine Learning for Stock Return Prediction: Transformers or Simple Neural Networks*. Finance Research Letters, 86, 108783. https://doi.org/10.1016/j.frl.2025.108783
- Noguer I Alonso, M., & Pereira Franklin, R. (2026). *Pretrained Time-Series Foundation Models for Financial Return Forecasting*. arXiv:2606.27100. https://arxiv.org/abs/2606.27100
- Ghosh, R. K., Gupta, B. K., Nayak, A. K., et al. (2026). *Multi-Horizon Stock Price Prediction with an Informer-Based Framework Leveraging Inter-Stock Correlations and Commodity Inputs*. Scientific Reports. https://doi.org/10.1038/s41598-026-68963-z

**Research cutoff for this handoff:** 9 September 2026.
