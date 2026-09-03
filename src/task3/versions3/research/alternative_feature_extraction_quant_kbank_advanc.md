# Alternative Feature Extraction for Quant Stock Price Regression

> **กรณีศึกษา:** KBANK และ ADVANC — Intraday / 10-minute bars  
> **เป้าหมาย:** สร้าง feature สำหรับ Machine Learning Regression เพื่อทำนาย future return / future price  
> **สถานะเอกสาร:** Quant Research Notes — 2026  
> **ขอบเขต:** เน้น feature extraction และ representation learning ที่ใช้ต่อยอดจาก OHLCV, market/sector data และ cross-asset data

---

## 0. Executive Summary

ถ้าจุดประสงค์คือสร้างโมเดล Regression สำหรับทำนาย KBANK และ ADVANC จากข้อมูล intraday สิ่งที่ควรทำไม่ใช่การสร้าง Technical Indicator จำนวนมากที่สุด แต่ควรสร้าง **feature ที่มี economic meaning, causal, robust ต่อ regime และสามารถพิสูจน์ incremental value แบบ out-of-sample ได้**

แนวทางที่แนะนำเรียงลำดับดังนี้

| Priority | Technique | Maturity | Recommendation | เหมาะกับข้อมูล ~40k bars |
|---|---|---|---:|---:|
| P0 | Rolling Quant Factors / Operators | Mature | ⭐⭐⭐⭐⭐ | ✅ มาก |
| P0 | Market/Sector Residualization | Mature | ⭐⭐⭐⭐⭐ | ✅ มาก |
| P0 | Relative / Cross-Asset Features | Mature | ⭐⭐⭐⭐⭐ | ✅ มาก |
| P1 | PCA / Rolling PCA | Mature | ⭐⭐⭐⭐½ | ✅ |
| P1 | Causal Wavelet / DWT / WPT | Mature-Modern | ⭐⭐⭐⭐ | ✅ |
| P1 | Path Signatures | Modern Quant | ⭐⭐⭐⭐ | ✅ ถ้าคุมมิติ |
| P2 | Autoencoder / Supervised Autoencoder | Modern | ⭐⭐⭐½ | ⚠️ |
| P2 | Contrastive Predictive Coding (CPC) | Modern | ⭐⭐⭐½ | ⚠️ |
| P2 | Microstructure / OFI | Mature for intraday | ⭐⭐⭐⭐⭐ | ✅ ถ้ามี Bid/Ask |
| P3 | GNN / Graph Embeddings | Modern | ⭐⭐⭐ | ❌ ถ้ามีแค่ 2 หุ้น |
| P3 | JEPA / Fin-JEPA | Frontier 2026 | ⭐⭐½ | ⚠️ Research |
| P3 | Topological Data Analysis (TDA) | Frontier | ⭐⭐ | ⚠️ Research |
| P3 | Automated Alpha Mining / Symbolic Search / LLM | Frontier | ⭐⭐½ | ⚠️ Overfit สูง |

### Recommendation หลักสำหรับโปรเจกต์นี้

เริ่มจาก:

```text
Raw OHLCV
  │
  ├── returns / normalized price
  ├── rolling operators
  ├── volatility / liquidity
  ├── market + sector relative features
  └── causal residualization
          │
          ▼
   Baseline Feature Set
          │
          ├── + Rolling PCA
          ├── + Causal Wavelet
          └── + Path Signature
                  │
                  ▼
       XGBoost / LightGBM / ANN
```

แล้วค่อยเปิด experimental branch:

```text
Trailing market sequence
        │
        ├── Autoencoder
        ├── CPC
        └── JEPA (research)
                │
                ▼
         latent embeddings
                │
                ▼
     concatenate engineered features
                │
                ▼
          Regression model
```

---

# 1. Target Definition ก่อนทำ Feature Extraction

Feature extraction ที่ดีจะไม่มีประโยชน์ ถ้า target นิยามผิดหรือทำให้โมเดลเรียน price persistence แทน predictive signal

## 1.1 ไม่แนะนำเป็น target หลัก

```text
y_t = Close[t+h]
```

เพราะราคาหุ้นมี persistence สูงมาก โมเดลอาจได้ RMSE/MAE ดูดีเพียงเพราะ:

```text
Close[t+h] ≈ Close[t]
```

แต่ไม่ได้แปลว่าทำนาย movement ได้จริง

## 1.2 Recommended target: Future Log Return

\[
y_t = \log\left(\frac{P_{t+h}}{P_t}\right)
\]

สำหรับ 10-minute bars:

| Horizon | h |
|---|---:|
| 10 นาที | 1 |
| 30 นาที | 3 |
| 60 นาที | 6 |
| 120 นาที | 12 |

ตัวอย่าง:

\[
y_t^{30m}
=
\log\left(
\frac{Close_{t+3}}
{Close_t}
\right)
\]

หลังโมเดล predict \(\hat r\):

\[
\hat P_{t+h}
=
P_t e^{\hat r}
\]

## 1.3 Optional Targets

### Volatility-normalized return

\[
y_t
=
\frac{
\log(P_{t+h}/P_t)
}{
\sigma_t
}
\]

ข้อดี:
- ลดปัญหา target scale เปลี่ยนตาม regime
- movement ขนาดเท่ากันใน low-vol / high-vol regime มีความหมายต่างกัน

### Excess / Residual Return Target

KBANK:

\[
y_t
=
r_{KBANK,t:t+h}
-
\beta_{BANK,t}r_{BANK,t:t+h}
\]

หรือ residual จาก market + sector model

เหมาะเมื่อโจทย์ต้องการทำนาย **stock-specific alpha** มากกว่าทิศทางตลาดรวม

---

# 2. Ground Rules: Feature Extraction แบบ Quant ที่ถูกต้อง

ก่อนดูเทคนิคทั้งหมด ต้องมีกฎ 7 ข้อนี้

## 2.1 Causal Only

Feature ณ เวลา \(t\) ต้องสร้างจากข้อมูลที่เกิดขึ้นไม่เกิน \(t\)

\[
X_t = f(X_{\le t})
\]

ห้าม:

\[
X_t = f(X_{t+1},X_{t+2},...)
\]

---

## 2.2 Fit Transformations เฉพาะ Train

สิ่งเหล่านี้ต้อง `fit` บน train เท่านั้น:

- StandardScaler
- RobustScaler
- PCA
- Autoencoder
- CPC Encoder
- JEPA Encoder
- clustering
- factor loading model

ผิด:

```text
2019 ---------------- 2026
        fit PCA
          ↓
split train/test
```

ถูก:

```text
TRAIN 2019-2024
      │
      ├── fit scaler
      ├── fit PCA
      └── fit encoder

TEST 2025+
      │
      └── transform only
```

---

## 2.3 Trailing Window เท่านั้น

สำหรับ rolling:

```python
rolling(window)
```

ห้ามใช้ centered window:

```python
rolling(window, center=True)
```

สำหรับ forecasting

---

## 2.4 อย่า Normalize ข้ามอนาคต

ผิด:

\[
z_t=\frac{x_t-\mu_{2019:2026}}{\sigma_{2019:2026}}
\]

ถูก:

\[
z_t=
\frac{x_t-\mu_{t-L:t}}{\sigma_{t-L:t}}
\]

หรือ fit scaler จาก training set เท่านั้น

---

## 2.5 Feature Selection ต้องอยู่ใน Training Loop

ห้าม:

1. ดู feature importance จากทั้ง dataset
2. เลือก feature
3. ค่อยแบ่ง train/test

ต้อง:

```text
Train fold
  ↓
feature selection
  ↓
fit model
  ↓
validation fold
```

---

## 2.6 ใช้ Walk-forward / Expanding Window

ห้าม random split สำหรับ time-series trading

ตัวอย่าง:

```text
Fold 1
Train: 2019-2022
Val:   2023 H1

Fold 2
Train: 2019-2023 H1
Val:   2023 H2

Fold 3
Train: 2019-2023
Val:   2024

Final Test:
2025+
```

---

## 2.7 Purge Overlapping Labels

ถ้า target ใช้ future 6 bars:

\[
y_t = r_{t:t+6}
\]

sample ใกล้ boundary สามารถ overlap กันได้

ดังนั้นควรใช้:

- purge gap
- embargo
- หรืออย่างน้อยเว้น `h` bars ระหว่าง train/validation

---

# 3. Technique 1 — Rolling Quant Factors / Operator-Based Feature Extraction

## สถานะ

**Mature / Quant Standard**

## Recommendation

⭐⭐⭐⭐⭐ — **ควรเป็น baseline หลัก**

## แนวคิด

แทนที่จะสร้าง indicator แบบชื่อเฉพาะจำนวนมาก ให้สร้าง feature ผ่าน mathematical operators บน raw series

\[
X \rightarrow
\{
Mean,
Std,
Rank,
Slope,
Corr,
Cov,
Min,
Max,
Skew,
Kurtosis,
Residual
\}
\]

หลาย horizon

นี่คล้ายแนวคิด feature engineering ของระบบ quant เช่น Microsoft Qlib ซึ่งมี Alpha158 และ Alpha360 เป็น benchmark feature sets

## Input

- Open
- High
- Low
- Close
- Volume
- Return
- SET / SET50
- BANK / ICT
- peer stocks

## Output Features

### Returns

```text
ret_1
ret_3
ret_6
ret_12
ret_24
```

\[
r_{t,n}=\log(P_t/P_{t-n})
\]

### Rolling Mean

\[
MA_{n,t}
=
\frac{1}{n}\sum_{i=0}^{n-1}x_{t-i}
\]

### Rolling Std / Realized Volatility

\[
\sigma_{n,t}=Std(r_{t-n+1:t})
\]

### Rolling Z-score

\[
z_t=
\frac{x_t-\mu_{n,t}}{\sigma_{n,t}}
\]

### Rolling Correlation

\[
Corr(r_{stock}, r_{sector}, n)
\]

### Rolling Linear Slope

บน log-price หรือ cumulative return:

\[
x_i=a+bi+\epsilon_i
\]

ใช้:
- slope \(b\)
- \(R^2\)
- residual std

### Rolling Rank / Percentile

```text
volume_rank_24
return_rank_48
vol_rank_96
```

### Rolling Extremes

```text
distance_from_high_24
distance_from_low_24
breakout_position_48
```

## Suggested Windows สำหรับ 10-minute bars

```text
3
6
12
24
48
96
```

ตีความประมาณ:
- 3 = 30 min
- 6 = 1 hour
- 12 = 2 hours
- 24 = multi-session segment
- 48 / 96 = broader local regime

> ต้องระวังช่วงพักตลาดและจำนวน bars ต่อวันจริงของ SET

## Example Feature Set

```text
ret_1
ret_3
ret_6
ret_12

vol_6
vol_12
vol_24
vol_ratio_6_24

price_z_12
price_z_24

volume_z_12
volume_z_24

trend_slope_6
trend_slope_12
trend_r2_12

corr_stock_sector_24
corr_stock_set_48
```

## ข้อดี

- interpretable
- compute ถูก
- fit กับ tree model ดี
- causal ง่าย
- เหมาะกับ sample ขนาดกลาง
- ablation ง่าย

## ข้อเสีย

- redundant ได้ง่าย
- feature count โตเร็ว
- windows ใกล้กันอาจให้ข้อมูลซ้ำ
- handcrafted bias

## Leakage Risk

ต่ำ ถ้าทำ trailing-only

## Overfitting Risk

ปานกลาง หาก:
- windows มากเกินไป
- สร้าง operators ทุกอย่างแบบ combinatorial
- select หลังเห็น test result

## Recommended Validation

เปรียบเทียบ:

```text
OHLCV baseline
vs
OHLCV + rolling factors
```

ดู:
- OOS MAE
- OOS RMSE
- IC
- Rank IC
- Direction Accuracy
- prediction stability

## References

1. Microsoft Qlib — Alpha158 / Alpha360 Benchmarks  
   https://github.com/microsoft/qlib/blob/main/examples/benchmarks/README.md

2. Gu, Kelly & Xiu (2020), *Empirical Asset Pricing via Machine Learning*, Review of Financial Studies  
   https://doi.org/10.1093/rfs/hhaa009

---

# 4. Technique 2 — Market / Sector Residualization

## สถานะ

**Mature / Highly recommended quantitative preprocessing**

## Recommendation

⭐⭐⭐⭐⭐ — **ควรทำสำหรับ KBANK และ ADVANC**

## แนวคิด

Return หุ้นมีทั้ง:

1. market movement
2. sector movement
3. stock-specific movement

\[
r_{stock,t}
=
\alpha
+
\beta_m r_{market,t}
+
\beta_s r_{sector,t}
+
\epsilon_t
\]

สิ่งที่โมเดลควรเห็นเพิ่มคือ:

\[
\epsilon_t
\]

หรือ **residual return**

## KBANK

\[
r_{KBANK}
=
\alpha
+
\beta_1r_{SET}
+
\beta_2r_{BANK}
+
\epsilon_{KBANK}
\]

## ADVANC

\[
r_{ADVANC}
=
\alpha
+
\beta_1r_{SET}
+
\beta_2r_{ICT}
+
\epsilon_{ADVANC}
\]

## Input

KBANK:
- KBANK return
- SET / SET50 return
- BANK sector return

ADVANC:
- ADVANC return
- SET / SET50 return
- ICT sector return

## Output Features

```text
residual_ret_1
residual_ret_3
residual_momentum_6
residual_momentum_12
residual_vol_24
residual_z_24

rolling_beta_market_24
rolling_beta_sector_24
rolling_beta_market_48
rolling_beta_sector_48

model_r2_24
model_r2_48
```

## วิธีทำ

### Rolling OLS

บน trailing window:

\[
t-L,\ldots,t
\]

fit:

\[
r^{stock}
=
\alpha
+
\beta_m r^{market}
+
\beta_s r^{sector}
+
\epsilon
\]

แล้วใช้ residual ล่าสุดเป็น feature

### Pseudocode

```python
for t in range(window, len(df)):
    train = df.iloc[t-window:t+1]

    X = train[["set_ret", "sector_ret"]]
    y = train["stock_ret"]

    model.fit(X, y)

    residual_t = (
        y.iloc[-1]
        - model.predict(X.iloc[[-1]])[0]
    )
```

## Better Alternative

ใช้:
- Ridge Regression
- exponentially weighted regression
- Kalman dynamic beta

เมื่อ beta เปลี่ยนเร็ว

## ข้อดี

- economic meaning ชัด
- ลด common market noise
- ช่วยแยก stock alpha
- เหมาะกับ KBANK/ADVANC มาก

## ข้อเสีย

- beta ไม่ stationary
- sector index อาจมี stock ตัวเป้าหมายอยู่ใน index เอง
- residual ไม่ได้แปลว่า predictable เสมอ

## ข้อควรระวังสำคัญ

ถ้า BANK index มี KBANK เป็นองค์ประกอบ จะเกิด mechanical relation บางส่วน

ทางเลือกที่ robust กว่า:

```text
peer_bank_return_ex_KBANK
```

เช่น aggregate:

```text
BBL
SCB
KTB
TISCO
TTB
```

แล้วสร้าง peer factor โดยไม่รวม KBANK

ADVANC ก็ทำ peer ICT factor แบบ exclude ADVANC

## Leakage Risk

ต่ำ ถ้า fit rolling window เท่านั้น

## Overfitting Risk

ต่ำ-ปานกลาง

## Key Hyperparameters

- rolling window: 24 / 48 / 96 bars
- OLS vs Ridge
- EWMA decay
- market-only vs market+sector

## Recommended Ablation

```text
A: stock features
B: A + SET
C: B + sector
D: C + residual features
```

---

# 5. Technique 3 — Relative / Cross-Asset Feature Extraction

## สถานะ

**Mature**

## Recommendation

⭐⭐⭐⭐⭐

## แนวคิด

Quant มักสนใจไม่ใช่แค่ว่า stock ขึ้นหรือลง แต่:

> stock กำลัง outperform หรือ underperform market/peer เท่าไร

## Features

### Relative Return

\[
RR_{stock,sector}
=
r_{stock}-r_{sector}
\]

KBANK:

```text
kbank_minus_set_1
kbank_minus_bank_1
kbank_minus_bank_3
kbank_minus_bank_6
```

ADVANC:

```text
advanc_minus_set_1
advanc_minus_ict_1
advanc_minus_ict_3
advanc_minus_ict_6
```

### Peer Mean

\[
PeerRet_t
=
\frac{1}{N}
\sum_i r_{i,t}
\]

### Peer Dispersion

\[
Dispersion_t
=
Std(r_{1,t},...,r_{N,t})
\]

### Relative Momentum

\[
RMom_{12}
=
Mom_{stock,12}
-
Mom_{sector,12}
\]

### Lead-Lag Correlation

```text
corr(peer_ret[t-1], stock_ret[t])
corr(sector_ret[t-1], stock_ret[t])
```

ต้องระวัง multiple-testing

## ข้อดี

- informative
- ไม่ซับซ้อน
- economic interpretability สูง
- ช่วยให้ model distinguish common vs idiosyncratic movement

## ข้อเสีย

- ต้อง timestamp-align อย่างถูกต้อง
- stale bars / missing bars ทำให้ correlation เพี้ยน
- sector/peer selection มีผล

## Recommendation สำหรับ KBANK

Priority peers:

```text
BBL
SCB
KTB
TTB
TISCO
```

## Recommendation สำหรับ ADVANC

Priority:
- ICT sector index
- TRUE
- market index
- broader telecom / ICT peer basket หากมี

---

# 6. Technique 4 — PCA / Rolling PCA / Dynamic Latent Factors

## สถานะ

**Mature statistical factor extraction**

## Recommendation

⭐⭐⭐⭐½

## แนวคิด

ถ้ามีหลาย assets/features:

\[
X \in \mathbb{R}^{T\times p}
\]

PCA หา latent components:

\[
Z=XW
\]

โดย \(Z\) มีมิติน้อยกว่า \(X\)

## ตัวอย่าง

Input:

```text
SET
SET50
BANK
KBANK
BBL
SCB
KTB
TTB
```

อาจได้:

```text
PC1 ≈ common market
PC2 ≈ bank sector
PC3 ≈ relative-bank variation
```

> ห้ามตั้งชื่อ component ด้วยความหมายทางเศรษฐศาสตร์โดยไม่มีการตรวจ loading จริง

## Output Features

```text
pc1
pc2
pc3
explained_variance_1
explained_variance_2

stock_pca_residual
pca_reconstruction_error
```

## วิธีทำแบบ Causal

### Option A — Fit PCA ต่อ training fold

เหมาะกับ model batch

### Option B — Rolling PCA

ทุกเวลา \(t\):

1. ใช้ trailing window
2. fit PCA
3. transform จุด \(t\)
4. บันทึก component

## Recommended Input

อย่าใช้ raw price level ที่ scale ต่างกัน

ใช้:
- standardized returns
- normalized volumes
- volatility
- residualized series

## Key Hyperparameters

- window: 48 / 96 / 192 bars
- n_components: 2–5
- scaling: Standard / Robust
- covariance vs correlation PCA

## ข้อดี

- ลด dimensionality
- ลด multicollinearity
- สกัด common factors ได้ดี
- compute ไม่หนัก

## ข้อเสีย

- linear
- components อาจ rotate ข้าม regime
- sign ของ PCA component สามารถ flip ได้
- interpretability ต้องดู loading

## Critical Warning — Component Instability

PC1 วันนี้อาจมี sign ตรงข้าม PC1 วันถัดไป

ควร:
- align sign กับ previous loading
- หรือ fit PCA เป็นช่วง ไม่ fit ทุก bar
- หรือใช้ Incremental PCA / Dynamic Factor Model

## Leakage Risk

**สูง** ถ้า fit PCA ทั้ง dataset ก่อน split

## Overfitting Risk

ต่ำ-ปานกลาง

## When Not to Use

- มี input แค่ KBANK + ADVANC สอง series
- asset universe เล็กมาก
- feature set ไม่ correlated กัน

---

# 7. Technique 5 — Wavelet Transform: DWT / MODWT / WPT

## สถานะ

**Mature signal-processing technique; modern usage in financial ML**

## Recommendation

⭐⭐⭐⭐ — **น่าทดลอง**

## แนวคิด

Financial signal มีหลาย time scale:

\[
x_t
=
trend
+
medium\ frequency
+
high\ frequency
\]

Wavelet decomposition แยกออกเป็น approximation และ detail coefficients

### DWT

\[
x_t
\rightarrow
A_J,D_J,D_{J-1},...,D_1
\]

โดยทั่วไป:
- \(A_J\): low-frequency structure
- \(D_1\): highest-frequency detail
- \(D_2,D_3\): progressively slower components

## Input ที่แนะนำ

ลำดับความแนะนำ:

1. log return
2. residual return
3. volatility series
4. volume z-score
5. normalized price

ไม่แนะนำเริ่มจาก raw Close อย่างเดียว

## Output Features

### Direct coefficients

```text
wavelet_A3_last
wavelet_D3_last
wavelet_D2_last
wavelet_D1_last
```

### Energy

\[
Energy_j
=
\sum_k D_{j,k}^2
\]

```text
wavelet_energy_d1
wavelet_energy_d2
wavelet_energy_d3
```

### Relative Energy

\[
RE_j=
\frac{Energy_j}{\sum_l Energy_l}
\]

### Statistics per band

```text
d1_std
d1_abs_mean
d2_std
d3_slope
a3_slope
```

## Recommended Workflow แบบ Causal

**สำคัญมาก:** wavelet implementation หลายแบบคำนวณบน full series และ coefficient ใกล้เวลา \(t\) อาจพึ่ง future samples

สำหรับ forecasting:

```text
for each t:
    window = x[t-L+1:t+1]
    coeffs = wavelet(window)
    extract features from coeffs
```

นั่นคือ **trailing-window wavelet**

## Suggested Parameters

```text
window = 32 / 64 / 128 bars
wavelet = db2 / db4 / sym4
level = 2 / 3
```

อย่าทำ hyperparameter search wavelet หลายสิบ family แบบไม่มี nested validation

## DWT vs WPT

### DWT

เหมาะ baseline

```text
A3
D3
D2
D1
```

### Wavelet Packet Transform (WPT)

decompose ทั้ง approximation และ detail

ข้อดี:
- richer frequency bands

ข้อเสีย:
- feature explosion
- overfit ง่ายกว่า

## MODWT

ข้อดี:
- translation invariant มากกว่า DWT
- ไม่ downsample แบบ DWT

ข้อเสีย:
- computationally heavier
- ต้องตรวจ causal implementation อย่างระมัดระวัง

## ข้อดี

- capture multi-scale structure
- ช่วย isolate noise/trend
- useful กับ intraday signal
- complement rolling features

## ข้อเสีย

- boundary effects
- feature leakage ได้ง่าย
- wavelet choice มีผล
- decomposition ≠ guaranteed alpha

## Leakage Risk

**สูงถ้าทำ full-series transform**

## Overfitting Risk

ปานกลาง

## Recommended Experiment

```text
Baseline
+
wavelet on return
+
wavelet on residual return
```

อย่าเริ่มด้วย wavelet ทุก OHLCV column

## References

1. Okşak (2025), Wavelet-enhanced multimodel framework for stock market forecasting  
   https://www.sciencedirect.com/science/article/pii/S2214845025002108

2. Li et al. (2026), data noise reduction / wavelet-based financial forecasting  
   https://www.sciencedirect.com/science/article/pii/S0952197625034219

---

# 8. Technique 6 — Autoencoder / Supervised Autoencoder

## สถานะ

**Modern representation learning**

## Recommendation

⭐⭐⭐½

## เหมาะกับ ~40k bars?

⚠️ **ทดลองได้ แต่ต้อง model เล็ก**

## แนวคิด

Autoencoder เรียน:

\[
x \xrightarrow{Encoder} z
\xrightarrow{Decoder}\hat x
\]

โดย latent representation:

\[
z\in\mathbb{R}^k
\]

คือ feature ที่ model สกัดเอง

## Example

```text
60 engineered features
        │
        ▼
Encoder: 60 → 32 → 12
        │
        ▼
z1 ... z12
        │
        ├── LightGBM
        └── ANN Regression
```

## Output

```text
latent_01
latent_02
...
latent_12

reconstruction_error
```

Reconstruction error เองสามารถเป็น regime/anomaly feature

## Standard Autoencoder

loss:

\[
L_{recon}
=
||x-\hat x||^2
\]

## Supervised Autoencoder

เพิ่ม prediction loss:

\[
L
=
\lambda_1L_{recon}
+
\lambda_2L_{pred}
\]

ข้อดี:
latent representation ถูกบังคับให้เกี่ยวข้องกับ target มากขึ้น

ข้อเสีย:
overfit target ง่ายขึ้น

## Input ที่แนะนำ

ก่อนเข้า AE:

- return features
- volatility
- volume-normalized
- residual features
- market/sector relative features

ไม่แนะนำ raw feature 300 ตัวแบบไม่คัด

## Hyperparameters

สำหรับข้อมูล ~40k bars:

```text
input_dim: 30–80
hidden: 32–64
bottleneck: 6–16
layers: 2–3
dropout: 0.1–0.3
```

อย่าใช้ architecture ใหญ่

## Training Protocol

```text
Train fold
  │
  ├── fit scaler
  ├── train AE
  ├── freeze encoder
  └── encode train/val
```

ห้าม pretrain AE บน full dataset รวม test เว้นแต่เป็น protocol ที่อนุญาต unlabeled future data จริง ซึ่งใน backtest ปกติไม่ควรทำ

## ข้อดี

- nonlinear dimensionality reduction
- compress redundant factors
- reconstruction error useful
- combine กับ tree models ได้

## ข้อเสีย

- latent factors ไม่ interpretable
- unstable across seeds
- hyperparameter sensitive
- sample ไม่เยอะมากอาจไม่ชนะ PCA

## Leakage Risk

สูงถ้า train encoder บน full dataset

## Overfitting Risk

ปานกลาง-สูง

## Must Compare Against

```text
PCA
```

หาก AE ไม่ชนะ PCA แบบ OOS อย่างชัดเจน ไม่จำเป็นต้องใช้

## Reference

Bieganowski & Slepaczuk (2024), *Supervised Autoencoder MLP for Financial Time Series Forecasting*  
https://arxiv.org/abs/2404.01866

---

# 9. Technique 7 — Contrastive Predictive Coding (CPC)

## สถานะ

**Modern self-supervised representation learning**

## Recommendation

⭐⭐⭐½ — Research branch ที่น่าทดลอง

## แนวคิด

แทนที่จะ train feature extractor ด้วย target price โดยตรง ให้ model เรียนโครงสร้าง temporal จาก sequence ก่อน

Input:

```text
past 32 / 64 bars
```

Encoder:

\[
X_{t-L:t}
\rightarrow
z_t
\]

CPC พยายามสร้าง representation ที่ช่วย distinguish/predict future latent states จาก negative samples

## Output

```text
embedding_01
embedding_02
...
embedding_32
```

## Example Architecture

```text
Sequence
(64 bars × F features)
       │
       ▼
1D CNN / GRU Encoder
       │
       ▼
latent z_t
       │
       ▼
context model
       │
       ▼
contrastive objective
```

หลัง pretrain:

```text
z_t
  +
engineered features
  ↓
regression model
```

## Input Recommended

อย่าใส่ raw unscaled OHLCV ตรง ๆ ทั้งหมด

ใช้:

```text
returns
range
volume relative
volatility
SET return
sector return
```

## Key Hyperparameters

- context length: 32 / 64
- embedding dim: 16 / 32
- prediction steps: 1–6
- temperature
- number of negatives
- encoder size

## Risk สำคัญ

### False negatives

financial regimes ที่คล้ายกันอาจถูกถือเป็น negative sample ทั้งที่จริงคล้ายกัน

### Temporal leakage

negative/positive sampling ต้องไม่ดึง representation จากอนาคตที่ไม่ควรเห็นใน training setup

### Data size

~40k bars ไม่ถือว่าใหญ่มากสำหรับ self-supervised deep learning

ควร:
- model เล็ก
- pretrain รวม KBANK + ADVANC + peers ถ้าได้
- หรือเพิ่ม asset universe

## ข้อดี

- automated temporal feature extraction
- ไม่ต้องคิด indicators ทั้งหมด
- representation มี context

## ข้อเสีย

- complexity สูง
- interpretability ต่ำ
- tuning ยาก
- baseline tree model อาจยังชนะ

## Recommended Success Criterion

CPC ต้องชนะ:

```text
Rolling Quant Factors + PCA
```

ไม่ใช่แค่ชนะ raw OHLCV

## Reference

Krymski, Bilokon & Davison (2024), *Representation Learning for Financial Time Series Forecasting*  
https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4950195

---

# 10. Technique 8 — JEPA / Fin-JEPA

## สถานะ

**Research Frontier — 2026**

## Recommendation

⭐⭐½ — ทดลองได้ แต่ไม่ควรเป็น core model ของโปรเจกต์นี้

## แนวคิด

Joint-Embedding Predictive Architecture ไม่จำเป็นต้อง predict raw observation

แต่ predict representation ของอนาคต

```text
Past Market
    │
    ▼
Context Encoder
    │
    ▼
latent context
    │
    ▼
Predictor
    │
    ▼
future latent representation
```

แทน:

```text
past price → exact future price
```

## Motivation

raw financial price มี noise สูง

latent predictive target อาจง่ายกว่าและ robust กว่า raw reconstruction

## Fin-JEPA

implementation ปี 2026 ใช้แนวคิด causal Transformer และ latent representation สำหรับ financial time-series

รายงาน repository ระบุ representation ขนาด 64 dimensions และ architecture ขนาดค่อนข้างเล็ก

## Output

```text
jepa_embedding_01
...
jepa_embedding_64
```

## วิธีใช้กับ regression

```text
JEPA embedding
      +
quant features
      │
      ▼
XGBoost / MLP
      │
      ▼
future return
```

## ข้อดี

- modern predictive representation learning
- avoids raw reconstruction objective
- potentially captures market state

## ข้อเสีย

- evidence ใน finance ยังใหม่มาก
- reproduce ยากกว่า PCA/AE
- sample requirement สูงกว่า
- latent collapse / training stability
- downstream alpha ไม่ guaranteed

## Leakage Risk

สูงหาก:
- target encoder เห็น data window ที่ผิด protocol
- pretrain ด้วย full future dataset

## Recommendation สำหรับโปรเจกต์

ทำเฉพาะถ้า:
- baseline เสร็จแล้ว
- Wavelet/PCA/AE/CPC มีผลเรียบร้อย
- ต้องการ research novelty

ไม่ควรใช้เวลา main development มากเกินไป

## Reference

Fin-JEPA official implementation (2026)  
https://github.com/cedricwyh/fin-jepa

---

# 11. Technique 9 — Path Signatures / Signature Transform

## สถานะ

**Modern mathematical quant; increasingly established**

## Recommendation

⭐⭐⭐⭐ — น่าทดลองมาก

## แนวคิด

Rolling statistics มอง:

```text
mean
std
slope
```

แต่ path signature มอง **ลำดับของเส้นทาง**

เช่น sequence:

```text
price ↑
volume ↑
price ↓
volatility ↑
```

มี structural information ที่ mean/std อาจจับไม่ครบ

Signature ของ path \(X_t\) ประกอบด้วย iterated integrals

ระดับแรก:

\[
S^1(X)
\]

ระดับสอง:

\[
S^2(X)
\]

ระดับสาม:

\[
S^3(X)
\]

เมื่อ level สูง จำนวน features โตเร็วมาก

## Input Path

ตัวอย่าง:

\[
X_t=
[
return_t,
volumeZ_t,
volatility_t
]
\]

บน trailing 12 / 24 / 48 bars

## Recommended Channels

เริ่มแค่ 2–4 channels:

KBANK:

```text
residual_return
volume_z
volatility
bank_relative_return
```

ADVANC:

```text
residual_return
volume_z
volatility
ict_relative_return
```

## Output

```text
sig_1_*
sig_2_*
sig_3_*
```

หรือ log-signature เพื่อ dimension control

## Recommended Level

```text
level = 2
```

ก่อน

level 3 อาจ feature explosion

## Important Preprocessing

เพิ่ม time channel:

```text
time
return
volume
vol
```

อาจช่วยให้ signature capture timing structure

## ข้อดี

- path/order-aware
- mathematical foundation แข็งแรง
- เหมาะกับ multivariate sequence
- สามารถใช้กับ tree model

## ข้อเสีย

- feature dimension โตเร็ว
- explanation ยากกว่า rolling factors
- sensitive ต่อ channel scaling
- level สูง overfit ง่าย

## Leakage Risk

ต่ำ ถ้า trailing window only

## Overfitting Risk

ปานกลาง-สูงตาม signature level

## Recommended Libraries

- `iisignature`
- `signatory`
- `esig`

ตรวจ compatibility กับ Python/PyTorch version ก่อนใช้

## Reference

Bayer, dos Reis, Horvath, Oberhauser et al. (eds.), *Signature Methods in Finance: An Introduction with Computational Applications*, Springer Finance, 2026  
https://link.springer.com/book/10.1007/978-3-031-97239-3

---

# 12. Technique 10 — Graph / GNN Feature Extraction

## สถานะ

**Modern**

## Recommendation

- มีแค่ KBANK + ADVANC: ⭐⭐
- มี SET50 / broad universe: ⭐⭐⭐⭐

## แนวคิด

หุ้นไม่ได้ independent

สร้าง graph:

\[
G=(V,E)
\]

Node:
- stocks

Edge:
- same sector
- rolling correlation
- partial correlation
- supply-chain
- ownership
- lead-lag relationship

## Example

```text
          SET
           │
     ┌─────┴─────┐
    BANK         ICT
   / |  \          \
BBL KBANK SCB      ADVANC
```

จริง ๆ SET/sector อาจเป็น factor nodes หรือไม่ใช้เป็น node ก็ได้

## Node Features

```text
return
momentum
volatility
volume_z
residual
```

## Output

GNN สกัด:

\[
z_i = GNN(X,A)
\]

เช่น:

```text
kbank_graph_emb_01
...
kbank_graph_emb_16
```

## Graph Construction

### Static sector graph

ง่ายและ stable

### Correlation graph

\[
A_{ij}
=
1[Corr(i,j)>\tau]
\]

### k-NN graph

เชื่อม k assets ที่ correlation ใกล้สุด

### Dynamic graph

rebuild ทุก rolling window

## Critical Warning

ถ้าสร้าง correlation graph จาก full dataset:

**leakage**

ต้องสร้าง graph ด้วย training / trailing data เท่านั้น

## ข้อดี

- capture cross-stock relationships
- useful เมื่อ universe ใหญ่
- natural representation ของ sector/correlation

## ข้อเสีย

- overkill สำหรับ 2 stocks
- graph instability
- correlation edge ≠ causal relationship
- complexity สูง

## When to Use

ใช้เมื่อมี:

```text
20–100+ stocks
```

ดีกว่าใช้เมื่อมีเพียง 2 assets

## References

1. Qian et al. (2024), *MDGNN: Multi-Relational Dynamic Graph Neural Network for Comprehensive and Dynamic Stock Investment Prediction*  
   https://arxiv.org/abs/2402.06633

2. Fanshawe et al. (2026), *Forecasting Equity Correlations with Hybrid Transformer Graph Neural Network*  
   https://arxiv.org/abs/2601.04602

---

# 13. Technique 11 — Topological Data Analysis (TDA) / Persistent Homology

## สถานะ

**Research Frontier**

## Recommendation

⭐⭐ — Optional research experiment

## แนวคิด

ตลาดบางช่วงมี geometric / regime structure ที่ traditional statistics อาจไม่จับ

workflow:

```text
Time Series
    │
    ▼
Sliding Window / Takens Embedding
    │
    ▼
Point Cloud
    │
    ▼
Persistent Homology
    │
    ▼
Persistence Diagram
    │
    ▼
Topological Features
```

## Possible Outputs

```text
total_persistence_H0
total_persistence_H1
max_lifetime_H1
persistent_entropy
betti_0
betti_1
```

## Example

สร้าง delay embedding:

\[
X_t=
[
r_t,
r_{t-\tau},
r_{t-2\tau}
]
\]

แล้วสร้าง point cloud จาก trailing window

## Hyperparameters

- window size
- embedding dimension \(m\)
- delay \(\tau\)
- homology dimension
- distance metric

## ข้อดี

- captures non-linear geometric structure
- potentially useful regime feature
- orthogonal to standard TA

## ข้อเสีย

- computational cost
- difficult interpretation
- parameter sensitive
- research evidence ยังจำกัด
- easy to data-mine

## Leakage Risk

ต่ำถ้า trailing window

## Overfitting Risk

สูงจาก hyperparameter search

## Recommended Use

ไม่ใช้เป็น main feature set

ใช้เป็น 2–6 regime features เพื่อทดสอบ incremental value

## References

1. de Jesus Jr., Fernández-Navarro & Carbonero-Ruz (2025), *Enhancing financial time series forecasting through topological data analysis*  
   https://link.springer.com/article/10.1007/s00521-024-10787-x

2. *Topological Data Analysis for Financial Time Series Forecasting: A Persistent Homology Approach* (2026)  
   https://www.sciencedirect.com/science/article/pii/S1877050926011865

---

# 14. Technique 12 — Automated Alpha Mining / Symbolic Regression / LLM Factor Search

## สถานะ

**Research Frontier / Active 2025–2026**

## Recommendation

⭐⭐½

## แนวคิด

แทนที่มนุษย์ออกแบบ factor:

\[
Alpha=
f(Open,High,Low,Close,Volume)
\]

ระบบค้นหาสูตรเอง

ตัวอย่าง operator space:

```text
Add
Subtract
Multiply
Divide
Rank
Delay
RollingMean
RollingStd
RollingCorr
RollingMin
RollingMax
```

candidate:

\[
Alpha=
Rank(
Corr(Return,Volume,12)
)
/
Volatility_{24}
\]

## วิธีค้นหา

- Genetic Programming
- Symbolic Regression
- Reinforcement Learning
- Monte Carlo Tree Search
- LLM-generated formulas
- LLM + backtest feedback loop

## Output

สูตร factor ที่ interpretable เช่น:

```text
alpha_001
alpha_002
...
```

## ข้อดี

- scalable feature discovery
- interpretable ถ้า symbolic
- discover nonlinear formulas

## ข้อเสียที่สำคัญที่สุด

### Multiple Testing / Backtest Overfitting

ถ้าทดลอง 1,000,000 formulas:

โดยบังเอิญย่อมมีบางสูตรที่ Sharpe / IC สูง

ถึงไม่มี alpha จริง

นี่คือความเสี่ยงอันดับหนึ่ง

## Required Safeguards

ต้องมี:

1. train
2. validation
3. untouched final test
4. walk-forward
5. complexity penalty
6. correlation pruning
7. minimum economic rationale
8. stability across regimes
9. stability across KBANK/ADVANC หรือ peer assets
10. correction for multiple comparisons หากทำ search ใหญ่

## Complexity Penalty

score:

\[
Score =
IC_{val}
-
\lambda Complexity
\]

หรือ penalize:
- operator count
- tree depth
- constants
- excessive windows

## Recommended Search Space

สำหรับโปรเจกต์นี้ควรจำกัด operators:

```text
return
mean
std
rank
corr
residual
ratio
difference
```

ไม่ควรเปิด search space ใหญ่เกินไป

## Reference

Cao et al. (2025), *Chain-of-Alpha: Unleashing the Power of Large Language Models for Alpha Mining in Quantitative Trading*  
https://arxiv.org/abs/2508.06312

---

# 15. Bonus — Microstructure / Order Flow Imbalance (ถ้ามีข้อมูล)

## สถานะ

**Mature สำหรับ intraday / high-frequency**

## Recommendation

⭐⭐⭐⭐⭐ ถ้ามี Bid/Ask / Trades / Order Book

## ข้อจำกัด

ถ้ามีเพียง OHLCV bars จะสร้าง OFI จริงไม่ได้

## Mid Price

\[
Mid_t
=
\frac{Bid_t+Ask_t}{2}
\]

## Spread

\[
Spread_t
=
Ask_t-Bid_t
\]

normalized:

\[
SpreadPct_t
=
\frac{Ask_t-Bid_t}{Mid_t}
\]

## Order Book Imbalance

\[
OBI_t
=
\frac{Q^{bid}_t-Q^{ask}_t}
{Q^{bid}_t+Q^{ask}_t}
\]

## Order Flow Imbalance

OFI สรุปการเปลี่ยนแปลง supply/demand ที่ best bid / ask

ใช้ได้ดีสำหรับ short-horizon price impact

## Output

```text
spread_pct
obi
ofi
depth_imbalance
trade_imbalance
microprice
```

## Caution

Data synchronization และ exchange timestamps สำคัญมาก

## Reference

Cont, Kukanov & Stoikov, *The Price Impact of Order Book Events*, Journal of Financial Econometrics  
https://doi.org/10.1093/jjfinec/nbt003

---

# 16. Feature Extraction ที่แนะนำเฉพาะ KBANK

## Tier A — Must Have

```text
# Own return
ret_1
ret_3
ret_6
ret_12

# Volatility
vol_6
vol_12
vol_24
atr_pct
range_vol

# Volume
volume_z_12
volume_z_24
relative_volume_same_time

# Market
set_ret_1
set_ret_3
set50_ret_3

# Sector
bank_ret_1
bank_ret_3
bank_ret_6

# Relative
kbank_minus_bank_1
kbank_minus_bank_3
kbank_minus_set_3

# Residual
residual_market_bank
residual_mom_6
residual_vol_24

# Time
time_sin
time_cos
bar_in_session
```

## Tier B — Add Next

```text
rolling_beta_bank
rolling_corr_bank
peer_bank_mean
peer_bank_dispersion
rolling_pca_1
rolling_pca_2
wavelet_return_d1
wavelet_return_d2
wavelet_return_a2
```

## Tier C — Research

```text
signature_level2_*
autoencoder_latent_*
cpc_embedding_*
```

---

# 17. Feature Extraction ที่แนะนำเฉพาะ ADVANC

## Tier A — Must Have

```text
# Own return
ret_1
ret_3
ret_6
ret_12

# Volatility
vol_6
vol_12
vol_24
atr_pct
range_vol

# Volume
volume_z_12
volume_z_24
relative_volume_same_time

# Market
set_ret_1
set_ret_3
set50_ret_3

# Sector
ict_ret_1
ict_ret_3
ict_ret_6

# Relative
advanc_minus_ict_1
advanc_minus_ict_3
advanc_minus_set_3

# Residual
residual_market_ict
residual_mom_6
residual_vol_24

# Time
time_sin
time_cos
bar_in_session
```

## Tier B — Add Next

```text
rolling_beta_ict
rolling_corr_ict
true_ret_1
true_ret_3
ict_peer_dispersion
rolling_pca_1
rolling_pca_2
wavelet_return_d1
wavelet_return_d2
wavelet_return_a2
```

## Tier C — Research

```text
signature_level2_*
autoencoder_latent_*
cpc_embedding_*
```

---

# 18. Same-Time Intraday Normalization

หนึ่งใน feature ที่ควรมีสำหรับ 10-minute data

Volume เวลาเปิดตลาดกับกลางวันมี distribution คนละแบบ

ดังนั้น:

```text
volume / rolling_mean(last 20 bars)
```

อาจไม่ ideal

ให้เปรียบเทียบ bar เวลาเดียวกันในหลายวันก่อน

\[
RelativeVolume_{d,b}
=
\frac{
V_{d,b}
}{
Mean(V_{d-1:b},...,V_{d-N:b})
}
\]

ตัวอย่าง:

```text
ADVANC 10:20 วันนี้
```

เทียบกับ:

```text
ADVANC 10:20 ของ 20 วันก่อน
```

ไม่ใช่เทียบกับ 14:30 วันเดียวกัน

## Features

```text
relative_volume_same_time_20d
return_z_same_time_20d
volatility_z_same_time_20d
range_z_same_time_20d
```

นี่เป็น feature extraction แบบ seasonality-adjusted ที่มีประโยชน์มากกับ intraday

---

# 19. Causal Wavelet Implementation Pattern

ตัวอย่าง conceptual implementation:

```python
import numpy as np
import pywt

def causal_wavelet_features(x, window=64, wavelet="db4", level=3):
    out = []

    for t in range(window - 1, len(x)):
        segment = np.asarray(x[t-window+1:t+1])

        coeffs = pywt.wavedec(
            segment,
            wavelet=wavelet,
            level=level
        )

        cA = coeffs[0]
        details = coeffs[1:]

        feat = {
            "wave_a_mean": np.mean(cA),
            "wave_a_std": np.std(cA),
        }

        for j, d in enumerate(details, 1):
            feat[f"wave_d{j}_energy"] = np.sum(d**2)
            feat[f"wave_d{j}_std"] = np.std(d)

        out.append(feat)

    return out
```

### Important

code นี้เป็น pattern เชิงแนวคิด

ต้องตรวจ:
- boundary mode
- coefficient indexing
- alignment กับ timestamps
- missing bars
- session boundaries

ก่อนใช้ production research

---

# 20. PCA Implementation Pattern

```python
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA

# TRAIN ONLY
scaler = StandardScaler()
X_train_scaled = scaler.fit_transform(X_train)

pca = PCA(n_components=3)
Z_train = pca.fit_transform(X_train_scaled)

# VALIDATION / TEST
X_val_scaled = scaler.transform(X_val)
Z_val = pca.transform(X_val_scaled)
```

ห้าม:

```python
X_all_scaled = scaler.fit_transform(X_all)
Z_all = PCA(...).fit_transform(X_all)
```

แล้วค่อย split

---

# 21. Residualization Implementation Pattern

```python
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

def rolling_residual(
    df,
    target="stock_ret",
    factors=("set_ret", "sector_ret"),
    window=48,
    alpha=1.0
):
    result = pd.Series(index=df.index, dtype=float)

    for t in range(window - 1, len(df)):
        sub = df.iloc[t-window+1:t+1].dropna()

        if len(sub) < window * 0.8:
            continue

        X = sub[list(factors)].values
        y = sub[target].values

        model = Ridge(alpha=alpha)
        model.fit(X, y)

        x_t = X[-1:]
        y_hat = model.predict(x_t)[0]

        result.iloc[t] = y[-1] - y_hat

    return result
```

---

# 22. Autoencoder Research Pattern

```text
Input 50 features
       │
       ▼
Dense 32
       │
       ▼
Dense 12  ← latent representation
       │
       ▼
Dense 32
       │
       ▼
Reconstruct 50
```

ทดลอง:

```text
latent_dim ∈ {6, 12, 16}
```

ไม่ควร sweep:

```text
latent_dim = 2..100
```

โดยดู test ซ้ำ

---

# 23. Path Signature Research Pattern

Input window:

```text
24 bars
×
4 channels
```

channels:

```text
time
residual_return
volume_z
volatility
```

ทดลอง:

```text
signature level = 2
```

ก่อน

ถ้า incremental OOS value ชัด ค่อยลอง level 3

---

# 24. Ablation Experiment Plan

นี่เป็นส่วนสำคัญที่สุดของการพิสูจน์ว่า feature extraction มีประโยชน์จริง

## Model A — Raw Baseline

```text
normalized OHLCV
time
```

## Model B — Quant Core

```text
A
+
returns
momentum
volatility
volume-normalized
```

## Model C — Market Context

```text
B
+
SET
SET50
sector
relative return
```

## Model D — Residual

```text
C
+
market residual
sector residual
rolling beta
```

## Model E — PCA

```text
D
+
rolling PCA components
```

## Model F — Wavelet

```text
D
+
causal wavelet features
```

## Model G — Signature

```text
D
+
path signature
```

## Model H — AE

```text
D
+
autoencoder latent
```

## Model I — CPC

```text
D
+
CPC embeddings
```

## Model J — Combined

ใช้เฉพาะ feature groups ที่ ablation พิสูจน์แล้วว่ามี incremental value

---

# 25. Metrics สำหรับประเมิน Feature Extraction

อย่าดู feature importance อย่างเดียว

## Regression Metrics

### MAE

\[
MAE
=
\frac{1}{N}
\sum|y_i-\hat y_i|
\]

### RMSE

\[
RMSE
=
\sqrt{
\frac{1}{N}
\sum(y_i-\hat y_i)^2
}
\]

### \(R^2\)

สำหรับ return prediction อาจติดลบได้และไม่ใช่เรื่องผิดปกติ

---

## Quant Signal Metrics

### Information Coefficient

\[
IC
=
Corr(\hat y,y)
\]

### Rank IC

Spearman correlation ระหว่าง prediction กับ realized return

### Directional Accuracy

\[
DA
=
P(sign(\hat y)=sign(y))
\]

---

## Stability Metrics

ควรดู metric แยกตาม:

- year
- quarter
- volatility regime
- morning / afternoon
- KBANK vs ADVANC
- bull / bear / sideways
- high-volume vs low-volume

Feature ที่ดีควรมี value แบบ **stable** ไม่ใช่ดีเฉพาะช่วงเดียว

---

# 26. Feature Quality Metrics

ประเมินแต่ละ feature:

## 26.1 Missing Rate

\[
MissingRate
\]

## 26.2 Variance

feature ที่แทบ constant ไม่มีประโยชน์

## 26.3 Correlation / Redundancy

ถ้า:

\[
Corr(f_i,f_j)>0.98
\]

อาจพิจารณาตัดหนึ่งตัว

## 26.4 IC

\[
Corr(feature_t, futureReturn_t)
\]

ต้องวัด **เฉพาะ train/validation**

## 26.5 IC Stability

ดู IC รายเดือน / ราย quarter

## 26.6 Turnover

feature signal เปลี่ยนเร็วแค่ไหน

สำคัญถ้าต้องนำไป trade จริง

## 26.7 Regime Stability

feature ใช้งานได้ทุก regime หรือเฉพาะบางช่วง

---

# 27. Feature Selection ที่แนะนำ

## Stage 1 — Remove Obviously Bad Features

ตัด:
- missing สูง
- zero variance
- duplicate
- exact deterministic copies

## Stage 2 — Correlation Pruning

เช่น threshold:

```text
0.95–0.99
```

อย่าตัด aggressive เกินไปเพราะ tree model handle correlation ได้บางส่วน

## Stage 3 — OOS Importance

ใช้:
- permutation importance
- SHAP stability
- LightGBM gain
- linear coefficient stability

แต่ต้องทำบน validation ไม่ใช่ final test

## Stage 4 — Group Ablation

สำคัญกว่า individual feature ranking

เช่น:

```text
remove all wavelet features
```

แล้วดู performance drop

ดีกว่า:

```text
feature X importance = 0.0031
```

เพียงอย่างเดียว

---

# 28. Leakage Checklist

ก่อน training ต้องตรวจทุก feature

## Price / Return

- [ ] ใช้ข้อมูลไม่เกินเวลา t
- [ ] shift ถูกทิศ
- [ ] target ไม่ถูก merge กลับเข้า feature

## Rolling

- [ ] trailing window
- [ ] ไม่มี `center=True`
- [ ] ไม่มี future fill

## Market / Sector

- [ ] timestamp aligned
- [ ] ไม่มี look-ahead merge
- [ ] missing bar handling ถูกต้อง

## PCA

- [ ] fit train only
- [ ] scaler fit train only

## Wavelet

- [ ] trailing-window transform
- [ ] ไม่มี full-series denoising
- [ ] boundary handling reviewed

## Autoencoder / CPC / JEPA

- [ ] pretrain train-only
- [ ] future test data ไม่เข้า representation training

## Graph

- [ ] edge construction train-only / trailing
- [ ] correlation matrix ไม่ใช้ future

## TDA

- [ ] point cloud จาก trailing window

## Feature Selection

- [ ] selection ไม่มี final test information

---

# 29. Computational Cost

ประมาณเชิงสัมพัทธ์

| Technique | CPU | GPU | Memory | Engineering Complexity |
|---|---:|---:|---:|---:|
| Rolling Factors | Low | No | Low | Low |
| Residualization | Low-Med | No | Low | Low |
| Relative Features | Low | No | Low | Low |
| PCA | Low | No | Low | Low |
| Rolling PCA | Med | No | Low | Med |
| Wavelet | Med | No | Low | Med |
| Path Signature | Med-High | Optional | Med | Med |
| Autoencoder | Med | Helpful | Med | Med |
| CPC | High | Recommended | Med-High | High |
| JEPA | High | Recommended | High | High |
| GNN | High | Recommended | High | High |
| TDA | Med-High | No | High | High |
| Alpha Mining | Potentially Very High | Optional | Variable | Very High |

---

# 30. Recommendation Matrix สำหรับ ~40,000 Intraday Bars

| Technique | Do Now | Later | Skip for now | Reason |
|---|:---:|:---:|:---:|---|
| Rolling Factors | ✅ | | | strongest baseline |
| Relative Features | ✅ | | | simple + economic |
| Residualization | ✅ | | | high relevance |
| Same-time normalization | ✅ | | | intraday specific |
| PCA | ✅ | | | low cost |
| Causal Wavelet | ✅ | | | useful multi-scale test |
| Path Signature L2 | | ✅ | | interesting + manageable |
| Autoencoder | | ✅ | | compare with PCA |
| CPC | | ✅ | | data borderline |
| JEPA | | | ✅ | frontier / effort high |
| GNN | | | ✅ | universe too small |
| TDA | | | ✅ | research novelty |
| Alpha Mining | | ✅ | | only after validation framework mature |

---

# 31. Recommended Development Roadmap

## Phase 0 — Data Integrity

ก่อน feature extraction:

```text
OHLCV consistency
timestamp
session calendar
corporate actions
missing bars
duplicate bars
price adjustment
volume source differences
```

---

## Phase 1 — Quant Core

สร้าง:

```text
return
momentum
volatility
range
volume-normalized
time-of-day
market
sector
relative
```

เป้าหมาย:

> baseline ที่ clean และ causal

---

## Phase 2 — Residual / Factor Structure

เพิ่ม:

```text
rolling beta
market residual
sector residual
peer residual
PCA
```

---

## Phase 3 — Multi-scale Extraction

ทดลอง:

```text
causal wavelet
```

บน:
- returns
- residual returns

---

## Phase 4 — Path Structure

ทดลอง:

```text
signature level 2
```

---

## Phase 5 — Representation Learning

ทดลอง:

```text
PCA baseline
vs
Autoencoder
vs
CPC
```

ถ้า AE/CPC ไม่ชนะ PCA OOS ให้หยุด

---

## Phase 6 — Frontier Research

เฉพาะเมื่อมีเวลา:

```text
JEPA
TDA
Alpha Mining
```

---

# 32. Recommended Final Architecture

```text
                    MARKET DATA
                        │
        ┌───────────────┼─────────────────┐
        │               │                 │
   KBANK/ADVANC         SET          BANK / ICT
        │               │                 │
        └───────────────┼─────────────────┘
                        │
                        ▼
              Causal Preprocessing
                        │
          ┌─────────────┼─────────────┐
          │             │             │
       Returns       Volume        Volatility
          │             │             │
          └─────────────┼─────────────┘
                        │
                        ▼
              Quant Feature Core
                        │
      ┌─────────────────┼──────────────────┐
      │                 │                  │
 Residualization      PCA            Causal Wavelet
      │                 │                  │
      └─────────────────┼──────────────────┘
                        │
                        ▼
                  Feature Store
                        │
                 ┌──────┴──────┐
                 │             │
             XGBoost          ANN
                 │             │
                 └──────┬──────┘
                        │
                        ▼
                Future Log Return
```

Experimental:

```text
Past Sequence
     │
     ├── Autoencoder
     └── CPC
           │
           ▼
     latent embeddings
           │
           ▼
 concatenate core factors
```

---

# 33. Practical Recommendation: จำนวน Features

อย่าตั้งเป้าว่า:

> ต้องมี feature เยอะที่สุด

ตั้งเป้าว่า:

> feature แต่ละกลุ่มเพิ่ม OOS information หรือไม่

เริ่ม:

```text
30–50 core features
```

เพิ่ม residual / PCA / wavelet:

```text
50–80 features
```

หลัง pruning:

```text
30–70 final features
```

ไม่จำเป็นต้องได้ 200–500 features

---

# 34. Recommended Experiments Table

| ID | Core | Residual | PCA | Wavelet | Signature | AE | CPC |
|---|---:|---:|---:|---:|---:|---:|---:|
| E0 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| E1 | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| E2 | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| E3 | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| E4 | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ | ❌ |
| E5 | ✅ | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ |
| E6 | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ |
| E7 | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ |
| E8 | Best groups only | | | | | | |

ทุก experiment ใช้:
- split เดียวกัน
- model family เดียวกัน
- random seeds เดียวกัน
- hyperparameter budget ใกล้กัน

เพื่อให้ comparison ยุติธรรม

---

# 35. Decision Rule

Feature extraction technique จะถูกเก็บไว้เมื่อ:

1. validation MAE/RMSE ดีขึ้น
2. IC ดีขึ้นหรือ stable ขึ้น
3. improvement เกิดมากกว่า 1 regime
4. improvement ไม่หายเมื่อเปลี่ยน random seed
5. ไม่เพิ่ม leakage risk ที่ควบคุมไม่ได้
6. complexity คุ้มกับ incremental gain

ตัวอย่าง:

```text
Wavelet
RMSE improves 0.4%
IC improves 0.001
runtime ×5
unstable across folds
```

=> ไม่คุ้ม

แต่:

```text
Residualization
RMSE improves 2.1%
IC improves consistently
runtime +5%
stable across both stocks
```

=> เก็บ

---

# 36. สิ่งที่ไม่แนะนำ

## 36.1 Indicator Explosion

เช่น:

```text
RSI_5
RSI_6
...
RSI_50

EMA_5
EMA_6
...
EMA_100
```

โดยไม่มี hypothesis

## 36.2 Full-Series Denoising

เช่น wavelet filter ทั้ง 5 ปีแล้วค่อย split

## 36.3 Random Train/Test Split

ทำลาย temporal realism

## 36.4 Feature Search บน Final Test

final test ต้อง untouched

## 36.5 Deep Architecture ใหญ่เกินข้อมูล

Transformer/JEPA/GNN ใหญ่ ๆ ไม่เหมาะกับ ~40k bars ถ้าไม่มี pretraining universe ที่ใหญ่กว่า

## 36.6 Predict Raw Price แล้วสรุปว่าแม่น

ต้องเทียบกับ naive:

\[
\hat P_{t+h}=P_t
\]

เสมอ

---

# 37. Minimal Recommended Stack

หากเวลาจำกัดที่สุด ให้ทำแค่นี้:

```text
1. returns / candle geometry
2. volatility
3. same-time normalized volume
4. SET + sector returns
5. relative returns
6. rolling residualization
7. rolling PCA
8. causal wavelet on residual returns
```

แล้วใช้:

```text
LightGBM / XGBoost
```

เป็น benchmark

ก่อน ANN

---

# 38. Suggested Repository Structure

```text
features/
├── base/
│   ├── returns.py
│   ├── candle.py
│   ├── volatility.py
│   └── volume.py
│
├── context/
│   ├── market.py
│   ├── sector.py
│   ├── peers.py
│   └── residual.py
│
├── extraction/
│   ├── pca.py
│   ├── wavelet.py
│   ├── signatures.py
│   ├── autoencoder.py
│   ├── cpc.py
│   └── tda.py
│
├── validation/
│   ├── leakage.py
│   ├── ablation.py
│   └── feature_quality.py
│
└── registry.py
```

---

# 39. Feature Registry Example

ทุก feature ควรมี metadata

```yaml
name: kbank_residual_ret_48
group: residual
source:
  - KBANK
  - SET
  - BANK
lookback: 48
future_data: false
fit_required: true
transform_fit_scope: rolling
expected_missing: 47
version: 1.0.0
```

Wavelet:

```yaml
name: residual_wavelet_d2_energy
group: wavelet
input: residual_return
window: 64
wavelet: db4
level: 3
causal: true
fit_required: false
version: 1.0.0
```

ช่วย audit leakage ได้ง่ายมาก

---

# 40. Reference List

## Core Quant / ML

### Gu, Kelly & Xiu — Empirical Asset Pricing via Machine Learning

พบว่า nonlinear ML มีประโยชน์ใน asset pricing และ dominant predictive signals หลักรวม momentum, liquidity และ volatility

- Review of Financial Studies  
  https://doi.org/10.1093/rfs/hhaa009
- NBER version  
  https://www.nber.org/papers/w25398

---

## Microsoft Qlib

Qlib มี benchmark feature sets เช่น Alpha158 และ Alpha360 ซึ่งแสดงแนวคิด handcrafted quant features เทียบกับ raw sequential features

- Repository  
  https://github.com/microsoft/qlib
- Benchmark / Alpha158 / Alpha360  
  https://github.com/microsoft/qlib/blob/main/examples/benchmarks/README.md

---

## Wavelet

### Wavelet-enhanced multimodel framework for stock market forecasting (2025)

https://www.sciencedirect.com/science/article/pii/S2214845025002108

### Wavelet / noise reduction in financial forecasting (2026)

https://www.sciencedirect.com/science/article/pii/S0952197625034219

---

## Autoencoder

### Supervised Autoencoder MLP for Financial Time Series Forecasting (2024)

https://arxiv.org/abs/2404.01866

---

## Contrastive Predictive Coding

### Representation Learning for Financial Time Series Forecasting (2024)

Krymski, Bilokon & Davison

https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4950195

---

## JEPA

### Fin-JEPA: Joint-Embedding Predictive Representation Learning for Financial Time Series (2026)

Official implementation:

https://github.com/cedricwyh/fin-jepa

---

## Path Signatures

### Signature Methods in Finance: An Introduction with Computational Applications (2026)

Springer Finance

https://link.springer.com/book/10.1007/978-3-031-97239-3

---

## Graph Neural Networks

### MDGNN (2024)

https://arxiv.org/abs/2402.06633

### Forecasting Equity Correlations with Hybrid Transformer Graph Neural Network (2026)

https://arxiv.org/abs/2601.04602

---

## Topological Data Analysis

### Enhancing financial time series forecasting through topological data analysis (2025)

https://link.springer.com/article/10.1007/s00521-024-10787-x

### Persistent Homology Approach (2026)

https://www.sciencedirect.com/science/article/pii/S1877050926011865

---

## Automated Alpha Mining

### Chain-of-Alpha (2025)

https://arxiv.org/abs/2508.06312

---

## Microstructure

### Cont, Kukanov & Stoikov — The Price Impact of Order Book Events

https://doi.org/10.1093/jjfinec/nbt003

---

# 41. Final Recommendation

สำหรับ **KBANK + ADVANC, 10-minute, dataset ระดับประมาณ 40,000 bars** ลำดับที่เหมาะสมที่สุดคือ:

```text
1. Quant rolling factors
2. Same-time intraday normalization
3. Market / sector relative features
4. Rolling residualization
5. PCA / rolling latent factors
6. Causal Wavelet
7. Path Signature
8. Autoencoder
9. CPC
10. Frontier methods only if time remains
```

Core research thesis ที่ควรยึด:

> **Feature extraction ที่ดีไม่ได้วัดจากความซับซ้อนของสมการ แต่จาก incremental out-of-sample information ที่มันเพิ่มให้โมเดลโดยไม่สร้าง leakage**

ดังนั้นคำถามที่ควรถามทุกครั้งไม่ใช่:

> “Feature นี้ใหม่แค่ไหน?”

แต่คือ:

> “เมื่อเพิ่ม feature group นี้เข้าไปแล้ว ผล OOS ดีขึ้นอย่างเสถียรหรือไม่ และคุ้มกับ complexity ที่เพิ่มขึ้นหรือเปล่า?”

---

## Recommended Next Step

หลังเอกสารนี้ ขั้นต่อไปควรสร้าง **Feature Specification / Feature Registry** จริงของ KBANK และ ADVANC โดยกำหนดสำหรับทุก feature:

```text
feature_name
formula
data_source
lookback
minimum_history
causal_check
normalization
fit_required
expected_range
missing_policy
version
```

จากนั้นค่อย implement feature pipeline เพื่อให้ทุก model ใช้ feature definition ชุดเดียวกันและสามารถทำ ablation ได้ reproducibly.
