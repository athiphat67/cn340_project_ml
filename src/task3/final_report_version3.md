# Final Report — Task 3 Development v3

**ระบบ Machine Learning สำหรับทำนาย official SET closing price ของ KBANK และ ADVANC ด้วย Closing-gap**

| รายการ | รายละเอียด |
|---|---|
| รุ่นรายงาน | Development v3 |
| วันที่ตัดข้อมูลรายงาน | 3 กันยายน 2026 |
| ตลาดและเขตเวลา | Stock Exchange of Thailand (SET), `Asia/Bangkok` |
| ความถี่ผลลัพธ์ | 1 ราคาต่อหุ้นต่อวันทำการ |
| Cutoff ปกติ | `15:59:00` โดยต้องส่งผลสำเร็จก่อน `16:00:00` |
| หุ้นในขอบเขต | `KBANK`, `ADVANC` |
| Target | Arithmetic closing-gap: official raw close ลบราคาล่าสุดที่ใช้ได้ก่อน cutoff |
| หลักฐานประเมินที่เปิดแล้ว | Development OOF 510 วันต่อหุ้น |
| หลักฐานที่ยังปิด | `S2_SEALED` 242 วัน (`2025-08-26`–`2026-08-25`) |
| คำตัดสินปัจจุบัน | **No-Go สำหรับ Production; Go สำหรับขั้น Sealed Confirmation** |

> รายงานนี้แยก “ผลที่วัดแล้ว” ออกจาก “สถาปัตยกรรมที่กำหนดไว้แต่ยังไม่ implement” อย่างชัดเจน
> ตัวเลขผลโมเดลทั้งหมดในรายงานมาจาก OOF development artifacts และไม่ได้ใช้ข้อมูล
> `S2_SEALED` หรือ blind window ในการเลือกโมเดล

> **ขอบเขตเวลา:** รายงานยึด version-specific v3 contract ที่กำหนด cutoff `15:59` ขณะที่
> project-level `README.md` และ `configs/default.yaml` ยังระบุเวลามาตรฐาน `15:45`
> ความต่างนี้ต้องผ่าน cross-team approval และแก้ source of truth ให้ตรงกันก่อน production

---

## 1. Executive Summary

**วัตถุประสงค์:** สรุปภาพรวมระดับสูงเพื่อให้ผู้บริหารและทีมตัดสินใจได้ทันทีว่าระบบพร้อมใช้งานจริงหรือไม่

Task 3 v3 ทำนายราคาปิดอย่างเป็นทางการของ SET สำหรับ `KBANK` และ `ADVANC` ในวันเดียวกัน
โดย freeze ชุดข้อมูล ณ cutoff แล้วให้โมเดลเรียนเฉพาะส่วนต่างระหว่างราคาปิดจริงกับราคาล่าสุดที่ใช้ได้
ก่อน cutoff (Closing-gap) ระบบแยกการฝึก การเลือกโมเดล การให้คะแนน และคำตัดสินตามหุ้น
เพื่อไม่ให้พฤติกรรมของสินทรัพย์หนึ่งกลบอีกสินทรัพย์หนึ่ง

### 1.1 ผล Development ที่สำคัญ

| Symbol | Development champion | Training history | Features | OOF N | B0 RMSE (บาท) | Champion RMSE (บาท) | ลด RMSE | $R^2_{OS}$ เทียบ B0 | Paired 95% CI | สถานะ |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| ADVANC | `C08/B` Ridge (`alpha=10`) | SETSMART-only | FS1, 32 ตัว | 510 | 1.2430 | **1.1839** | 0.0591 (4.75%) | **9.28%** | [4.62%, 14.24%] | `DEV_ELIGIBLE` / frozen champion |
| KBANK | `C15/A` Extra Trees (500 trees) | Full history | FS3, 45 ตัว | 510 | 0.5173 | **0.4827** | 0.0346 (6.70%) | **12.94%** | [7.62%, 18.25%] | `DEV_ELIGIBLE` / frozen champion |

ทั้งสอง champion ลด cumulative squared error เมื่อเทียบกับ `B0_RW` และมีขอบล่างของ paired
bootstrap CI สูงกว่าศูนย์ ผลยังเป็นบวกครบทั้ง 3 time-series folds และยังเป็นบวกเมื่อตัด fold
ที่ดีที่สุดออก จึงผ่านเกณฑ์ development ที่ลงทะเบียนล่วงหน้า

อย่างไรก็ตาม ผลไม่ได้ชนะ baseline ในทุกมิติ: MAE ของ ADVANC แทบเท่ากับ B0
(`0.8850` เทียบ `0.8843` บาท) และ MAE ของ KBANK สูงกว่า B0 (`0.3715` เทียบ `0.3608` บาท)
ข้อได้เปรียบจึงเป็นข้อได้เปรียบภายใต้ squared loss/RMSE ที่ระบบเลือกไว้ ไม่ใช่หลักฐานว่าโมเดล
ชนะใน “วันทั่วไป” หรือทุก metric

### 1.2 คำตัดสิน Go / No-Go

| ชั้นการตัดสิน | สถานะ | เหตุผล |
|---|---|---|
| เดินหน้าจาก Development ไป Sealed Confirmation | **GO** | champion ถูก freeze แล้ว, OOF skill เป็นบวก, hard gates และ negative controls ผ่าน |
| ใช้ ML champion ใน Production/Blind deployment ทันที | **NO-GO** | `confirm-predict`, `confirm-score` และ `deploy-predict` ยังไม่ implement; `S2_SEALED` ยังไม่เปิด; ยังไม่มี end-to-end latency benchmark และ 5-day dry run |
| Safe action หากต้องส่งราคาก่อนระบบพร้อม | **ใช้ `B0_RW`** | เป็น comparator และ operational fallback ที่กำหนดล่วงหน้า: ส่งราคาล่าสุดที่ใช้ได้ก่อน cutoff |

**บทสรุป:** Development v3 แสดงสัญญาณ predictive skill ที่น่าเชื่อถือพอให้ลงทุนต่อ แต่ยังไม่ใช่
หลักฐาน production readiness คำตัดสินรวม ณ วันที่รายงานจึงเป็น **No-Go สำหรับ Production**
จนกว่าจะผ่าน sealed confirmation, operational dry run, latency SLA และ fail-safe rehearsal ครบ
ตาม [Definition of Done](versions3/docs/03_protocol_task3_v3.md#125-definition-of-done)

---

## 2. Business Logic & Market Mechanics

**วัตถุประสงค์:** ตีกรอบกลไกตลาดและเงื่อนไขธุรกิจที่ระบบต้องปฏิบัติตาม เพื่อให้ราคาออกก่อนกำหนด
โดยไม่อ่านข้อมูลที่เกิดหลัง cutoff

### 2.1 Cutoff timeline

```text
15:40              15:50              15:59        16:00          16:30        16:35–16:40
  |                  |                  |             |              |               |
เปิดแท่ง 10m     แท่งปิดสมบูรณ์      Freeze F_t    Deadline       Pre-close       T3 random close
  |__________________|                  |< 1 นาที >|                 |____ ATC auction ____|
         L_t                             ส่ง prediction                 official SET close
```

- วันปกติใช้ cutoff $c_t=15{:}59{:}00$ และ deadline `16:00:00` เป็นขอบแบบ exclusive
- กฎทั่วไปนิยามดังสมการต่อไปนี้

$$
c_t=\min\left(15{:}59{:}00,\;\operatorname{scheduled\_close}(t)-10\text{ นาที}\right)
$$

- cutoff ต้องมาจาก session-schedule registry ที่ทราบล่วงหน้า ไม่ derive จากแท่งราคาของวันนั้น
- ใช้ได้เฉพาะแท่งที่ `bar_end <= c_t` เท่านั้น `timestamp` เป็นเวลาเปิดแท่งจึงใช้แทน `bar_end`
  ไม่ได้
- ในวันปกติ แท่งสุดท้ายที่ใช้ได้มี `timestamp=15:40` และ `bar_end=15:50`; แท่ง `15:50`
  ปิดเวลา `16:00` จึงเลย cutoff
- ช่วงที่โมเดลต้องพยากรณ์จริงเริ่มจากราคา ณ 15:50 ไปถึง official close ที่สุ่มช่วง 16:35–16:40
  หรือประมาณ 45–50 นาที

SET ระบุว่าช่วง pre-close เริ่ม 16:30 และ T3 เป็นเวลาปิดที่สุ่มระหว่าง 16:35–16:40
([SET Trading Hours](https://www.set.or.th/th/market/information/trading-procedure/trading-hours))
ดังนั้นข้อมูลจากช่วงนี้เป็นอนาคตเมื่อเทียบกับ cutoff และห้ามเป็น feature

### 2.2 ATC และการเกิดราคาปิด

ในช่วง pre-close คำสั่งยังไม่ถูกจับคู่ต่อเนื่อง แต่สะสมเข้าสู่ auction และจับคู่ครั้งเดียวเมื่อถึง
เวลาสุ่ม T3 ราคาปิดถูกเลือกจากชุดคำสั่งที่ถูกต้องตามหลัก auction โดยมุ่งให้เกิดปริมาณจับคู่สูงสุด
แล้วใช้กฎ tie-break ของ SET ตามลำดับ
([SET Opening and Closing Price Calculation](https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation))

คำสั่ง ATC คือคำสั่งซื้อหรือขายที่ราคาปิด ส่งได้ในช่วง pre-close และส่วนที่จับคู่ไม่ได้จะถูกยกเลิก
ตามเงื่อนไข FAK
([SET Order Types](https://www.set.or.th/en/market/information/trading-procedure/order-types))
ผลเชิงโมเดลคือราคา ณ 15:50 ไม่จำเป็นต้องเท่าราคาปิด เพราะ order imbalance และคำสั่งใหม่ใน auction
ยังเปลี่ยน clearing price ได้หลังข้อมูลถูก freeze แล้ว

### 2.3 ความแตกต่างระหว่าง KBANK และ ADVANC

| ประเด็น | KBANK | ADVANC | ผลต่อการออกแบบ |
|---|---|---|---|
| กลุ่มธุรกิจ | ธนาคารพาณิชย์ | โทรคมนาคม | ห้าม pool target หรือ metric; fit คนละโมเดล |
| Feature แบบ peer | ใช้ BBL/KTB เป็น bank peers ใน F2 | ไม่มี peer family ที่อนุมัติ | KBANK champion ใช้ FS3; ADVANC champion หยุดที่ FS1 |
| Champion | Extra Trees, non-linear | Ridge, linear regularized | algorithm และ preprocessing แยกต่อหุ้น |
| Training history ที่ชนะ | Model A: Silver + Gold | Model B: Gold เท่านั้น | ข้อมูลเก่า generalize ต่างกันตามสินทรัพย์ |
| ขนาด B0 RMSE บน OOF | 0.5173 บาท | 1.2430 บาท | ห้ามเทียบ RMSE บาทข้ามหุ้นเพื่อบอกว่าหุ้นใด “ง่ายกว่า” โดยไม่ดู tick/ระดับราคา |
| Tick บน OOF champion | 0.50 บาททั้ง 510 วัน | 0.50 บาท 10 วัน, 1.00 บาท 500 วัน | metric หน่วย tick ต้องแยก band และคำนวณแบบ dynamic |

ข้อมูลยังมี structural break ของ session schedule วันที่ `2024-03-25` จาก regime A ไป B
จำนวนแท่งและเวลาเปิดภาคบ่ายเปลี่ยน จึงบันทึก `session_schedule_v` และรายงานผลแยก regime
เพื่อไม่ให้การเปลี่ยนเวลาซื้อขายถูกตีความเป็น predictive signal โดยไม่ตั้งใจ

---

## 3. Data Engineering & Feature Pipeline

**วัตถุประสงค์:** อธิบายที่มา การตัดรอบ การทำความสะอาด และการสร้าง feature แบบ point-in-time
โดยป้องกัน data leakage

### 3.1 แหล่งข้อมูลและบทบาท

| Input | แหล่ง/ไฟล์ที่ pin | บทบาท |
|---|---|---|
| I1 | ADVANC 10m point-in-time snapshot | Intraday OHLC ก่อน cutoff |
| I2 | KBANK 10m point-in-time snapshot | Intraday OHLC ก่อน cutoff |
| I3 | `master_prices_v1_1.parquet` | Daily raw/unadjusted label; SETSMART เป็น Gold, Yahoo เป็น Silver |
| I4 | Corporate-action ledger | XD/event flag และปรับ overnight feature โดยอ่านผ่าน bounded loader |
| I5 | Official holiday calendar | แยกวันทำการ/วันหยุด |
| I6–I7 | BBL/KTB 10m point-in-time snapshot | Peer features สำหรับ KBANK เท่านั้น |

ทุก input, registry, code revision, environment และ artifact สำคัญถูก pin ด้วย SHA-256 ใน
[`frozen_task3_v3.yaml`](versions3/configs/frozen_task3_v3.yaml) และ run manifest
เพื่อให้ตรวจ lineage และ replay ได้

### 3.2 ลำดับการสร้างข้อมูล

1. อ่าน calendar และ session schedule จาก registry ที่ประกาศไว้ก่อนวันทำนาย
2. คำนวณ $c_t$ จาก `trade_date` และ schedule เท่านั้น
3. ตัดแท่งด้วย `bar_end <= c_t` และตัด `session=closing_label` แบบ hard gate
4. หา forecast origin $L_{s,t}$ จากแท่งล่าสุดที่ผ่านเงื่อนไข โดยไม่ hard-code ตำแหน่งแถว
5. ตรวจ completeness เทียบ expected grid ของ regime และ lag สูงสุด 6 แท่ง
6. สร้าง feature จากข้อมูลที่เหลือหลัง cutoff filter เท่านั้น
7. Join official close เป็น label หลังสร้าง information set แล้ว; label วันเดียวกันห้ามเข้า feature
8. ภายในแต่ละ fit block ให้ fit scaler/PCA/โมเดลจาก training partition เท่านั้น แล้วค่อย score
   prediction window

ความเสี่ยง leakage สูงมากเพราะ `closing_label` ในไฟล์ 10m เท่ากับ official daily close 100%
ในช่วง Gold ของทั้งสองหุ้น การกรองด้วย `groupby().last()` หรือ `timestamp <= 16:00`
จึงทำให้โมเดลอ่านเฉลยได้ทันที v3 ป้องกันด้วย cutoff-first construction, explicit session ban,
future perturbation tests และ feature-edge timestamps

### 3.3 กลุ่ม Feature

นิยามทั้งหมดในหัวข้อนี้ถอดจาก normative registry
[`03a_feature_registry_task3_v3.md`](versions3/docs/03a_feature_registry_task3_v3.md)
และตรวจลำดับ/จำนวนกับ
[`feature_registry.yaml`](versions3/docs/feature_registry.yaml) โดยใช้รูปแบบสมการเดียวกับเอกสารต้นทาง

#### 3.3.1 สัญลักษณ์ที่ใช้ในสูตร

| สัญลักษณ์ | ความหมาย |
|---|---|
| $B_t$ | เซตของแท่ง 10 นาทีในวัน $t$ ที่ผ่าน cutoff และ quality gates เรียงตาม `bar_end` |
| $n_t=\lvert B_t\rvert$ | จำนวนแท่งที่ใช้ได้จริงใน $B_t$ |
| $o_\tau,h_\tau,l_\tau,c_\tau$ | ราคา open, high, low และ close ของแท่งลำดับ $\tau$ |
| $\tau^*$ | แท่งสุดท้ายที่ใช้ได้ก่อน cutoff |
| $L_t=c_{\tau^*}$ | forecast origin หรือราคาฐานล่าสุดก่อน cutoff |
| $r_\tau=\ln(c_\tau/c_{\tau-1})$ | log return ระหว่างแท่ง 10 นาที |
| $O_t$ | ราคาเปิดของแท่งแรกใน session ซื้อขายของวัน $t$ |
| $H_d,\Lambda_d$ | ราคาสูงสุดและต่ำสุดจากแท่งที่ผ่าน cutoff ของวัน $d$ |
| $P_d$ | official raw SET closing price ของวัน $d$ |
| $\delta_d$ | เงินปันผลต่อหุ้นที่ขึ้น XD วัน $d$; เป็นศูนย์เมื่อไม่ใช่วัน XD |
| $\rho_d$ | adjusted daily log return; สำหรับวันปัจจุบันใช้ $L_t$ แทน $P_t$ |
| $\ell_d=\sum_{u\le d}\rho_u$ | adjusted cumulative log-price path |
| $g_d=\ln(P_d/L_d)$ | historical relative closing gap; ใช้ได้เฉพาะ $d\le t-1$ |
| $\Pi=\{\mathrm{BBL},\mathrm{KTB}\}$ | peer basket แบบ equal weight ของ KBANK |

Adjusted return ที่ใช้สร้าง multi-day features นิยามเป็น

$$
\rho_d=\ln\!\left(\frac{P_d+\delta_d}{P_{d-1}}\right),\quad d\le t-1,
\qquad
\rho_t=\ln\!\left(\frac{L_t+\delta_t}{P_{t-1}}\right)
$$

#### 3.3.2 Feature-set composition ที่ใช้จริง

| Feature set | องค์ประกอบ | ADVANC | KBANK | บทบาทในการทดลอง |
|---|---|---:|---:|---|
| `FS0` | F0 + F0C | 11 | 11 | fixed control set |
| `FS1` | FS0 + F1 | **32 (champion ใช้จริง)** | 32 | own-price information set |
| `FS2` | FS1 + F2 | ใช้ไม่ได้ | 40 | เพิ่ม bank-peer features สำหรับ KBANK |
| `FS3` | FS1 + F3 / FS2 + F3 | 37 | **45 (champion ใช้จริง)** | full information set |

ดังนั้นรายการด้านล่างครอบคลุม union ทั้ง 45 features ที่ champion อย่างน้อยหนึ่งตัวใช้จริง:
ADVANC ใช้ลำดับ 1–32 (F0, F0C, F1) ส่วน KBANK ใช้ครบลำดับ 1–45
(F0, F0C, F1, F2, F3)

#### 3.3.3 F0 — Core control features (5 ตัว)

| ชื่อ / Feature ID | สูตรเชิงโค้ด | สมการ | Lookback | หน้าที่ |
|---|---|---|---|---|
| Overnight return — `f0_ret_prev_open` | `log((O + div_t) / P[-1])` | $\ln\!\big((O_t+\delta_t)/P_{t-1}\big)$ | ข้ามคืน 1 วัน | วัดการ reprice จากข่าวนอกเวลาระหว่างราคาปิดเมื่อวานกับราคาเปิดวันนี้ |
| Open-to-origin return — `f0_ret_open_L` | `log(c[-1] / O)` | $\ln(L_t/O_t)$ | ทั้งวันถึง $\tau^*$ | วัดทิศทางราคาที่สะสมตั้งแต่เปิดตลาดถึง forecast origin |
| 30-minute return — `f0_ret_30m` | `log(c[-1] / c[-4])` | $\ln(L_t/c_{\tau^*-3})$ | 3 แท่ง | จับ momentum สดที่สุดก่อนช่วงพยากรณ์ |
| Intraday range — `f0_range_intraday` | `(h.max() - l.min()) / c[-1]` | $\big(\max_\tau h_\tau-\min_\tau l_\tau\big)/L_t$ | ทั้งวันถึง $\tau^*$ | วัดช่วงแกว่งและระดับความไม่แน่นอนของวันเทียบกับราคาปัจจุบัน |
| Intraday realized volatility — `f0_rv_intraday` | `sqrt((r**2).sum()) / sqrt(n)` | $\sqrt{\sum_\tau r_\tau^2}/\sqrt{n_t}$ | ทั้งวันถึง $\tau^*$ | วัด realized volatility ต่อแท่งโดย normalize จำนวนแท่งข้าม session regime |

#### 3.3.4 F0C — Calendar, session and quality controls (6 ตัว)

| ชื่อ / Feature ID | สูตรเชิงโค้ด | สมการ | Lookback | หน้าที่ |
|---|---|---|---|---|
| Day-of-week sine — `f0c_dow_sin` | `sin(2*pi*dow/5)` | $\sin(2\pi\,\mathrm{dow}_t/5)$ | วันปัจจุบัน | encode weekday seasonality แบบเป็นวงรอบ |
| Day-of-week cosine — `f0c_dow_cos` | `cos(2*pi*dow/5)` | $\cos(2\pi\,\mathrm{dow}_t/5)$ | วันปัจจุบัน | ใช้คู่กับ sine เพื่อหลีกเลี่ยงขอบเทียมระหว่างวันศุกร์กับวันจันทร์ |
| Number of bars — `f0c_n_bars` | `len(c)` | $n_t$ | วันปัจจุบัน | บอกจำนวนแท่งที่สังเกตได้จริงและเป็น proxy ของความสมบูรณ์ข้อมูล |
| Origin lag in bars — `f0c_L_lag_bars` | `expected_bar - last_bar` | $\tau^{\mathrm{expected}}-\tau^*$ | ไม่เกิน 6 แท่ง | บอกว่า forecast origin เก่ากว่าตำแหน่งที่คาดไว้กี่แท่ง |
| XD indicator — `f0c_is_xd` | `int(is_xd[t])` | $\mathbb{1}[\mathrm{XD}_t]$ | วันปัจจุบัน | แยกวันที่ pricing basis และ flow ได้รับผลจากการขึ้น XD |
| Corporate-action window flag — `f0c_ca_window_open` | `int(any(xd_unknown[t-60:t]))` | $\mathbb{1}\!\big[\exists d\in[t-60,t]:\texttt{XD\_UNKNOWN}_d\big]$ | 61 วัน | ระบุว่า daily feature ในหน้าต่างอาจถูก impute เพราะข้อมูล corporate action ไม่ครบ |

#### 3.3.5 F1 — Own-price multi-horizon state (21 ตัว)

| ชื่อ / Feature ID | สูตรเชิงโค้ด | สมการ | Lookback | หน้าที่ |
|---|---|---|---|---|
| One-bar return — `f1_ret_1b` | `log(c[-1] / c[-2])` | $r_{\tau^*}$ | 1 แท่ง | จับ bid-ask bounce และ short-horizon reversal ล่าสุด |
| Six-bar return — `f1_ret_6b` | `log(c[-1] / c[-7])` | $\ln(L_t/c_{\tau^*-6})$ | 6 แท่ง | วัด momentum ช่วง 60 นาทีท้ายก่อน forecast origin |
| Twelve-bar return — `f1_ret_12b` | `log(c[-1] / c[-13])` | $\ln(L_t/c_{\tau^*-12})$ | 12 แท่ง | วัด momentum ระยะประมาณ 2 ชั่วโมง |
| Twelve-bar trend slope — `f1_slope_12b` | `polyfit(arange(12), log(c[-12:]), 1)[0]` | $\widehat b$ จาก $\ln c_{\tau^*-11+i}=a+bi+\epsilon_i$ | 12 แท่ง | วัดอัตราการเคลื่อนของ log-price ต่อแท่งเพื่อ extrapolate แนวโน้ม |
| Twelve-bar trend fit — `f1_trend_r2_12b` | `1 - ss_res / ss_tot` | $R^2=1-\dfrac{\sum_i(\ln c_i-\widehat a-\widehat b i)^2}{\sum_i(\ln c_i-\overline{\ln c})^2}$ | 12 แท่ง | วัดความสะอาดของ trend เพื่อบอกว่าควรเชื่อ slope มากเพียงใด |
| Intraday location — `f1_loc_day` | `(c[-1]-l.min()) / (h.max()-l.min())` | $\dfrac{L_t-\Lambda_t}{H_t-\Lambda_t}$ | ทั้งวันถึง $\tau^*$ | ระบุตำแหน่งราคาปัจจุบันในช่วง high-low ของวัน |
| Twelve-bar z-score — `f1_z_12b` | `(c[-1]-mean(c[-12:])) / std(c[-12:])` | $\dfrac{L_t-\mu_{12}}{\sigma_{12}}$ | 12 แท่ง | วัดการยืดออกจากค่ากลางระยะสั้นเพื่อจับ mean-reversion pressure |
| Six-bar realized volatility — `f1_rv_6b` | `sqrt(sum(r[-6:]**2) / 6)` | $\sqrt{\tfrac16\sum_{i=0}^{5}r_{\tau^*-i}^2}$ | 6 แท่ง | วัดความผันผวนสดใน 60 นาทีล่าสุด |
| Intraday volatility ratio — `f1_rv_ratio` | `f1_rv_6b / f0_rv_intraday` | $\sigma_6/\sigma_{n_t}$ | 6 แท่ง / ทั้งวัน | บอกว่าความผันผวนกำลังเร่งขึ้นหรือคลายลงเทียบกับทั้งวัน |
| Five-day adjusted momentum — `f1_dret_5d` | `rho_t + rho[-4:].sum()` | $\sum_{u=t-4}^{t}\rho_u$ | 5 วัน | วัด momentum หรือ reversal ระดับสัปดาห์โดยรวม partial day ปัจจุบัน |
| Twenty-two-day adjusted momentum — `f1_dret_22d` | `rho_t + rho[-21:].sum()` | $\sum_{u=t-21}^{t}\rho_u$ | 22 วัน | วัด momentum ระดับเดือนและสถานะของ closing flow |
| Sixty-day adjusted momentum — `f1_dret_60d` | `rho_t + rho[-59:].sum()` | $\sum_{u=t-59}^{t}\rho_u$ | 60 วัน | วัด trend ระดับไตรมาสซึ่งเป็น regime ของสัญญาณระยะสั้น |
| Five-day daily volatility — `f1_dvol_5d` | `rho[-5:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-5}^{t-1}$ | 5 วัน | วัดระดับความผันผวนรายวันล่าสุด |
| Twenty-two-day daily volatility — `f1_dvol_22d` | `rho[-22:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-22}^{t-1}$ | 22 วัน | วัด volatility regime ฐานระดับเดือน |
| Daily volatility ratio — `f1_dvol_ratio` | `f1_dvol_5d / f1_dvol_22d` | $\mathrm{sd}_5/\mathrm{sd}_{22}$ | 22 วัน | เปรียบเทียบความผันผวนสัปดาห์ล่าสุดกับเดือนล่าสุด |
| Twenty-two-day price location — `f1_dloc_22d` | `(ell_t-ell22.min()) / (ell22.max()-ell22.min())` | $\dfrac{\ell_t-\min_{u\in[t-21,t]}\ell_u}{\max_{u\in[t-21,t]}\ell_u-\min_{u\in[t-21,t]}\ell_u}$ | 22 วัน | วัดตำแหน่งราคาในช่วงหนึ่งเดือนเพื่อจับ anchoring effect |
| Five-day Parkinson volatility — `f1_parkinson_5d` | `sqrt(sum(log(H[-5:]/Lo[-5:])**2) / (4*log(2)*5))` | $\sqrt{\dfrac{1}{4\ln2}\cdot\dfrac15\sum_{u=t-5}^{t-1}\!\left(\ln\dfrac{H_u}{\Lambda_u}\right)^2}$ | 5 วัน | ประมาณ volatility จาก high-low range ซึ่งใช้ข้อมูลมากกว่า close-to-close |
| Previous-day high-low range — `f1_dhl_1d` | `(H[-1]-Lo[-1]) / P[-1]` | $(H_{t-1}-\Lambda_{t-1})/P_{t-1}$ | 1 วัน | ใช้ช่วงแกว่งเมื่อวานเป็น baseline ของสเกลวันนี้ |
| Previous closing gap — `f1_gap_lag1` | `g[-1]` | $\ln(P_{t-1}/L_{t-1})$ | 1 วัน | จับ persistence หรือ reversal ของ closing gap จากวันก่อน |
| Five-day mean closing gap — `f1_gap_ma5` | `g[-5:].mean()` | $\tfrac15\sum_{u=t-5}^{t-1}g_u$ | 5 วัน | วัด drift ระยะสั้นของ closing gap |
| Twenty-two-day closing-gap volatility — `f1_gap_sd22` | `g[-22:].std(ddof=1)` | $\mathrm{sd}\{g_u\}_{u=t-22}^{t-1}$ | 22 วัน | บอกสเกลธรรมชาติของ target ในหนึ่งเดือนล่าสุด |

สาม feature สุดท้ายสร้างจาก target ในอดีต จึงเป็นจุดเสี่ยง leakage สูงสุด: pipeline ต้อง materialize
$D_t$ ที่มีเฉพาะวัน $d\le t-1$ ก่อนคำนวณ และห้ามให้ $g_t$ หรือ $P_t$ เข้าสู่ feature matrix

#### 3.3.6 F2 — Bank peer and relative state (8 ตัว; KBANK เท่านั้น)

สำหรับ peer $j\in\Pi$ ให้ $L_t^{(j)}$ เป็น close ของแท่งสุดท้ายที่ผ่าน cutoff ของ KBANK และนิยาม
$\bar\rho_d^{\Pi}=\tfrac12\sum_{j\in\Pi}\rho_d^{(j)}$ โดย peer basket ใช้ BBL และ KTB
แบบ equal weight เท่านั้น

| ชื่อ / Feature ID | สูตรเชิงโค้ด | สมการ | Lookback | หน้าที่ |
|---|---|---|---|---|
| Peer intraday return — `f2_peer_ret_intraday` | `mean([log(Lj[-1]/Oj) for j in PI])` | $\tfrac12\sum_{j\in\Pi}\ln\!\big(L_t^{(j)}/O_t^{(j)}\big)$ | ทั้งวันถึง $\tau^*$ | วัด common bank demand ที่ทำให้ทั้งกลุ่มเคลื่อนในวันเดียวกัน |
| Five-day peer return — `f2_peer_dret_5d` | `mean([log(Lj[-1]/Lj[-6]) for j in PI])` | $\tfrac12\sum_{j\in\Pi}\ln\!\big(L_t^{(j)}/L_{t-5}^{(j)}\big)$ | 5 วัน | วัด momentum ของกลุ่มธนาคารระดับสัปดาห์ |
| Twenty-two-day peer return — `f2_peer_dret_22d` | `mean([log(Lj[-1]/Lj[-23]) for j in PI])` | $\tfrac12\sum_{j\in\Pi}\ln\!\big(L_t^{(j)}/L_{t-22}^{(j)}\big)$ | 22 วัน | วัด momentum กลุ่มธนาคารระดับเดือนและ sector rotation |
| Relative intraday return — `f2_rel_ret_intraday` | `f0_ret_open_L - f2_peer_ret_intraday` | $\ln(L_t/O_t)-\tfrac12\sum_{j\in\Pi}\ln\!\big(L_t^{(j)}/O_t^{(j)}\big)$ | ทั้งวันถึง $\tau^*$ | วัดว่า KBANK outperform หรือ underperform กลุ่มในวันนั้น |
| Peer dispersion — `f2_peer_disp` | `std([log(Lj[-1]/Oj) for j in PI], ddof=1)` | $\mathrm{sd}_{j\in\Pi}\ln\!\big(L_t^{(j)}/O_t^{(j)}\big)$ | ทั้งวันถึง $\tau^*$ | แยกว่า flow เป็น sector-wide move หรือ peer เคลื่อนไหวคนละทิศ |
| Sixty-day bank beta — `f2_beta_60d` | `cov(rho_L[-60:], rho_pi[-60:]) / var(rho_pi[-60:])` | $\widehat\beta=\dfrac{\widehat{\mathrm{Cov}}(\rho^L,\bar\rho^\Pi)}{\widehat{\mathrm{Var}}(\bar\rho^\Pi)}$ บน $d\in[t-60,t-1]$ | 61 วัน | วัดความไวของ KBANK ต่อ common bank factor |
| Sixty-day bank correlation — `f2_corr_60d` | `corrcoef(rho_L[-60:], rho_pi[-60:])[0,1]` | $\widehat\rho_{60}=\mathrm{Corr}(\rho^L,\bar\rho^\Pi)$ | 61 วัน | วัดความแน่นของความสัมพันธ์เพื่อบอกความน่าเชื่อถือของ beta |
| Idiosyncratic intraday residual — `f2_resid_intraday` | `f0_ret_open_L - f2_beta_60d * f2_peer_ret_intraday` | $\ln(L_t/O_t)-\widehat\beta\cdot\tfrac12\sum_{j\in\Pi}\ln\!\big(L_t^{(j)}/O_t^{(j)}\big)$ | ทั้งวัน + beta 61 วัน | แยกการเคลื่อนไหวเฉพาะตัวของ KBANK หลังหัก common factor |

ค่า $\widehat\beta$ และ $\widehat\rho_{60}$ fit จากวัน $d\le t-1$ เท่านั้น ส่วน peer intraday
ต้องถูกตัดด้วย $c_t$ ของ KBANK ไม่ใช่ cutoff ของ peer เอง

#### 3.3.7 F3 — Causal wavelet decomposition (5 ตัว)

F3 ใช้ intraday returns 16 ตัวสุดท้าย, wavelet `db2`, decomposition level $J=2$ และ
`mode='symmetric'` โดย input window ถูกตัดที่ $\tau^*$ ก่อนแปลง จึงไม่อ่านข้อมูลอนาคต:

$$
\{cA_2,cD_2,cD_1\}=\operatorname{DWT}_{J=2}
\!\left(\{r_\tau\}_{\tau=\tau^*-15}^{\tau^*}\right)
$$

$$
E_j=\sum_k cD_{j,k}^2,\qquad
E_A=\sum_k cA_{2,k}^2,\qquad
RE_j=\frac{E_j}{E_A+E_1+E_2}
$$

| ชื่อ / Feature ID | สูตรเชิงโค้ด | สมการ | Lookback | หน้าที่ |
|---|---|---|---|---|
| Final low-frequency coefficient — `f3_wav_a2_last` | `cA2[-1]` | $cA_2[K_A-1]$ | 16 แท่ง | แทน low-frequency trend ณ ปลายหน้าต่างหลังกรอง noise |
| Low-frequency slope — `f3_wav_a2_slope` | `polyfit(arange(len(cA2)), cA2, 1)[0]` | $\widehat b_{A2}=\operatorname{OLS\_slope}(cA_2)$ | 16 แท่ง | วัดทิศทางขององค์ประกอบความถี่ต่ำ |
| Detail-1 relative energy — `f3_wav_re_d1` | `sum(cD1**2) / E_total` | $RE_1=E_1/(E_A+E_1+E_2)$ | 16 แท่ง | วัดสัดส่วนพลังงานความถี่สูงสุดหรือ microstructure noise |
| Detail-2 relative energy — `f3_wav_re_d2` | `sum(cD2**2) / E_total` | $RE_2=E_2/(E_A+E_1+E_2)$ | 16 แท่ง | วัดการแกว่งย่านกลางประมาณ 40–80 นาที |
| Detail-1 roughness — `f3_wav_d1_std` | `cD1.std(ddof=1)` | $\mathrm{sd}(cD_1)$ | 16 แท่ง | วัดความหยาบของ path ในย่านความถี่สูงโดยไม่ปนกับ trend |

สำหรับ ADVANC ตาราง F3 เป็น feature ที่มีการทดลองใน FS3 แต่ไม่อยู่ใน champion; สำหรับ KBANK
F3 ทั้ง 5 ตัวอยู่ใน champion FS3 ส่วน $RE_A=1-RE_1-RE_2$ ไม่ถูกเพิ่มเป็น feature เพราะเป็น
linear combination ของสอง relative-energy features อยู่แล้ว

### 3.4 การทำความสะอาดและ Missing Data

- ไม่ forward-fill ราคา ทั้งภายในวันและข้ามวัน
- ไม่ winsorize, clip หรือ trim feature/target เพราะวัน gap ใหญ่และ ceiling/floor เป็นเหตุการณ์จริง
- ใช้ constant imputation ที่ลงทะเบียนไว้ล่วงหน้าเท่านั้น ไม่เรียนค่าทดแทนจาก validation/test
- StandardScaler และ PCA (เฉพาะ configuration ที่อนุญาต) fit ใหม่ด้วย training rows ของแต่ละ block
- แถวที่ feature ไม่สมบูรณ์ไม่ถูกนำไปฝึกโมเดล แต่ยังอยู่ใน evaluation ผ่าน common fallback
- `SHORT_SESSION_UNSCHEDULED` ต้อง fail closed ไป previous-close fallback เพราะราคาสุดท้ายของ session
  อาจเป็น official close แล้ว
- เก็บ flags เช่น `DATA_INCOMPLETE`, `L_lag_bars`, `XD_*`, `fallback_layer`, label source
  และ session regime สำหรับ slice analysis
- Core v3 ไม่ใช้ volume/tick-volume เพราะเป็น broker-reported และมี scale/regime caveat

### 3.5 Leakage และ Integrity Controls

Champion runs ผ่าน gate สำคัญ ได้แก่ contract/hash identity, cutoff assertion, feature invariance
เมื่อ perturb ข้อมูลหลัง cutoff, fit-scope isolation, time-split integrity, target/fallback parity,
forbidden-canary test และ future-perturbation test นอกจากนี้ `NC3_SHIFTED_TARGET` หมุน target
ภายใน training block 20 shifts ต่อหุ้น รวม 40 placebo runs แล้วไม่มี run ใดได้ $R^2_{OS}>0$
หรือผ่าน `DEV_ELIGIBLE` สนับสนุนว่าคะแนน champion ไม่ได้เกิดจากช่องทาง leakage ที่ตรวจไว้

---

## 4. Target Formulation & Post-Processing

**วัตถุประสงค์:** นิยาม target ทางคณิตศาสตร์ การแปลงกลับเป็นราคาส่ง และบทบาทของ Tick Size
ให้ตรงกับ protocol ที่ freeze แล้ว

### 4.1 Closing-gap target

ให้ $P_{s,t}$ เป็น official raw/unadjusted SET close และ $L_{s,t}$ เป็นราคาล่าสุดที่ใช้ได้ก่อน cutoff:

$$
y_{s,t}=P_{s,t}-L_{s,t}
$$

โมเดลประมาณ $\widehat y_{s,t}$ แล้วแปลงกลับเป็นราคา:

$$
\widehat P^{raw}_{s,t}=L_{s,t}+\widehat y_{s,t},
\qquad
\widehat P_{s,t}=\operatorname{round}_{2}(\widehat P^{raw}_{s,t})
$$

เหตุผลที่ใช้ Closing-gap แทนการทำนายระดับราคาโดยตรง:

- $L_{s,t}$ สรุปการเคลื่อนไหวส่วนใหญ่ของวันแล้ว ทำให้ target ตรงกับ horizon 45–50 นาทีที่เหลือ
- ป้องกันโมเดลได้คะแนนสูงเพียงเพราะเลียนแบบระดับราคาที่มี persistence สูง
- `B0_RW` มีนิยามง่ายและแข็งแรงคือ $\widehat y=0$ ทำให้ $R^2_{OS}$ วัด edge เหนือราคาล่าสุดจริง
- arithmetic gap ใช้หน่วยบาทตรงกับ unweighted squared loss และ `RMSE_raw` โดยไม่มี Jensen bias
  หรือ implicit price-level weighting จาก log transform
- ทั้ง $P$ และ $L$ ใช้ raw/unadjusted basis เดียวกัน วัน XD จึงไม่สร้าง dividend jump ใน target
  แต่ต้องจัดการ overnight features แยกต่างหาก

ราคาและ target คำนวณด้วย `Decimal` ก่อนแปลงเป็น `float64` ตอน fit/score เพื่อลดความคลาดเคลื่อน
จาก binary floating-point ที่ระดับสตางค์

### 4.2 Tick Size และราคาที่ส่ง

SET กำหนด minimum price movement ตามระดับราคา
([SET Trading Units, Tick Sizes and Price Limits](https://www.set.or.th/en/trading-units-tick-sizes-price-limits)):

| ระดับราคา (บาท) | Tick size (บาท) |
|---:|---:|
| < 2 | 0.01 |
| 2 ถึง < 5 | 0.02 |
| 5 ถึง < 10 | 0.05 |
| 10 ถึง < 25 | 0.10 |
| 25 ถึง < 100 | 0.25 |
| 100 ถึง < 200 | 0.50 |
| 200 ถึง < 400 | 1.00 |
| ≥ 400 | 2.00 |

v3 เลือก tick จาก $L_{s,t}$ แบบ dynamic เพื่อไม่อ่าน actual close แล้วคำนวณ diagnostic price:

$$
h_{s,t}=\operatorname{tick}(L_{s,t}),
\qquad
\widehat P^{snap}_{s,t}=h_{s,t}\cdot
\operatorname{round}\left(\frac{\widehat P^{raw}_{s,t}}{h_{s,t}}\right)
$$

**ราคาที่ส่งตาม v3 คือ raw price ปัดสองตำแหน่ง ไม่ใช่ snapped price** เพราะโจทย์เป็นการส่ง
numeric forecast ไม่ใช่คำสั่งซื้อขาย และสัญญาณที่คาดหวังมีขนาดต่ำกว่าครึ่ง tick การ snap ก่อนส่ง
สามารถลบ gain ของโมเดลและทำให้ model selection ถูกขับด้วย rounding noise ได้

อย่างไรก็ดี ระบบต้องเก็บทั้ง `predicted_close` และ `predicted_close_snap` พร้อมรายงาน RMSE/MAE
ในหน่วย tick, exact-tick และ within-one/two-tick accuracy หากนำผลไปใช้สร้างคำสั่งซื้อขายจริง
downstream execution layer ต้องใช้ราคา on-grid ตามกฎ SET แยกจาก submission contract นี้
และต้องผ่าน approval ใหม่ ห้ามเปลี่ยน post-processing ระหว่าง blind window

ไม่มีการ clip prediction ด้วย ceiling/floor หรือ percentile เพราะจะซ่อน error แทนการแก้โมเดล

---

## 5. Model Architecture & Training Strategy

**วัตถุประสงค์:** อธิบายเหตุผลในการแยกโมเดล อัลกอริทึม Loss Function และกลยุทธ์ฝึก/ปรับจูน

### 5.1 เหตุผลที่แยกโมเดลรายหุ้น

ระบบแยก estimator, preprocessing state, hyperparameters, feature set และ decision ต่อ symbol
เนื่องจาก closing-gap scale, session/price history, tick regime และ economic drivers ต่างกัน
การ pool หุ้นจะทำให้หุ้นที่ variance สูงกว่าครอบ squared loss และทำให้ใช้ peer features ของ KBANK
กับ ADVANC อย่างไม่มีเหตุผลทางเศรษฐศาสตร์ ผลจริงยืนยันการตัดสินนี้: ADVANC เลือก Ridge/FS1/Gold-only
แต่ KBANK เลือก Extra Trees/FS3/full-history

### 5.2 Model ladder ที่ทดลอง

| กลุ่ม | Config | บทบาท |
|---|---|---|
| Naive baseline | `C00` B0 random walk | Primary comparator และ operational fallback |
| Statistical baselines | `C01–C04` B1 drift, B2 OLS/F0 | ตรวจว่าค่าเฉลี่ย gap หรือ linear controls เพียงพอหรือไม่ |
| Regularized linear | `C05–C12` Ridge บน FS0–FS3 | ควบคุม variance ในข้อมูลขนาดเล็ก/feature correlated |
| Dimension reduction | `C13` PCA + Ridge | ทดสอบการบีบมิติแบบ train-only |
| Kernel | `C14` SVR RBF | จับ non-linearity แบบ smooth |
| Tree ensemble | `C15–C16` Extra Trees | จับ interaction/non-linearity โดยไม่ต้อง standardize |
| Boosting | `C17–C18` HistGradientBoosting | ทดสอบ additive non-linear learner |
| ANN | `C19` MLP `(32,16)` | ตอบ requirement ANN และทดสอบ neural candidate |

ADVANC มี 18 applicable configs เพราะ F2/FS2 เป็น bank-peer family จึงไม่ใช้ `C09–C10`;
KBANK รันครบ 20 configs ตามเพดานที่กำหนด

### 5.3 Champion specifications

| Symbol | Config | Algorithm | Parameters สำคัญ | Features | History | Preprocessing |
|---|---|---|---|---:|---|---|
| ADVANC | `C08/B` | Ridge | `alpha=10`, `fit_intercept=true`, `solver=svd` | 32 (FS1) | Gold/SETSMART-only | Constant imputation + train-block StandardScaler |
| KBANK | `C15/A` | Extra Trees Regressor | 500 trees, `max_features=1.0`, `min_samples_leaf=5`, `bootstrap=false`, `n_jobs=1` | 45 (FS3) | Silver+Gold/full-history | Constant imputation; ไม่ standardize |

### 5.4 Loss และการเลือก Hyperparameter

ทุก candidate เรียน arithmetic gap ด้วย unweighted mean squared error:

$$
\mathcal L_{s,b}=\frac{1}{|T_{s,b}|}
\sum_{t\in T_{s,b}}(y_{s,t}-\widehat y_{s,t})^2
$$

Model/feature/history combinations ถูก pre-register ก่อนเปิด OOF score และนับด้วย validation-access
ledger จำกัดไม่เกิน 20 specifications ต่อหุ้น ไม่มีการสุ่ม hyperparameter search หลังเห็นผล
แต่ละ specification refit 24 ครั้งตาม expanding walk-forward blocks โดย refit model และ learned
transforms ใหม่ทั้งหมด ใช้ seed ที่ derive จาก canonical run identity และ `base_seed=3403`

Champion เลือกจาก candidate ที่ผ่าน development eligibility เท่านั้น แล้วใช้ `RMSE_raw` ต่ำสุด
เป็น ranking criterion หากเท่ากันในช่วง $10^{-6}$ บาทจึงใช้ model-ladder/config ID เป็น tie-break
ครั้งนี้ไม่มี tie-break

MLP ไม่ถูกเลือก: $R^2_{OS}$ เท่ากับ `-106.32%` สำหรับ ADVANC และ `-284.30%` สำหรับ KBANK;
หลาย fit blocks ชน `max_iter=500` พร้อม training loss ต่ำ สอดคล้องกับ overfitting บน training block
ขนาดเล็ก ไม่ใช่เหตุผลให้ tune ซ้ำหลังเห็น OOF

---

## 6. Validation Framework & Evaluation Metrics

**วัตถุประสงค์:** วางกรอบประเมินที่เลียนแบบการใช้งานจริง รักษาลำดับเวลา และลดความเสี่ยง
จากการเลือกโมเดลบน noise

### 6.1 Data zones และการรักษา Test Seal

| Zone | ช่วงวันที่ | บทบาท | สถานะ ณ วันรายงาน |
|---|---|---|---|
| `S0_SILVER_TRAIN` | `2017-04-07`–`2020-12-30` | Training history ของ Model A; ห้ามใช้ score เลือก champion | ใช้เฉพาะ training |
| `S1_GOLD_DEV` | `2021-01-04`–`2025-08-25` | Walk-forward train + development validation | เปิด OOF แล้ว |
| `S2_SEALED` | `2025-08-26`–`2026-08-25` | Untouched confirmation 242 วัน | `SEALED_NEVER_OPENED` |
| `S3_DEAD_ZONE` | `2026-08-26`–`2026-09-25` | ไม่มี pinned label; ใช้เป็น feature history ได้แต่ห้าม fit | ยังประเมินไม่ได้ |
| `S4_BLIND` | `2026-09-26`–`2026-10-25` | Blind deployment | ยังไม่เริ่ม |

### 6.2 Expanding Walk-forward

Development OOF แบ่งเป็น 3 folds ลำดับเวลาอย่างละ 170 วัน:

| Fold | Validation | บทบาท |
|---|---|---|
| F1 | `2023-07-17`–`2024-03-22` | ภายใน session regime A |
| F2 | `2024-03-25`–`2024-12-04` | Regime transfer A → B |
| F3 | `2024-12-06`–`2025-08-25` | ภายใน regime B |

ใช้ embargo 22 วันทำการ, purge 0 วันเพราะ target horizon เป็นวันเดียวกัน และแบ่ง prediction
เป็น 24 fit blocks ต่อ specification แต่ละ block ทำนาย 16 หรือ 22 วัน การ train เป็น expanding window
และสิ้นสุดก่อนวันทำนาย 23 วัน ทำให้ development staleness อยู่ช่วง 23–44 วัน ใกล้กับ blind deployment
ที่คาดไว้ 23–45 วัน

ทุก block ต้องผ่าน as-of assertions: train end ก่อน prediction, ไม่มี key ซ้ำ/ทับกัน,
learned artifacts ไม่เกิน as-of timestamp, union ของ prediction windows เท่ากับ OOF 510 วันพอดี
และ Model A/B ใช้ validation dates ชุดเดียวกัน

### 6.3 Baselines

- `B0_RW`: $\widehat P=L$ — primary comparator และ safe fallback
- `B1_DRIFT`: ทำนาย historical mean arithmetic gap จาก training block
- `B2_OLS_F0`: OLS บน 5 core features พร้อม intercept โดยไม่ standardize/regularize

Candidate และ baseline ใช้ sample, cutoff, target, dates และ fallback override ชุดเดียวกัน
แล้วเปรียบเทียบ row-by-row ห้ามตัด intersection หลังเห็นว่าคีย์ไม่ตรง

### 6.4 Metrics

Primary metric ต่อ symbol คือ:

$$
RMSE_{raw}=\sqrt{\frac{1}{N}\sum_t(P_t-\widehat P_t)^2}
$$

Relative skill เทียบ B0 คือ:

$$
R^2_{OS}=1-\frac{\sum_t(P_t-\widehat P_t)^2}
{\sum_t(P_t-\widehat P^{B0}_t)^2}
$$

ชุด metric ประกอบด้วย MAE, median/P90/P95/max absolute error, Bias, MAPE บน price level,
Pearson/Spearman ของ predicted/actual gap, 3-class และ non-flat direction accuracy,
RMSE/MAE ในหน่วย tick, exact/within-one/within-two-tick accuracy, prediction coverage,
fallback rate และ mandatory slices ตาม fold/year/session/XD/data quality/staleness

### 6.5 Statistical safeguards

Candidate เป็น `DEV_ELIGIBLE` เมื่อครบทุกข้อ:

1. pooled $R^2_{OS}\ge2\%$;
2. ขอบล่าง paired 95% stationary-bootstrap CI มากกว่าศูนย์;
3. fold-level $R^2_{OS}>0$ อย่างน้อย 2 จาก 3 folds; และ
4. เมื่อตัด fold ที่ดีที่สุดออก pooled $R^2_{OS}$ ยังมากกว่าศูนย์

Bootstrap ใช้ 10,000 replications, expected block length 22 วัน และ resample แบบ paired/fold-local
เพื่อรักษา dependence และความยุติธรรมของการเทียบวันเดียวกัน Test `S2_SEALED` ไม่ใช้เลือกโมเดลใหม่:
หลัง champion ถูก freeze แล้วจึงสร้าง prediction ครบ 242 วัน, hash/lock ก่อนเปิด label และให้คะแนนครั้งเดียว

---

## 7. Experimental Results & Analysis

**วัตถุประสงค์:** แสดงผลทดลอง วิเคราะห์พฤติกรรมและตัวแปรสำคัญ และเจาะกรณีผิดพลาดรุนแรง
โดยไม่ตีความเกินขอบเขต Development OOF

### 7.1 ผลเปรียบเทียบ Candidate สำคัญ

| Symbol | Config | Model / Features / History | RMSE (บาท) | $R^2_{OS}$ | Development decision |
|---|---|---|---:|---:|---|
| ADVANC | C00 | B0 random walk | 1.2430 | 0.00% | Comparator |
| ADVANC | C04/B | OLS / F0 / Gold | 1.2153 | 4.42% | Baseline |
| ADVANC | **C08/B** | **Ridge / FS1 / Gold** | **1.1839** | **9.28%** | **DEV_CHAMPION** |
| ADVANC | C13/B | PCA + Ridge / FS3 / H* | 1.1908 | 8.23% | `DEV_ELIGIBLE` |
| ADVANC | C15/B | Extra Trees / FS3 / H* | 1.1871 | 8.79% | Runner-up |
| ADVANC | C19/B | MLP / FS3 / H* | 1.7854 | -106.32% | `NOT_SUPPORTED` |
| KBANK | C00 | B0 random walk | 0.5173 | 0.00% | Comparator |
| KBANK | C04/B | OLS / F0 / Gold | 0.5073 | 3.85% | Baseline |
| KBANK | C07/A | Ridge / FS1 / Full | 0.5008 | 6.30% | `DEV_ELIGIBLE` |
| KBANK | C13/A | PCA + Ridge / FS3 / H* | 0.4948 | 8.52% | `DEV_ELIGIBLE` |
| KBANK | **C15/A** | **Extra Trees / FS3 / Full** | **0.4827** | **12.94%** | **DEV_CHAMPION** |
| KBANK | C16/A | Extra Trees (`max_features=sqrt`) | 0.4860 | 11.76% | Runner-up |
| KBANK | C19/A | MLP / FS3 / H* | 1.0142 | -284.30% | `NOT_SUPPORTED` |

FS2/FS3 ช่วย KBANK แต่ไม่ช่วย ADVANC: bank-peer และ wavelet features เพิ่ม value ให้ KBANK
เมื่อใช้ tree interactions ขณะที่ ADVANC ให้ผลดีที่สุดด้วย FS1 และ Ridge ที่เรียบง่ายกว่า

### 7.2 Metric panel: Champion เทียบ B0

| Symbol / Model | RMSE raw | MAE | Bias | MAPE | Exact tick | Within 1 tick | Within 2 ticks | 3-class direction |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ADVANC B0 | 1.2430 | **0.8843** | -0.0118 | **0.3530%** | 36.08% | 81.37% | **94.90%** | 36.08% |
| ADVANC C08/B | **1.1839** | 0.8850 | 0.0080 | 0.3539% | **38.63%** | **81.57%** | 94.71% | **40.78%** |
| KBANK B0 | 0.5173 | **0.3608** | 0.0000 | **0.2553%** | **42.16%** | **88.24%** | 98.04% | 42.16% |
| KBANK C15/A | **0.4827** | 0.3715 | 0.0219 | 0.2632% | 41.57% | 87.45% | **98.24%** | **44.31%** |

การอ่านผลที่ถูกต้องคือ champion ลด penalty ของ error ใหญ่ตาม squared-loss objective
แต่ไม่ได้ลด absolute error เฉลี่ย การตัดสิน production จึงต้องยึดเกณฑ์ที่ pre-register ไว้
พร้อมเปิดเผย metric trade-off นี้ ไม่ควรเปลี่ยนไปเลือกโมเดลจาก MAE หลังเห็น OOF

ทั้งสอง champion สร้าง prediction ได้ครบ 510/510 OOF rows (coverage 100%) และไม่มี fallback
ใน OOF window นี้ อย่างไรก็ดี อัตรา fallback เท่ากับศูนย์ในข้อมูลย้อนหลังไม่ได้พิสูจน์ว่า live feed
จะไม่ล้ม จึงยังต้องทำ operational dry run

### 7.3 Feature Importance

ตารางนี้เป็น diagnostic ที่คำนวณสำหรับรายงานจาก fitted models ทั้ง 24 blocks ของ champion
ไม่ใช่ permutation importance บน sealed data และไม่ใช่หลักฐานเชิงเหตุ–ผล

**ADVANC — ค่าเฉลี่ย absolute coefficient หลัง standardization**

| Rank | Feature | Mean | ทิศทางเฉลี่ย | Sign คงที่ข้าม 24 blocks | ความหมายโดยย่อ |
|---:|---|---:|---:|---:|---|
| 1 | `f1_ret_1b` | 0.1623 | ลบ | 100% | short-horizon reversal จากแท่งล่าสุด |
| 2 | `f1_rv_6b` | 0.1607 | บวก | 100% | volatility สดก่อน blind window |
| 3 | `f0_ret_open_L` | 0.1155 | บวก | 100% | ทิศทางสะสมจากราคาเปิดถึง origin |
| 4 | `f1_loc_day` | 0.1118 | ลบ | 100% | ตำแหน่งราคาใกล้ high/low ของวัน |
| 5 | `f0_ret_30m` | 0.0989 | ลบ | 100% | momentum/reversal 30 นาที |
| 6 | `f0_rv_intraday` | 0.0963 | ลบ | 100% | realized volatility ทั้งวัน |
| 7 | `f1_rv_ratio` | 0.0857 | ลบ | 100% | volatility ระยะสั้นเทียบทั้งวัน |
| 8 | `f1_dvol_5d` | 0.0710 | ลบ | 100% | volatility regime ระดับสัปดาห์ |

**KBANK — ค่าเฉลี่ย model-native impurity importance ของ Extra Trees**

| Rank | Feature | Mean importance | SD ข้าม blocks | อยู่ Top 10 | ความหมายโดยย่อ |
|---:|---|---:|---:|---:|---|
| 1 | `f3_wav_a2_last` | 0.0651 | 0.0032 | 100% | low-frequency wavelet state ล่าสุด |
| 2 | `f1_ret_1b` | 0.0459 | 0.0017 | 100% | return แท่งล่าสุด |
| 3 | `f3_wav_a2_slope` | 0.0388 | 0.0018 | 100% | slope ของ low-frequency component |
| 4 | `f1_dloc_22d` | 0.0339 | 0.0017 | 100% | ตำแหน่งราคาในช่วง 22 วัน |
| 5 | `f0c_dow_sin` | 0.0310 | 0.0005 | 100% | weekday seasonality control |
| 6 | `f1_z_12b` | 0.0292 | 0.0020 | 83.3% | ระยะห่างจากค่าเฉลี่ย intraday 12 bars |
| 7 | `f1_dret_5d` | 0.0287 | 0.0009 | 95.8% | momentum ระดับสัปดาห์ |
| 8 | `f2_peer_ret_intraday` | 0.0286 | 0.0016 | 79.2% | common move ของ BBL/KTB |

ผล KBANK สนับสนุนว่าการแยก feature family ตามสินทรัพย์มีประโยชน์ แต่ impurity importance
สามารถ bias ไปหา feature ที่แบ่งค่าได้หลายทางและ feature ที่ correlated กัน จึงควรใช้เป็นคำอธิบาย
พฤติกรรม ไม่ใช่เกณฑ์ตัด feature หลังเห็นผล

### 7.4 Error Analysis

**วันผิดพลาดสูงสุดของ ADVANC**

| Date | Actual close | $L$ | Actual gap | Predicted gap | Absolute error | B0 absolute error |
|---|---:|---:|---:|---:|---:|---:|
| 2025-05-21 | 297.00 | 292.00 | +5.00 | -0.091 | **5.09** | 5.00 |
| 2024-10-03 | 270.00 | 266.00 | +4.00 | -0.015 | **4.01** | 4.00 |
| 2025-04-08 | 271.00 | 268.00 | +3.00 | -0.879 | **3.88** | 3.00 |
| 2025-03-21 | 268.00 | 265.00 | +3.00 | -0.791 | **3.79** | 3.00 |
| 2025-05-30 | 286.00 | 290.00 | -4.00 | -0.257 | **3.74** | 4.00 |

**วันผิดพลาดสูงสุดของ KBANK**

| Date | Actual close | $L$ | Actual gap | Predicted gap | Absolute error | B0 absolute error |
|---|---:|---:|---:|---:|---:|---:|
| 2025-04-10 | 152.00 | 154.00 | -2.00 | +0.049 | **2.05** | 2.00 |
| 2024-10-16 | 151.00 | 153.00 | -2.00 | -0.226 | **1.77** | 2.00 |
| 2025-03-21 | 164.00 | 162.00 | +2.00 | +0.297 | **1.70** | 2.00 |
| 2025-04-04 | 159.50 | 158.00 | +1.50 | -0.182 | **1.68** | 1.50 |
| 2024-06-19 | 124.50 | 123.00 | +1.50 | -0.128 | **1.63** | 1.50 |

ข้อค้นพบจาก row-level scores:

- P90 absolute error เท่ากับ 1.923 บาทสำหรับ ADVANC และ 0.790 บาทสำหรับ KBANK
- 10% วันที่ error สูงสุดสร้าง 54.8% ของ champion SSE ใน ADVANC และ 51.8% ใน KBANK
- วันกลุ่มดังกล่าวมี mean absolute actual gap 2.63 บาท (ADVANC) และ 1.02 บาท (KBANK)
  เทียบกับทั้งชุด 0.88 และ 0.36 บาทตามลำดับ แสดงว่า tail risk เกิดในวันที่ auction move ใหญ่
- Champion มี squared error ต่ำกว่า B0 เพียง 43.7% ของวันใน ADVANC และ 40.6% ใน KBANK
  แต่ชนะบน cumulative squared loss เพราะปรับขนาด error ในบางวันได้มากพอ
- หลายวันผิดพลาดสูงสุดเกิดจาก prediction shrink เข้าหาศูนย์หรือผิดทิศเมื่อ actual gap ใหญ่
  สะท้อน noise ที่เกิดหลัง cutoff และข้อจำกัดของ point forecast ในช่วง ATC
- Fold F3 อ่อนกว่าสอง fold แรก: $R^2_{OS}$ เท่ากับ 4.94% สำหรับ ADVANC และ 6.70% สำหรับ KBANK
  แม้ยังเป็นบวก จึงควรจับตา regime drift ใน sealed confirmation

---

## 8. Production Architecture, Latency & Fail-safes

**วัตถุประสงค์:** กำหนดกระบวนการ production ที่เสถียร ตรวจสอบย้อนหลังได้ และมี safe action
เมื่อข้อมูลหรือโมเดลขัดข้อง

### 8.1 สถาปัตยกรรมเป้าหมาย

```text
Market calendar + session registry + live 10m bars + frozen model
                              |
                    Pre-flight hash/freshness checks
                              |
                   Cutoff filter: bar_end <= c_t
                              |
                 Completeness + leakage sanity gates
                       /                 \
                  PASS                   FAIL
                   |                      |
             Build features          Fallback ladder
                   |                      |
             Per-symbol model              |
                   \______________________/
                              |
             raw 2-decimal + snapped diagnostic
                              |
           timestamp + model ID + SHA-256 + lock < 16:00
                              |
              Join official label only after publication
```

CLI contract ที่กำหนดไว้คือ `build` → `audit` → `develop` → `confirm-predict` →
`confirm-score` → `deploy-predict` แต่สามคำสั่งท้ายยังไม่ implement ณ วันรายงาน

### 8.2 Latency

ระบบมีเวลาไม่ถึง 60 วินาทีระหว่าง information freeze `15:59:00` และ deadline `16:00:00`
จึงควรกำหนด production SLO ที่เข้มกว่า deadline ข้อเสนอเริ่มต้นสำหรับการทดสอบคือ p95
end-to-end ไม่เกิน 30 วินาทีและเหลือเวลาอย่างน้อย 15 วินาทีสำหรับ fallback + durable write
ตัวเลขนี้เป็น **ข้อเสนอสำหรับอนุมัติใน v4 ไม่ใช่ SLO ที่ freeze แล้วใน v3**

หลักฐาน runtime ที่มีอยู่ยังเป็น development workload ไม่ใช่ live SLA:

| Run | งาน | เวลาที่บันทึก |
|---|---|---:|
| ADVANC `C08/B` | fit/predict 24 Ridge blocks + score/artifacts | 3.40 วินาที |
| KBANK `C15/A` | fit/predict 24 Extra Trees blocks + score/artifacts | 60.64 วินาที |

ตัวเลขนี้บอกเพียงว่าการคำนวณโมเดลทำได้บนเครื่อง development แต่ห้ามนำไปอ้างว่า production
ผ่าน 60 วินาที เพราะ live path ยังรวม data arrival, freshness check, feature build, I/O, hash/lock,
สองหุ้น และ failure handling อีกทั้ง production จะใช้โมเดลที่ fit ไว้แล้วมากกว่าการ refit 24 blocks
ต้อง benchmark คำสั่ง `deploy-predict` แบบ end-to-end อย่างน้อย 5 วันทำการก่อน Go-Live

### 8.3 Fallback hierarchy

| ชั้น | เงื่อนไข | ราคาที่ส่ง | Reason flag |
|---:|---|---|---|
| 1 | Feature completeness และ gates ผ่าน | ML champion | ไม่มี fallback flag |
| 2 | Model input ไม่พร้อม แต่มี $L_t$ ที่ปลอดภัย | $L_t$ | `FALLBACK_RW` |
| 3 | ไม่มี intraday origin ที่ปลอดภัย แต่มีราคาปิดวันก่อน | $P_{t-1}$ | `FALLBACK_PREVCLOSE` |
| 4 | ไม่มี official close/ไม่ใช่วันส่งตามกติกา | ไม่สร้าง prediction row | ไม่มี flag เพราะไม่มีแถว |

หาก sealed confirmation เป็น `INCONCLUSIVE`, `NOT_SUPPORTED` หรือ `INVALID` ให้ deploy
`B0_RW` ทั้ง specification แทน ML champion ตาม freeze record ห้ามใช้ S2 เลือก candidate ใหม่

### 8.4 Sanity checks ก่อนส่ง

1. **Calendar:** เป็นวันทำการและ session schedule มี authority ที่ยอมรับได้
2. **Freshness:** input มาถึงก่อน cutoff และทุกแท่งมี `bar_end <= c_t`
3. **Leakage:** ไม่มี `closing_label`, same-day official close หรือ feature edge หลัง cutoff
4. **Schema/lineage:** schema, input/config/model hashes และ symbol identity ตรง frozen manifest
5. **Completeness:** จำนวนแท่งผ่าน 80% ของ expected grid และ origin lag ไม่เกิน 6 bars
6. **Numeric:** $L$, feature vector และ prediction เป็น finite; ราคาเป็นบวก; raw result ปัด 2 ตำแหน่ง
7. **Tick diagnostic:** เลือก tick จาก $L$ แบบ dynamic และคำนวณ snapped value แยกคอลัมน์
8. **No masking:** ไม่ clip prediction เพื่อให้ดูอยู่ใน ceiling/floor หากผิดปกติให้ flag/incident
9. **Timing:** prediction timestamp และ durable lock ต้องเกิดก่อน `16:00:00`
10. **Immutability:** เขียน SHA-256, model version, cutoff และ fallback reason แล้วห้ามแก้ prediction
    หลังเห็น official close

Late/missing prediction, hash mismatch, manual intervention หรือ fallback ที่เกิดผิดปกติต้องบันทึก
ใน incident ledger และรวมในการรายงาน coverage ห้ามลบวันล้มเหลวออกเพื่อให้ metric ดูดีขึ้น

---

## 9. Limitations & Next-Step Roadmap

**วัตถุประสงค์:** เปิดเผยข้อจำกัดของ v3 และกำหนดงานที่ต้องเสร็จก่อน production รวมถึงทิศทาง v4

### 9.1 ข้อจำกัดของ Development v3

1. **ยังไม่มี untouched confirmation:** `S2_SEALED` 242 วันยังไม่ถูกเปิด จึงยังไม่มีหลักฐาน
   generalization นอก development OOF
2. **Production path ยังไม่ครบ:** `confirm-predict`, `confirm-score`, `deploy-predict` ยังไม่ implement
3. **ยังไม่มี latency SLA:** runtime ที่มีเป็น offline development ไม่ใช่ end-to-end live benchmark
4. **Cutoff ใช้ event-time proxy:** historical data มี `bar_end` แต่ไม่มีหลักฐาน arrival time จริง
   ณ 15:59; live pipeline ต้องตรวจ ingestion timestamp เพิ่ม
5. **ช่วงบอดยาว 45–50 นาที:** 10m bar ที่ปิด 16:00 ใช้ไม่ได้ ทำให้ไม่เห็นข้อมูล 10 นาทีสุดท้าย
   ก่อน pre-close และไม่เห็น order flow ใน ATC
6. **ไม่มี order-book/auction imbalance:** โมเดลใช้ OHLC-derived state จึงมองไม่เห็นแรงซื้อขาย
   ที่กำหนด clearing price โดยตรง
7. **Session registry ยังไม่มี point-in-time special-session source:** ไม่มี half-day entries
   และต้อง re-check ปฏิทิน SET ก่อน blind window
8. **ไม่มี halt/SP, ceiling/floor และ XR ledger ที่ตรวจสอบได้ครบ:** จึงรายงาน stress slices เหล่านี้
   ไม่ได้อย่างน่าเชื่อถือและห้ามเหมารวม `DATA_INCOMPLETE` ว่าเป็น halt
9. **ข้อมูล 10m มาจาก MT5/broker feed ไม่ใช่ official SET market-data feed:** ใช้ official SETSMART
   เฉพาะ label และ historical Gold period
10. **Metric trade-off:** champion ชนะ RMSE/$R^2_{OS}$ แต่ MAE ไม่ชนะ B0 และ KBANK tick-snapped
    diagnostics บางตัวแย่ลง จึงไม่ควรกล่าวว่า “แม่นกว่า baseline ทุกด้าน”
11. **Feature importance เป็น model-native diagnostic:** coefficient/impurity importance ไม่ใช่
    causal attribution และอาจบิดเบือนเมื่อ feature correlated กัน
12. **Tail risk ยังสูง:** มากกว่าครึ่งของ SSE มาจาก 10% วันที่ผิดพลาดสูงสุด และโมเดลมัก shrink
    gap ใหญ่เข้าหาศูนย์
13. **ANN ไม่เหมาะกับ sample/protocol ปัจจุบัน:** MLP overfit และแพ้ B0 มาก แม้ได้ทดลองตาม requirement
14. **Governance deviations ยังต้องปิด disposition:** มีเหตุการณ์อ่าน corporate-action metadata
    ข้าม bounded loader, commit cadence ของ validation ledger และการรัน NC3 หลัง freeze
    แม้ไม่มี sealed price/label รั่วและผลควบคุมผ่านแล้ว
15. **Cutoff contract ยังไม่ตรงกันทั้ง repository:** v3 ใช้ `15:59` แต่ project-level README/config
    ยังใช้ `15:45` จึงต้องอนุมัติและประกาศ authority เดียวก่อนนำไปรันจริง
16. **ขอบเขตแคบ:** ผลใช้กับ KBANK/ADVANC ภายใต้ regime และข้อมูลชุดนี้เท่านั้น ห้าม extrapolate
    ไปหุ้นอื่นหรือการส่งคำสั่งซื้อขายจริง

### 9.2 Roadmap สู่ v4

| Priority | งาน | Acceptance criterion |
|---|---|---|
| P0 | Implement `confirm-predict` | Fit R2 หนึ่งครั้ง, สร้าง prediction S2 ครบ 242 วัน, hash/lock ก่อน label และตรวจ reproducibility |
| P0 | Implement `confirm-score` | Verify locked hash ก่อน join label; รายงาน aggregate + staleness slices + paired CI; ตัดสิน `SUPPORTED/INCONCLUSIVE/NOT_SUPPORTED/INVALID` ครั้งเดียว |
| P0 | Reconcile cutoff contract | Owner/cross-team อนุมัติ `15:45` หรือ `15:59` และแก้ root config/docs กับ v3 ให้มี authority เดียว |
| P0 | ปิด governance incidents | Owner/reviewer disposition ถูกบันทึกครบโดยไม่แก้ immutable evidence |
| P0 | Implement `deploy-predict` และ R3 refit | ใช้ specification ที่ freeze เท่านั้น, fit ถึง `2026-08-25`, ไม่ retune จาก S2 |
| P0 | 5-day operational dry run | ครบทั้งสองหุ้น, prediction lock ก่อน 16:00 ทุกวัน, fallback/incident rehearsal ผ่าน |
| P0 | End-to-end latency benchmark | รายงาน p50/p95/max ของ fetch→validate→feature→predict→hash/lock และผ่าน SLO ที่อนุมัติ |
| P0 | Live data checks | ตรวจ arrival-time, freshness, schema drift และ calendar/special-session ก่อนทุก run |
| P1 | เพิ่ม point-in-time event ledgers | Half-day, halt/SP, XR, ceiling/floor เพื่อให้ fail-safe และ stress slices ตรวจสอบได้ |
| P1 | ลด blind window | ทดลอง 5m/1m bars ที่ผ่าน leakage contract เดิมเป็น pre-registered ablation |
| P1 | ปรับ tail robustness | ศึกษา regime-aware/robust/probabilistic forecasts โดย pre-register loss/metric ก่อนเห็นผล |
| P1 | เพิ่ม interpretability | ใช้ out-of-fold permutation importance/SHAP บน development เท่านั้น พร้อม grouped importance สำหรับ correlated families |
| P2 | ขยายสินทรัพย์หรือ alternate data | ทำ data contract, economic rationale และ evaluation แยกใหม่ ห้ามนำผลสองหุ้นนี้ไปใช้ตรง ๆ |

### 9.3 เงื่อนไขเปลี่ยนคำตัดสินเป็น Go

คำตัดสิน production จะเปลี่ยนจาก No-Go เป็น Go ได้ต่อเมื่อครบอย่างน้อย:

- champion ผ่าน `S2_SEALED` ด้วย pooled $R^2_{OS}>0$ และขอบล่าง paired 95% CI > 0
- integrity, lineage และ label-seal gates ผ่านโดยไม่มี unresolved blocking incident
- production commands ทำงานแบบ fail closed และ prediction ถูก lock ก่อน deadline
- 5-day dry run และ end-to-end latency SLO ผ่านทั้ง KBANK และ ADVANC
- fallback, monitoring, calendar exception และ incident runbook ผ่าน rehearsal
- เอกสาร, frozen model/config/hashes และ final action สอดคล้องกันทุกจุด

หากหุ้นใดไม่ผ่าน S2 ให้ใช้ `B0_RW` สำหรับหุ้นนั้น ไม่ควรให้ผลของอีกหุ้น rescue การตัดสิน
เพราะ protocol กำหนดสอง operational decisions แยกจากกัน

### 9.4 หลักฐานอ้างอิงภายในโครงการ

- [Task 3 v3 README และสถานะ implementation](versions3/README.md)
- [Prediction Specification](versions3/docs/02_prediction_spec_task3_v3.md)
- [Task 3 v3 Protocol](versions3/docs/03_protocol_task3_v3.md)
- [Walk-forward, embargo และ refit schedule](versions3/docs/03b_walkforward_task3_v3.md)
- [Feature Registry](versions3/docs/03a_feature_registry_task3_v3.md)
- [EDA Report](versions3/eda/EDA_REPORT.md)
- [Frozen Development Champions](versions3/records/freeze_record.yaml)
- [Incident Ledger](versions3/records/incident_ledger.jsonl)
- Champion metrics artifacts:
  `artifacts/task3/v3/20260903T033851Z-develop-8e6b70e7/metrics_ADVANC_C08_B.json` และ
  `artifacts/task3/v3/20260903T052046Z-develop-8015c346/metrics_KBANK_C15_A.json`

---

**Final Development Decision:** **NO-GO FOR PRODUCTION / GO FOR SEALED CONFIRMATION**
