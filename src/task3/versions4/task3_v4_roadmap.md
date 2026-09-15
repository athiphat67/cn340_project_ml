# Task 3 — Development v4 Roadmap & Pre-Registration Plan

**แผนพัฒนา v4 สำหรับระบบทำนาย official SET closing price ของ KBANK และ ADVANC**

| รายการ | รายละเอียด |
|---|---|
| เอกสาร | v4 Roadmap / Pre-Registration Draft |
| วันที่ร่าง | 3 กันยายน 2026 |
| ฐานอ้างอิง | `final_report_version3.md` (Development v3, cutoff `15:59`) |
| สถานะ v3 | `NO-GO FOR PRODUCTION / GO FOR SEALED CONFIRMATION` |
| หน้าต่างที่เหลือก่อน live | **23 วันปฏิทิน / ~16 วันทำการ** (3 ก.ย. → 25 ก.ย.) |
| Live blind window | `2026-09-26`–`2026-10-25` — วันทำการจริง **~18 วัน** (เริ่ม จ. 28 ก.ย.) |
| สถานะเอกสารนี้ | **ร่างเพื่ออนุมัติ** ยังไม่ freeze; ต้อง sign-off ก่อน 9 ก.ย. |

> **หลักการของเอกสารนี้:** ทุกข้อเขียนเป็น **สมมติฐานที่ทดสอบได้** พร้อม **เกณฑ์ตัดสินที่ลงทะเบียนล่วงหน้า**
> และ **เงื่อนไขที่ถือว่าสมมติฐานตก** ห้ามเปลี่ยนเกณฑ์หลังเห็นผล ตามมาตรฐานเดียวกับ v3 protocol

---

## สารบัญ

- [0. ข้อจำกัดที่กำหนดทั้งแผน](#0-ข้อจำกัดที่กำหนดทั้งแผน)
- [1. หลักการกำกับ v4](#1-หลักการกำกับ-v4)
- [2. Phase D0 — Diagnostics ที่ต้องรันก่อนลงทะเบียนสมมติฐาน](#2-phase-d0--diagnostics-ที่ต้องรันก่อนลงทะเบียนสมมติฐาน)
- [3. Group A — Data & Information Set](#3-group-a--data--information-set)
- [4. Group B — Target & Normalization](#4-group-b--target--normalization)
- [5. Group C — Feature Engineering](#5-group-c--feature-engineering)
- [6. Group D — Model & Estimator](#6-group-d--model--estimator)
- [7. Group E — Optimization & Selection Protocol](#7-group-e--optimization--selection-protocol)
- [8. Group F — Multi-task Unification (Task 1/2/3)](#8-group-f--multi-task-unification-task-123)
- [9. Group G — Operational & Production](#9-group-g--operational--production)
- [10. Group H — Evaluation & Reporting](#10-group-h--evaluation--reporting)
- [11. Spec budget และ config ladder v4](#11-spec-budget-และ-config-ladder-v4)
- [12. ตารางเวลา 23 วัน](#12-ตารางเวลา-23-วัน)
- [13. Decision rules](#13-decision-rules)
- [14. สิ่งที่ตัดสินใจว่า "ไม่ทำ"](#14-สิ่งที่ตัดสินใจว่าไม่ทำ)
- [15. Risk register](#15-risk-register)
- [16. ภาคผนวก: ตัวเลขอ้างอิงจาก v3](#16-ภาคผนวก-ตัวเลขอ้างอิงจาก-v3)

---

## 0. ข้อจำกัดที่กำหนดทั้งแผน

### 0.1 Live window เล็กเกินกว่าจะวัด skill ได้

Blind window มีวันทำการจริงประมาณ **18 วัน/หุ้น** (26 ก.ย. เป็นวันเสาร์ → เริ่มจริง 28 ก.ย.;
หัก 13 ต.ค. และ 23 ต.ค. ซึ่งเป็นวันหยุด) เทียบกับ OOF 510 วัน/หุ้น

สเกล standard error จาก paired bootstrap CI ของ v3 ด้วยตัวคูณ $\sqrt{510/18}=5.32$:

| หุ้น | R²_OS (OOF) | 95% CI (OOF) | SE @ N=510 | SE @ N=18 | ช่วงที่คาดบน live | P(live > 0) |
|---|---:|---|---:|---:|---|---:|
| ADVANC | 9.28% | [4.62%, 14.24%] | 2.45pp | **13.0pp** | [−16%, +35%] | **~76%** |
| KBANK | 12.94% | [7.62%, 18.25%] | 2.71pp | **14.4pp** | [−15%, +41%] | **~82%** |

**ข้อสรุปที่กำหนดลำดับความสำคัญทั้งหมด:**

1. ถึง skill 9–13% จะเป็นของจริง ก็ยังมีโอกาส **20–24% ต่อหุ้น** ที่ live จะอ่านค่าได้ติดลบ
2. โอกาสที่อย่างน้อยหนึ่งหุ้นดูแย่กว่า `B0_RW` บน live ≈ **35%**
3. การไล่หา +1–2pp บน R²_OS **วัดไม่ได้** ในหน้าต่างนี้ → expected value ต่ำ
4. สิ่งที่กำหนดผลจริงคือ (ก) ส่งได้ครบทุกวันไม่พัง (ข) tail days (ค) โชค

### 0.2 Winner's curse ที่ v3 ยังไม่ได้หักออก

v3 เลือก champion จาก **20 specifications ต่อหุ้น** บน OOF ชุดเดียว ถ้าสมมติว่า spec ที่แข่งกันมี
true skill ใกล้เคียงกัน ค่าสูงสุดของ 20 ตัวอย่างจะเกิน mean ประมาณ $E[\max_{20}]\approx1.87$ SE:

$$
\text{bias} \approx 1.87 \times 2.45\text{pp} \approx 4.6\text{pp (ADVANC)}
$$

แปลว่า **true skill ของ ADVANC อาจอยู่ราว 5% ไม่ใช่ 9.28%** และ KBANK อาจอยู่ราว 8% ไม่ใช่ 12.94%
(ขอบเขตบนของ bias; ถ้า spec มี true skill ต่างกันจริง bias จะน้อยกว่านี้)

**ผลต่อ v4:** ต้องจำกัด spec budget ให้แคบลง ไม่ใช่ขยาย และต้องรายงานตัวเลขนี้ในเอกสาร
ไม่ใช่รายงาน OOF R²_OS ดิบเป็นค่าคาดหมายของ live

### 0.3 Task 1 และ Task 2 ยังไม่มีรายงาน

v3 ครอบคลุมเฉพาะ Task 3 (regression) วิชากำหนดสามงาน: even/odd classification,
up/down classification, price regression **ช่องว่างนี้ใหญ่กว่าการเพิ่ม feature ใดๆ**
และ [H-D4](#h-d4--tick-lattice-ordinal-model) แก้ทั้งสามงานพร้อมกันด้วยโมเดลเดียว

---

## 1. หลักการกำกับ v4

| # | กฎ | เหตุผล |
|---|---|---|
| G-1 | Spec budget v4 = **16 specifications ต่อหุ้น** (ลดจาก 20) | จำกัด winner's curse ตาม §0.2 |
| G-2 | Hyperparameter selection ต้องอยู่ **ภายใน walk-forward block** ด้วย inner time-split บน training rows เท่านั้น | ไม่กิน spec budget และไม่ใช่การ tune บน OOF |
| G-3 | **ห้ามเปิด `S2_SEALED` จนกว่าจะตัดสิน v3-vs-v4 บน S1 เสร็จ** | S2 ใช้ได้ครั้งเดียว; ถ้าเปิดยืนยัน v3 แล้วจะยืนยัน v4 ไม่ได้อีก |
| G-4 | Pre-registration ต้อง freeze **ก่อน 9 ก.ย. 23:59** ก่อนรัน develop ใดๆ ของ v4 | ป้องกันการเลือกสมมติฐานหลังเห็นผล |
| G-5 | ผล D0 diagnostics ใช้ **ตัดสมมติฐานออก** ได้ แต่ห้ามใช้สร้างสมมติฐานใหม่หลังเห็นผล และต้องบันทึกใน ledger | ยอมรับว่ากิน epistemic budget บางส่วน แต่เปิดเผยตรงไปตรงมา |
| G-6 | ทุกการเปลี่ยน data source, cutoff, target หรือ post-processing ต้อง re-run negative controls (`NC3_SHIFTED_TARGET`, future-perturbation, forbidden-canary) ครบ | เปลี่ยน information set = leakage surface ใหม่ |
| G-7 | `DEV_ELIGIBLE` gates เดิม 4 ข้อของ v3 ยังใช้ต่อโดยไม่แก้ | ห้ามผ่อนเกณฑ์เพื่อให้ v4 ผ่าน |
| G-8 | ถ้าถึง 16 ก.ย. แล้ว v4 ยังไม่มี candidate ที่ผ่าน gates → **ส่ง v3 ตามเดิม** ไม่ต่อเวลา | เวลา operational สำคัญกว่า marginal skill |
| G-9 | Stochastic model (ET, MLP) ต้อง seed-average ≥ 5 seeds เป็นส่วนหนึ่งของ spec ไม่ใช่ทางเลือก | ลด selection noise จาก seed |

---

## 2. Phase D0 — Diagnostics ที่ต้องรันก่อนลงทะเบียนสมมติฐาน

รันให้เสร็จภายใน **3–6 ก.ย.** ทั้งหมดใช้ artifact ที่มีอยู่แล้ว ไม่ต้อง fit อะไรใหม่ (ยกเว้น D0.5, D0.7, D0.10)
ผลของ D0 ใช้ตัดสมมติฐานที่ไม่คุ้มออกก่อน freeze pre-registration

| ID | Diagnostic | วิธี | ใช้ตัดสินใจเรื่อง | เวลา |
|---|---|---|---|---:|
| **D0.1** | Residual correlation ระหว่างโมเดล | Pearson ρ ของ residual `C08/B` vs `C15/B` vs `C13/B` (ADVANC), `C15/A` vs `C07/A` vs `C13/A` (KBANK) บน 510 OOF rows | [H-D1 blend](#h-d1--equal-weight-blend) — ทำหรือไม่ทำ | 30 น. |
| **D0.2** | Tail predictability | Spearman(σ̂_t, \|y\|) โดย σ̂_t จาก `f1_gap_sd22`, `f1_dvol_5d`, `f1_rv_6b` | [H-B2 vol-normalized target](#h-b2--volatility-normalized-target) | 30 น. |
| **D0.3** | Calibration | OLS regression $y = a + b\hat y$ บน OOF; ดู slope $b$ | ยืนยันว่า shrinkage เป็น optimal หรือ over-shrunk | 5 น. |
| **D0.4** | Tick lattice verification | สัดส่วนแถวที่ $y/h$ เป็นจำนวนเต็ม; histogram ของ $y/h$ | [H-D4 lattice model](#h-d4--tick-lattice-ordinal-model) | 15 น. |
| **D0.5** | Origin freshness gain | คำนวณ B0 RMSE ที่ origin 15:50 / 15:55 / 15:59 จากข้อมูลจริง | [H-A1](#h-a1--5m-bars-origin-1555), [H-A2](#h-a2--1m-bars-origin-1559) — ยืนยัน 5.1%/9.4% ด้วยข้อมูลจริง | 4 ชม. |
| **D0.6** | Event-day overlap | ตรวจว่า top-decile error days ทับกับปฏิทิน index/corporate event หรือไม่ โดยเฉพาะ ADVANC ช่วง 21 มี.ค. – 30 พ.ค. 2025 | [H-C1 event calendar](#h-c1--f4-index--corporate-event-calendar) | 2 ชม. |
| **D0.7** | Ridge regularization audit | วาด effective df vs α บน training partition; ยืนยันว่า α=10 ที่ n≈2000 ให้ df≈32 | [H-E1](#h-e1--inner-block-hyperparameter-selection) — กว้างของ grid ใหม่ | 1 ชม. |
| **D0.8** | Multicollinearity | Condition number และ VIF ของ FS1/FS3; correlation heatmap ของ vol family | [H-C6 pruning](#h-c6--grouped-feature-pruning), [H-B3 robust scaling](#h-b3--robust-feature-scaling) | 1 ชม. |
| **D0.9** | Regime slice | R²_OS แยกตาม session regime A/B, ปี, และ fold | ยืนยัน regime drift ที่เห็นใน F3 (4.94%/6.70%) | 1 ชม. |
| **D0.10** | Data availability audit | ตรวจว่า MT5 มี 5m/1m ครบสำหรับ ADVANC, KBANK, BBL, KTB, TRUE, GULF และย้อนหลังถึงเมื่อไร; ตรวจ SET50 index/S50 futures | ทั้ง Group A | 3 ชม. |
| **D0.11** | Gap autocorrelation | ACF ของ $y_t$ และ $g_t$ ถึง lag 22; partial ACF | ประเมินว่า `f1_gap_lag1`/`f1_gap_ma5` มี signal จริงหรือ noise | 30 น. |
| **D0.12** | Conditional skew | Skew ของ $y$ แยกตาม sign ของ `f0_ret_open_L` และ quintile ของ `f1_rv_6b` | [H-D4](#h-d4--tick-lattice-ordinal-model), [H-D5](#h-d5--quantile--distributional-regression) — asymmetry มีจริงไหม |
| **D0.13** | Feature stability ข้าม regime | KS test ของ distribution ของแต่ละ feature ระหว่าง regime A vs B | [H-B4 rank transform](#h-b4--rankpercentile-transform) | 1 ชม. |
| **D0.14** | Latency baseline | จับเวลา `build` → `audit` → feature build ต่อ 1 วัน 1 หุ้น บนเครื่องจริง | [H-G5](#h-g5--end-to-end-latency-benchmark) และตัดสินใจ 5m vs 1m | 2 ชม. |

**Gate ออกจาก D0:** ต้องได้คำตอบ D0.1–D0.5 และ D0.10 ครบก่อนจะ freeze pre-registration ได้

---

## 3. Group A — Data & Information Set

> **สรุปกลุ่มนี้:** นี่คือแกนที่มี expected effect สูงสุด การขยับ forecast origin จาก 15:50 ไป 15:55/15:59
> ให้ผลเท่ากับหรือมากกว่างานโมเดลทั้งหมดที่ v3 ทำมา (v3 ลด RMSE ได้ 4.75%/6.70%)

### H-A1 — 5m bars, origin 15:55
`P0` · `cost 2d` · `spec: 2`

- **สมมติฐาน:** เปลี่ยนจาก 10m bars เป็น 5m bars ทำให้ forecast origin ขยับจาก 15:50 → 15:55
  (bar_end 15:55 ≤ cutoff 15:59) ลด blind horizon จาก 45–50 นาที เหลือ 40–45 นาที
  และลด `RMSE_raw` ของทั้ง B0 และ champion
- **เหตุผล:** ภายใต้ random-walk scaling ความคลาดเคลื่อนของ B0 แปรผันกับ $\sqrt{\text{horizon}}$
  $\sqrt{45/50}=0.949 \Rightarrow$ **ลด RMSE ~5.1%** ซึ่งเทียบเท่างานโมเดลทั้งหมดของ v3
- **วิธีทดสอบ:** rebuild pipeline ด้วย 5m bars, สร้าง feature ชุดเดิม (FS1/FS3) ใหม่ทั้งหมด,
  รัน champion spec ของ v3 บนข้อมูลใหม่, เทียบ `RMSE_raw` สัมบูรณ์ ไม่ใช่ R²_OS
- **เกณฑ์ที่ลงทะเบียนล่วงหน้า:** รับ H-A1 ถ้า `RMSE_raw` ของ B0 ลดลง ≥ 3% **และ**
  champion บน 5m มี `RMSE_raw` ต่ำกว่า champion บน 10m **และ** ผ่าน `DEV_ELIGIBLE` gates เดิม
- **ผลที่คาด:** B0 RMSE: ADVANC 1.2430 → ~1.180, KBANK 0.5173 → ~0.491
- **เงื่อนไขตก:** ถ้า MT5 ไม่มี 5m ย้อนหลังถึง 2021 หรือ 5m มี missing bar > 5% ของวัน
- **⚠ ต้องระวัง:** **B0 จะดีขึ้นด้วย** → R²_OS อาจ *ลดลง* ทั้งที่ RMSE สัมบูรณ์ดีขึ้น
  ต้องประกาศก่อนว่าเมตริกหลักของวิชาคือ RMSE สัมบูรณ์หรือ skill เหนือ baseline

### H-A2 — 1m bars, origin 15:59
`P1` · `cost 2d` · `spec: 1`

- **สมมติฐาน:** 1m bars ให้ origin 15:59 ลด blind horizon เหลือ 36–41 นาที
- **เหตุผล:** $\sqrt{41/50}=0.906 \Rightarrow$ **ลด RMSE ~9.4%** — เกือบสองเท่าของงานโมเดลทั้งหมดของ v3
- **วิธีทดสอบ:** เหมือน H-A1 แต่ cutoff-first ที่ bar_end ≤ 15:59
- **เกณฑ์:** รับถ้าลด B0 RMSE ≥ 6% **และ** [H-G5 latency](#h-g5--end-to-end-latency-benchmark)
  แสดง p95 ≤ 30 วินาที **และ** เหลือ slack ≥ 15 วินาทีก่อน 16:00
- **เงื่อนไขตก:** latency benchmark ไม่ผ่าน — **ข้อนี้จะตกด้วยเหตุผล operational ไม่ใช่ statistical**
- **⚠ ความเสี่ยงหลัก:** เหลือเวลา < 60 วินาทีระหว่าง freeze กับ deadline โดยที่ยังไม่เคย benchmark
  live path เลย ถ้าพลาดคือส่งไม่ทัน = ศูนย์ ไม่ใช่แค่แม่นน้อยลง
- **ข้อเสนอ:** ตั้ง H-A1 (5m) เป็น default และให้ H-A2 เป็น stretch goal ที่ปลดล็อกเมื่อ latency ผ่าน

### H-A3 — Hybrid resolution
`P2` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** ใช้ 10m สำหรับ multi-day/history feature (F1 daily, F2 peer, F3 wavelet)
  แต่ใช้ 5m/1m เฉพาะ terminal-window feature (F0 core, `f1_ret_1b`, `f1_ret_6b`, `f1_rv_6b`)
- **เหตุผล:** ลดงาน rebuild และลดความเสี่ยง missing data บน history ยาว
  ขณะที่ได้ประโยชน์จาก origin ที่สดขึ้นเต็มที่
- **เกณฑ์:** รับถ้าให้ผลไม่ต่างจาก H-A1 เกิน 1% RMSE แต่ใช้ข้อมูลน้อยกว่า
- **เงื่อนไขตก:** ถ้า H-A1 ทำได้เต็มรูปแบบอยู่แล้ว ข้อนี้ไม่จำเป็น

### H-A4 — ADVANC peer family (F2 mirror)
`P1` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** ADVANC มี peer family ที่ใช้ได้เหมือน KBANK ทำให้ขยับจาก FS1 (32) ไป FS2 (40) ได้
- **เหตุผล:** F2 พิสูจน์แล้วว่าได้ผลกับ KBANK — `f2_peer_ret_intraday` ติด top-8 importance (0.0286)
  และ FS2/FS3 คือเหตุผลที่ KBANK ได้ 12.94% เทียบ ADVANC 9.28%
- **Peer ที่เสนอ:**
  | Peer | เหตุผล | ข้อควรระวัง |
  |---|---|---|
  | **TRUE** | คู่แข่งโทรคมนาคมตรง หลังควบรวม TRUE-DTAC | มี structural break จากการควบรวมเอง |
  | **GULF** (Gulf Development) | บริษัทแม่ใหม่ของ ADVANC | มี energy exposure ปน ไม่ใช่ pure telecom |
  | ~~INTUCH~~ | **ใช้ไม่ได้ — ถูกเพิกถอนจาก SET วันที่ 1 เม.ย. 2025** จากการควบรวมเป็น GULF | ต้องตัดออกจาก candidate list |
- **เกณฑ์:** รับ FS2 สำหรับ ADVANC ถ้า R²_OS เพิ่ม ≥ 2pp เทียบ FS1 บน data resolution เดียวกัน
  **และ** ผ่าน `DEV_ELIGIBLE` gates
- **เงื่อนไขตก:** ถ้า D0.10 พบว่า TRUE/GULF ไม่มี 5m/1m ครบ หรือ correlation กับ ADVANC < 0.3
- **⚠ Economic rationale ต้องเขียนก่อน:** v3 ระบุว่า "ADVANC ไม่มี peer family ที่อนุมัติ"
  การเพิ่ม peer ต้องมีเหตุผลเชิงเศรษฐศาสตร์เขียนไว้ก่อน ไม่ใช่หว่านหุ้นแล้วเลือกที่ผลดี

### H-A5 — Cross-sectional market factor
`P1` · `cost 1.5d` · `spec: 1`

- **สมมติฐาน:** ค่าเฉลี่ย/มัธยฐานของ **lagged closing gap** ข้ามตะกร้า SET50 20–30 ตัว
  เป็นตัวแปร regime ที่บอกสเกลและทิศของ auction flow ทั้งตลาด และ noise ต่ำกว่า own-stock gap มาก
- **เหตุผล:** `f1_gap_ma5` และ `f1_gap_sd22` เป็น own-stock feature ที่ noise สูง
  การเฉลี่ยข้าม 30 ตัวลด noise ลงประมาณ $\sqrt{30}\approx5.5$ เท่า
- **สำคัญ:** ใช้ได้เฉพาะ $d \le t-1$ เพราะ closing gap ของหุ้นอื่นในวัน $t$ ต้องรอราคาปิดเช่นกัน
  → **จุดเสี่ยง leakage สูงสุดในกลุ่มนี้** ต้องผ่าน future-perturbation test
- **เกณฑ์:** รับถ้าเพิ่ม R²_OS ≥ 1.5pp กับอย่างน้อยหนึ่งหุ้น
- **เงื่อนไขตก:** D0.11 แสดงว่า gap ไม่มี autocorrelation เลย (ACF lag 1–5 ไม่ต่างจากศูนย์)

### H-A6 — SET50 index / S50 futures state ถึง cutoff
`P2` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** S50 index futures บน TFEX เทรดถึง 16:55 ซึ่งเลย SET close ราคา futures ณ 15:55
  สะท้อนความคาดหมายของ index close จึงมีข้อมูลเชิงอนาคตมากกว่า spot
- **เหตุผล:** เป็นแหล่งข้อมูลเดียวในแผนนี้ที่ **มีมุมมองข้าม auction** โดยไม่ละเมิด cutoff
- **เกณฑ์:** รับถ้าเพิ่ม R²_OS ≥ 2pp
- **เงื่อนไขตก:** ไม่มี data access หรือ index-to-single-name beta ต่ำเกินไป
- **⚠ ข้อควรระวัง:** เป็น index ไม่ใช่หุ้นเดี่ยว signal จะถูกกรองผ่าน beta; และ TFEX มี
  session schedule ของตัวเองที่ต้องเข้า registry แยก

### H-A7 — Dual-source cross-check ของ $L_t$
`P0` · `cost 0.5d` · `spec: 0`

- **สมมติฐาน:** ไม่ใช่สมมติฐานเชิงสถิติ แต่เป็น integrity control
- **เหตุผล:** v3 limitation #9 ระบุว่าข้อมูล 10m มาจาก MT5/broker feed **ไม่ใช่ official SET feed**
  ถ้า $L_t$ ผิด ทั้ง prediction และ fallback `B0_RW` ผิดพร้อมกัน
- **วิธีทำ:** ตรวจ $L_t$ กับแหล่งที่สอง ณ cutoff; ถ้าต่างเกิน 1 tick → flag `L_SOURCE_MISMATCH`
  และ fail closed ไป `FALLBACK_PREVCLOSE`
- **ไม่มีเกณฑ์ผ่าน/ไม่ผ่าน** — ต้องทำ

---

## 4. Group B — Target & Normalization

### H-B1 — Target ในหน่วย tick
`P1` · `cost 0.5d` · `spec: 0` (รวมกับ spec อื่น)

- **สมมติฐาน:** เรียน $y/h$ แทน $y$ ในหน่วยบาท โดย $h = \operatorname{tick}(L_t)$
- **เหตุผล:** ADVANC มี tick 0.50 ใน 10 วัน และ 1.00 ใน 500 วัน (regime ผสม)
  การเรียนในหน่วย tick ทำให้ target เป็น homogeneous ข้าม price band และเปิดทางให้
  pooled/multi-task model ในอนาคต
- **เกณฑ์:** รับถ้า RMSE (แปลงกลับเป็นบาท) ไม่แย่ลง และ diagnostic ในหน่วย tick ดีขึ้น
- **ผลที่คาด:** เล็กมากสำหรับ KBANK (tick คงที่) แต่เป็น prerequisite ของ [H-D4](#h-d4--tick-lattice-ordinal-model)

### H-B2 — Volatility-normalized target
`P1` · `cost 1d` · `spec: 2`

- **สมมติฐาน:** เรียน $z_t = y_t / \hat\sigma_t$ แล้วคืนสเกล $\hat y_t = \hat z_t \cdot \hat\sigma_t$
  โดย $\hat\sigma_t$ มาจาก `f1_gap_sd22` (pre-cutoff ทั้งหมด) จะลด RMSE เพราะ target เป็น
  homoscedastic มากขึ้นและโมเดลเรียน *รูปร่าง* ของ signal แทน *สเกล*
- **เหตุผล:** v3 มี tail หนัก — 10% ของวันที่ error สูงสุดกิน SSE 54.8% (ADVANC) / 51.8% (KBANK)
  และวันเหล่านั้นมี mean |actual gap| 2.63 vs 0.88 บาท (3× ของทั้งชุด)
  ถ้าสเกลนี้ **คาดเดาได้ล่วงหน้า** โมเดลควรทำนายใหญ่ขึ้นในวันนั้นแทนที่จะ shrink เข้าศูนย์
- **⚠ อาจได้ผลตรงข้าม:** minimize MSE บน $z$ = weighted MSE ด้วย $\hat\sigma^{-2}$ บน $y$
  ซึ่ง **ลดน้ำหนัก** วันที่ error ใหญ่ — วันที่กิน SSE 55% ของคุณ อาจทำให้ RMSE แย่ลง
- **Gate จาก D0.2:** ทำเฉพาะเมื่อ Spearman($\hat\sigma_t$, |y|) **> 0.25**
  ถ้า ρ ≈ 0 → tail สุ่มล้วน ไม่มี normalization ใดช่วยได้ **ข้ามข้อนี้ทันที**
- **เกณฑ์:** รับถ้า `RMSE_raw` ลดลง ≥ 2% เทียบ target แบบเดิมบน data resolution เดียวกัน
- **ตัวแปรที่ต้องทดสอบ:** $\hat\sigma$ จาก `f1_gap_sd22`, จาก `f1_dvol_5d`, และแบบผสม (2 specs)

### H-B3 — Robust feature scaling
`P1` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** เปลี่ยน `StandardScaler` → `RobustScaler` (median/IQR) หรือ quantile transform
  สำหรับโมเดล linear จะลด variance ของ coefficient และปรับปรุง RMSE
- **เหตุผล:** feature อย่าง `f1_rv_ratio`, `f1_dvol_ratio`, `f1_z_12b`, `f1_trend_r2_12b`
  เป็นอัตราส่วนที่ระเบิดได้เมื่อตัวส่วนเล็ก StandardScaler + Ridge ที่แทบไม่ regularize
  (ดู [H-E1](#h-e1--inner-block-hyperparameter-selection)) ทำให้แถวเดียวครอบ coefficient ได้
- **⚠ แยกหลักการให้ชัด:** v3 ระบุ "ไม่ winsorize เพราะ tail เป็นเหตุการณ์จริง" — ถูกต้องสำหรับ **target**
  แต่ v3 เอาหลักการนี้ไปใช้กับ **feature scaling** ด้วย ซึ่งคนละเรื่อง
  การใช้ median/IQR ไม่ได้ซ่อน tail ของ target แม้แต่น้อย
- **เกณฑ์:** รับถ้า ADVANC (Ridge champion) ลด RMSE ≥ 1%
- **เงื่อนไขตก:** D0.8 แสดงว่า condition number ต่ำและไม่มี extreme row จริง

### H-B4 — Rank/percentile transform
`P2` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** แปลง level feature (`f1_rv_6b`, `f0_rv_intraday`, `f1_dvol_22d`) เป็น percentile
  ใน trailing 250 วัน (fit train-only) จะทำให้ทนต่อ regime drift มากขึ้น
- **เหตุผล:** fold F3 อ่อนกว่า F1/F2 (R²_OS 4.94%/6.70%) และมี structural break ของ session
  schedule ที่ `2024-03-25` rank feature ไม่ขึ้นกับสเกลสัมบูรณ์จึงข้าม regime ได้ดีกว่า
- **Gate จาก D0.13:** ทำเฉพาะเมื่อ KS test แสดงว่า distribution ของ feature เปลี่ยนจริงข้าม regime
- **เกณฑ์:** รับถ้า fold-level R²_OS ของ F3 เพิ่ม ≥ 2pp โดยที่ pooled ไม่ลดลง

### H-B5 — Exponential sample weighting
`P1` · `cost 0.5d` · `spec: 2`

- **สมมติฐาน:** ให้น้ำหนักแถว training แบบ exponential decay (half-life 250 วัน)
  จะดีกว่าการเลือก binary ระหว่าง Model A (Silver+Gold) กับ Model B (Gold only)
- **เหตุผล:** v3 พบว่า KBANK ชนะด้วย full history แต่ ADVANC ชนะด้วย Gold only
  ซึ่งเป็นการตัดสินใจแบบ 0/1 บนสเปกตรัมต่อเนื่อง decay weighting เป็นทางสายกลางที่มีหลักการ
  และอธิบายทั้งสองกรณีด้วยพารามิเตอร์เดียว
- **วิธีทดสอบ:** half-life ∈ {125, 250, 500} วัน เลือกโดย inner-block CV (ไม่กิน spec budget)
  ลงทะเบียน 1 spec ต่อหุ้น
- **เกณฑ์:** รับถ้าชนะทั้ง Model A และ Model B ของหุ้นนั้นบน `RMSE_raw`
- **ข้อดีเพิ่มเติม:** ตอบคำถาม regime drift พร้อมกัน และลดจำนวน history variant จาก 2 เหลือ 1

### H-B6 — Feature winsorization (train-only)
`P2` · `cost 0.25d` · `spec: 0` (รวมกับ H-B3)

- **สมมติฐาน:** clip feature ที่ percentile 1/99 (คำนวณจาก training partition เท่านั้น) ช่วย linear model
- **เกณฑ์:** ทดสอบร่วมกับ H-B3 เลือกอันที่ดีกว่าด้วย inner-block CV
- **หมายเหตุ:** **ห้าม winsorize target เด็ดขาด** — คงหลักการเดิมของ v3

---

## 5. Group C — Feature Engineering

> **ข้อสังเกตเชิง ROI:** v3 แสดง diminishing return ชัดเจน — OLS/F0 (5 ตัว) → Ridge/FS1 (32 ตัว)
> ได้ +4.9pp; แต่ FS3 (37 ตัว) **ไม่ช่วย ADVANC เลย** การเพิ่ม transform ของราคาชุดเดิมอีก 20 ตัว
> จะได้ < 2pp พร้อมความเสี่ยง overfit **step change ต้องมาจากข้อมูลใหม่จริงๆ**

### H-C1 — F4: Index & corporate event calendar
`P0` · `cost 2d` · `spec: 2`

- **สมมติฐาน:** วันที่มี index rebalance หรือ corporate restructuring event เป็นวันที่ closing auction
  มี flow ผิดปกติ การใส่ flag เหล่านี้จะอธิบาย tail ที่กิน SSE 55% ได้
- **เหตุผลเชิงเศรษฐศาสตร์:** index fund ถูกบังคับให้เทรดที่ราคาปิดในวัน effective ของการ rebalance
  → order imbalance ขนาดใหญ่ที่ ATC → gap ใหญ่
- **หลักฐานเบื้องต้น (ต้องยืนยันด้วย D0.6):** วัน error สูงสุด 4 ใน 5 ของ ADVANC คือ
  `2025-03-21`, `2025-04-08`, `2025-05-21`, `2025-05-30` — **สามในสี่ตกอยู่ในหน้าต่างการปรับ
  โครงสร้าง GULF/INTUCH** (INTUCH ถูกพักการซื้อขาย 21 มี.ค. – 2 เม.ย. 2025;
  Gulf Development เข้าเทรด 3 เม.ย. 2025) ซึ่งเป็นช่วงที่ index fund ต้อง rebalance หนัก
- **Feature ที่เสนอ:**
  | Feature ID | นิยาม |
  |---|---|
  | `f4_idx_review_d0` | 1 ถ้าเป็นวัน effective ของ SET50/SET100 semi-annual review |
  | `f4_idx_review_win` | 1 ถ้าอยู่ใน [effective−3, effective+1] |
  | `f4_msci_ftse_d0` | 1 ถ้าเป็นวัน effective ของ MSCI SAIR/QIR หรือ FTSE review |
  | `f4_ca_event_win` | 1 ถ้าอยู่ในหน้าต่าง VTO/merger/suspension ของหุ้นหรือ affiliate |
  | `f4_month_end` | 1 ถ้าเป็นวันทำการสุดท้ายของเดือน |
  | `f4_quarter_end` | 1 ถ้าเป็นวันทำการสุดท้ายของไตรมาส |
  | `f4_days_to_next_event` | จำนวนวันทำการถึง event ถัดไป (capped 20) |
- **⚠ Point-in-time requirement:** ปฏิทินต้องสร้างจากประกาศที่ทราบล่วงหน้าเท่านั้น
  ห้ามใช้ knowledge ย้อนหลัง ต้องมี `event_calendar_v` เข้า frozen manifest เหมือน `session_schedule_v`
- **เกณฑ์:** รับถ้า (ก) R²_OS เพิ่ม ≥ 2pp **หรือ** (ข) P90 absolute error ลดลง ≥ 5%
  โดยที่ pooled R²_OS ไม่ลดลง
- **เงื่อนไขตก:** D0.6 แสดงว่า overlap ระหว่าง event day กับ top-decile error day
  ไม่ต่างจาก random (Fisher exact p > 0.10)

### H-C2 — F5: Round-number & anchor pinning
`P1` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** closing auction มีแนวโน้ม pin ที่ราคากลม และดึงกลับหาราคาปิดวันก่อน
- **เหตุผล:** เป็นปรากฏการณ์ที่ documented ในตลาดหุ้นทั่วไป และ ADVANC เทรดที่ ~270–297
  ซึ่งมีระดับ 270/275/280/285/290 เป็นจุด pin ที่เป็นไปได้
- **Feature ที่เสนอ:**
  | Feature ID | นิยาม |
  |---|---|
  | `f5_dist_round5` | $\min_k \lvert L_t - 5k \rvert / h$ |
  | `f5_dist_round10` | $\min_k \lvert L_t - 10k \rvert / h$ |
  | `f5_dist_prevclose` | $(L_t - P_{t-1}) / h$ |
  | `f5_dist_dayvwap` | $(L_t - \overline{\text{typ}}_t) / h$ โดย typ = (h+l+c)/3 เฉลี่ยทั้งวัน |
  | `f5_dist_open` | $(L_t - O_t)/h$ |
- **เกณฑ์:** รับถ้า exact-tick accuracy เพิ่ม ≥ 2pp **และ** RMSE ไม่แย่ลง
- **หมายเหตุ:** feature กลุ่มนี้อยู่ในหน่วย tick จึงต้องทำ [H-B1](#h-b1--target-ในหน่วย-tick) ก่อน

### H-C3 — F6: Microstructure จาก OHLC (ไม่ต้องใช้ volume)
`P1` · `cost 1.5d` · `spec: 1`

- **สมมติฐาน:** สัญญาณอันดับ 1 ของ ADVANC คือ `f1_ret_1b` (coefficient ลบ, sign คงที่ 100%
  ข้าม 24 blocks) = **bid-ask bounce reversal** การวัด effective spread โดยตรงจะทำให้สัญญาณนี้คมขึ้น
- **เหตุผล:** ตอนนี้โมเดลใช้ `ret_1b` เป็น proxy ของ bounce แต่ขนาดของ bounce ขึ้นกับ spread
  ซึ่งเปลี่ยนตามวัน การให้ spread เป็น feature แยกทำให้โมเดล scale การ reversal ได้ถูกต้อง
- **Feature ที่เสนอ:**
  | Feature ID | นิยาม | อ้างอิง |
  |---|---|---|
  | `f6_roll_spread` | $2\sqrt{-\widehat{\text{Cov}}(r_\tau, r_{\tau-1})}$ บน 12 แท่ง (0 ถ้า cov ≥ 0) | Roll (1984) |
  | `f6_cs_spread` | Corwin–Schultz จากคู่ high/low ต่อเนื่อง | Corwin & Schultz (2012) |
  | `f6_gk_vol` | Garman–Klass volatility จาก OHLC | มีประสิทธิภาพกว่า Parkinson |
  | `f6_clv_mean` | $\frac{1}{6}\sum_{i=0}^{5}\frac{2c_\tau - h_\tau - l_\tau}{h_\tau - l_\tau}$ | buying pressure proxy |
  | `f6_up_bar_frac` | สัดส่วนแท่งที่ $c_\tau > o_\tau$ ใน 12 แท่งล่าสุด | directional imbalance |
  | `f6_ret_accel` | $\ln(L_t/c_{\tau^*-2}) - \ln(c_{\tau^*-3}/c_{\tau^*-5})$ | terminal acceleration |
- **เกณฑ์:** รับถ้า R²_OS เพิ่ม ≥ 1.5pp กับอย่างน้อยหนึ่งหุ้น
- **⚠ ข้อจำกัดที่ยอมรับไว้ก่อน:** feature กลุ่มนี้ยัง **ไม่ใช่** order-book imbalance
  มันคือ OHLC-derived proxy จึงมองไม่เห็น ATC order flow โดยตรงตาม v3 limitation #6

### H-C4 — F7: Cross-sectional market factor
`P1` · `cost 1d` · `spec: 1`

ดู [H-A5](#h-a5--cross-sectional-market-factor) — feature ที่เกิดจากข้อมูลใหม่กลุ่มนี้ ได้แก่
`f7_mkt_gap_med5`, `f7_mkt_gap_sd22`, `f7_mkt_gap_disp`, `f7_mkt_ret_intraday`, `f7_rel_to_mkt`

### H-C5 — F8: Terminal-window features (ปลดล็อกเมื่อมี 5m/1m)
`P1` · `cost 0.5d` · `spec: 0` (รวมกับ H-A1/H-A2)

- **สมมติฐาน:** เมื่อมี 5m/1m จะสร้าง feature ที่ 10m ทำไม่ได้: momentum/vol ใน 5–10 นาทีสุดท้าย,
  ความเร่งของ order flow ก่อน pre-close, จำนวนแท่งที่ไม่มีการเทรด (liquidity dry-up)
- **เกณฑ์:** ทดสอบร่วมกับ H-A1 เป็นแพ็กเกจเดียว

### H-C6 — Grouped feature pruning
`P2` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** FS3 (45 features) มี redundancy — การตัด feature ที่ correlated จะลด variance
- **วิธีทำ:** **out-of-fold permutation importance แบบจัดกลุ่ม** (grouped by family: vol, momentum,
  gap, peer, wavelet) บน development เท่านั้น — ไม่ใช่ impurity importance
- **⚠ กับดักที่ v3 เตือนไว้เอง:** impurity importance bias ไปหา feature ที่ correlated
  และ split ได้หลายทาง **ห้ามใช้ตาราง 7.3 เป็นเกณฑ์ตัด feature หลังเห็นผล**
- **เกณฑ์:** รับถ้าลดจำนวน feature ≥ 20% โดย RMSE ไม่แย่ลงเกิน 0.5%
- **ข้อสังเกต:** `f0c_dow_sin` ติด rank 5 ของ KBANK (0.0310, SD 0.0005, top-10 100%)
  ทั้งที่มีแค่ 5 ค่าแตกต่าง — ต้องยืนยันด้วย permutation importance ว่าเป็น seasonality จริง
  หรือ tree ใช้ memorize

### H-C7 — Interaction terms สำหรับ linear model
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** ADVANC ชนะด้วย Ridge (linear) แต่ ET (non-linear) ได้ผลใกล้กันมาก (1.1839 vs 1.1871)
  แปลว่ามี non-linearity อยู่บ้าง การใส่ interaction term คัดเลือกไว้ก่อนให้ Ridge จะได้ทั้งสองอย่าง
- **Interaction ที่เสนอ (จาก economic reasoning ไม่ใช่ search):**
  `f1_ret_1b × f1_rv_6b`, `f1_ret_1b × f1_rv_ratio`, `f0_ret_open_L × f1_loc_day`,
  `f1_ret_1b × f0c_is_xd`, `f1_ret_1b × f4_idx_review_win`
- **เหตุผล:** สัญญาณหลักคือ "reversal ที่ scale ตาม volatility" ซึ่งเป็น interaction โดยธรรมชาติ
- **เกณฑ์:** รับถ้า Ridge + interaction ชนะทั้ง Ridge เปล่าและ ET บน `RMSE_raw`

### H-C8 — Sign-constrained regression
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** บังคับ coefficient ของ `f1_ret_1b` ≤ 0 จะลด variance โดยไม่เสีย bias
- **เหตุผล:** v3 รายงานว่า sign ของ feature นี้คงที่ **100% ข้าม 24 blocks** ซึ่งเป็นหลักฐาน
  ที่แข็งพอจะใส่เป็น constraint แบบ prior ได้ (ใช้ non-negative least squares บนตัวแปรที่กลับเครื่องหมาย)
- **เกณฑ์:** รับถ้าลด RMSE ≥ 0.5% หรือลด coefficient SD ข้าม blocks ≥ 20% โดย RMSE ไม่แย่ลง
- **⚠ ต้องระวัง:** การเลือกว่า feature ใดจะ constrain โดยดูจาก sign stability ที่เห็นใน OOF แล้ว
  **เป็นการใช้ข้อมูล OOF** ต้องบันทึกใน ledger ตามกฎ G-5

### H-C9 — Volume / tick-volume reconsideration
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** v3 ตัด volume ออกเพราะเป็น broker-reported และมี scale/regime caveat
  แต่ **relative volume** (volume ปัจจุบัน / ค่าเฉลี่ย 22 วันของช่วงเวลาเดียวกัน)
  ทนต่อ scale issue และเป็น proxy ที่ดีของ flow ที่จะเข้า auction
- **เกณฑ์:** รับถ้าเพิ่ม R²_OS ≥ 2pp **และ** ผ่าน stability test ข้าม session regime A/B
- **เงื่อนไขตก:** ถ้า broker volume มี structural break ที่ regime boundary → ตัดทิ้งตามเดิม
- **⚠ นี่คือการกลับคำตัดสินของ v3** ต้องมี rationale ที่เขียนไว้ก่อนและ reviewer approve

---

## 6. Group D — Model & Estimator

> **สรุปกลุ่มนี้:** model family **ไม่ใช่คอขวด** — ADVANC มี Ridge 1.1839 / ET 1.1871 / PCA-Ridge 1.1908
> ต่างกัน 0.6% ทั้งกลุ่ม ซึ่งอยู่ใน noise การหาตระกูลใหม่มี expected value ต่ำ
> สิ่งที่คุ้มคือ **blend** และ **เปลี่ยนรูปแบบ output** ไม่ใช่เปลี่ยนตระกูล

### H-D1 — Equal-weight blend
`P0` · `cost 0.5d` · `spec: 2`

- **สมมติฐาน:** blend แบบน้ำหนักเท่ากันของ Ridge + Extra Trees (+ PCA-Ridge) จะลด RMSE
  มากกว่าโมเดลเดี่ยวใดๆ เพราะ error ของ linear และ tree decorrelate กันบางส่วน
- **คณิตศาสตร์:** ถ้าสองโมเดลมี MSE เท่ากันและ error correlation $\rho$
  blend 50/50 ให้ $\text{MSE}\times\frac{1+\rho}{2}$

  | $\rho$ | RMSE ADVANC | R²_OS ใหม่ | เปลี่ยนจาก 9.28% |
  |---:|---:|---:|---:|
  | 0.80 | 1.123 | 18.4% | +9.1pp |
  | 0.85 | 1.139 | 16.0% | **+6.7pp** |
  | 0.90 | 1.154 | 13.8% | +4.5pp |
  | 0.95 | 1.169 | 11.5% | +2.2pp |

- **นี่คือ ROI สูงสุดในแกนโมเดล** — เปลี่ยนโค้ดบรรทัดเดียว ได้ +2 ถึง +7pp
- **น้ำหนัก:** ใช้ **equal weight คงที่** ห้าม fit น้ำหนักบน OOF (จะกิน validation budget
  และเกิด winner's curse ซ้ำ) ถ้าจะ fit ต้อง fit ด้วย NNLS ภายใน training block เท่านั้น
- **Gate จาก D0.1:** ทำถ้า $\rho < 0.92$ ถ้า $\rho \ge 0.95$ กำไรน้อยกว่า 2pp — ยังทำได้แต่ priority ลด
- **เกณฑ์:** รับถ้า `RMSE_raw` ต่ำกว่าโมเดลเดี่ยวที่ดีที่สุด **และ** ผ่าน `DEV_ELIGIBLE` gates
- **Spec ที่ลงทะเบียน:** (1) Ridge+ET 50/50, (2) Ridge+ET+PCA-Ridge 1/3 แต่ละตัว

### H-D2 — Widened regularization grid
`P0` · `cost 1d` · `spec: 0` (ผ่าน [H-E1](#h-e1--inner-block-hyperparameter-selection))

- **สมมติฐาน:** `alpha=10` ของ Ridge **ต่ำเกินไปหนึ่งถึงสอง order of magnitude**
- **เหตุผลเชิงคณิตศาสตร์:** `sklearn.Ridge` ใช้ penalty แบบไม่หารด้วย $n$ นั่นคือ minimize
  $\lVert y - Xw \rVert^2 + \alpha \lVert w \rVert^2$ ดังนั้น shrinkage ที่แท้จริงคือ $\alpha/n$
  ต่อ eigenvalue หนึ่งหน่วยของ $X^\top X/n$ ที่ $n \approx 2000$ และ $\alpha = 10$:

  $$
  \alpha/n = 0.005 \Rightarrow \text{effective df} \approx 32 \approx \text{OLS}
  $$

  สำหรับ target ที่ signal อธิบาย variance ได้เพียง ~10% ค่า $\alpha$ ที่เหมาะควรทำให้
  effective df อยู่ราว 5–15 ซึ่งต้องการ $\alpha \approx 200\text{–}3000$
- **นัยสำคัญ:** ถ้า grid เดิมจบที่ 10 แปลว่า **ชน boundary = grid แคบเกินไป**
  และ gain ที่ v3 ได้มาจาก **feature ที่เพิ่ม ไม่ใช่ regularization**
- **Grid ใหม่ที่เสนอ:** $\alpha \in \{3, 10, 30, 100, 300, 1000, 3000\}$
  เลือกโดย inner-block CV → ไม่กิน spec budget ตามกฎ G-2
- **เกณฑ์:** รับถ้า RMSE ลดลง ≥ 1%
- **ผลที่คาด:** +1 ถึง +3pp R²_OS สำหรับ ADVANC ด้วยแรงงานเกือบเป็นศูนย์

### H-D3 — Extra Trees regularization
`P1` · `cost 0.5d` · `spec: 0` (ผ่าน H-E1)

- **สมมติฐาน:** `min_samples_leaf=5` ต่ำเกินไปสำหรับ target ที่เป็น noise ~90%
- **Grid:** `min_samples_leaf` ∈ {5, 10, 20, 50, 100}, `max_features` ∈ {0.3, 0.5, 1.0},
  `max_depth` ∈ {None, 8, 12} — เลือกโดย inner-block CV
- **เหตุผล:** v3 พบว่า `max_features=sqrt` ให้ 0.4860 vs `1.0` ให้ 0.4827 — ต่างกัน 0.7%
  ซึ่งบอกว่า surface ค่อนข้างแบน แต่ยังไม่เคยลอง leaf size ใหญ่กว่า 5 เลย
- **เกณฑ์:** รับถ้า RMSE ลดลง ≥ 0.5%

### H-D4 — Tick-lattice ordinal model
`P0` · `cost 3d` · `spec: 3`

> **นี่คือข้อเสนอเชิงโครงสร้างที่สำคัญที่สุดในเอกสารนี้**

- **ข้อเท็จจริงที่ v3 มองข้าม:** ทั้ง $L_t$ และ $P_t$ อยู่บน tick grid เดียวกัน ดังนั้น
  $y = P - L$ **เป็นจำนวนเท่าของ tick เสมอ** ยืนยันจากตาราง error ของ v3 เอง —
  ADVANC: +5.00/+4.00/+3.00/−4.00 (เท่าของ 1.00); KBANK: −2.00/+2.00/+1.50 (เท่าของ 0.50)
- **การแจกแจงที่แกะได้จาก tick metrics ของ B0:**

  | $y$ (หน่วย tick) | ADVANC ($h$=1.00) | KBANK ($h$=0.50) |
  |---|---:|---:|
  | 0 | 36.08% | 42.16% |
  | ±1 | 45.29% | 46.08% |
  | ±2 | 13.53% | 9.80% |
  | ≥±3 | 5.10% | 1.96% |

- **สมมติฐาน:** ปัญหานี้ไม่ใช่ continuous regression แต่เป็น **ordinal classification บน support
  ที่มีเพียง ~7 ค่า** การ model การแจกแจงบน lattice โดยตรงแล้วใช้ conditional mean
  $\hat y = \sum_k k\,h\,\hat P(k)$ เป็น point forecast จะให้ RMSE ดีกว่าหรือเท่ากับ regression
- **เหตุผล:** $E[y \mid X]$ คือ **Bayes-optimal point forecast ภายใต้ squared loss**
  และการ model การแจกแจงเต็มรูปแบบทำให้ใช้ประโยชน์จาก asymmetry/skew ได้
  ซึ่ง regression บน conditional mean เพียงอย่างเดียวทำไม่ได้
- **ประโยชน์ที่ได้ฟรีพร้อมกัน:**
  1. **Task 2 (up/down):** $P(y > 0) = \sum_{k>0}\hat P(k)$ — และแก้ปัญหาว่า
     **36–42% ของวันมี $y = 0$ พอดี** ซึ่งเป็นสัดส่วนใหญ่มากที่ binary classifier จัดการไม่ได้
  2. **Task 1 (even/odd):** $P(\text{even}) = \sum_{k : L + kh \text{ เป็นเลขคู่}} \hat P(k)$
     — คำนวณตรงจาก lattice ไม่ต้อง fit classifier แยก
  3. **Prediction interval จริง** สำหรับ presentation
  4. **ตอบครบทั้ง 3 tasks ของวิชาด้วยโมเดลเดียว**
- **Implementation:** binning $k \in \{-3, -2, -1, 0, +1, +2, +3\}$ โดยรวม tail เข้า ±3
  ใช้ (ก) multinomial logistic, (ข) `HistGradientBoostingClassifier` multiclass,
  (ค) ordinal logistic (proportional odds)
- **เกณฑ์:** รับถ้า `RMSE_raw` ของ conditional mean ไม่แย่กว่า champion regression เกิน 1%
  **และ** 3-class direction accuracy เพิ่ม ≥ 3pp **และ** ผ่าน `DEV_ELIGIBLE`
  (เกณฑ์ผ่อนบน RMSE เพราะ deliverable หลักคือการปลดล็อก Task 1/2)
- **เงื่อนไขตก:** D0.4 พบว่า $y/h$ ไม่เป็นจำนวนเต็ม > 2% ของแถว (แปลว่า L และ P
  อยู่คนละ tick band บ่อยกว่าที่คิด)

### H-D5 — Quantile / distributional regression
`P1` · `cost 1d` · `spec: 1`

- **สมมติฐาน:** `HistGradientBoostingRegressor(loss='quantile')` ที่ q ∈ {0.1, 0.25, 0.5, 0.75, 0.9}
  ให้ทั้ง point forecast (จาก quantile ที่ integrate) และ uncertainty band
- **เหตุผล:** ทางเลือกที่เบากว่า H-D4 ถ้า lattice approach ล้มเหลว และให้ prediction interval เหมือนกัน
- **เกณฑ์:** รับเป็น backup ถ้า H-D4 ตก; วัดด้วย pinball loss + coverage ของ 80% interval
- **⚠:** median forecast ไม่ใช่ MSE-optimal — ต้อง integrate quantiles เพื่อประมาณ mean

### H-D6 — ANN repair (ตอบ requirement ของวิชา)
`P0` · `cost 2d` · `spec: 2`

- **ข้อเท็จจริง:** v3 ได้ R²_OS = **−106.32%** (ADVANC) และ **−284.30%** (KBANK)
- **การวินิจฉัย:** นี่ **ไม่ใช่** "ANN ไม่เหมาะกับปัญหานี้" — โมเดลที่ทำนายค่าคงที่เท่ากับค่าเฉลี่ย
  จะได้ R²_OS ≈ 0 การได้ −284% แปลว่า RMSE เกือบ 2 เท่าของ baseline = **setup พัง**
- **สาเหตุที่ระบุได้จากรายงาน:**
  | ปัญหา | หลักฐานจาก v3 | การแก้ |
  |---|---|---|
  | Over-parameterized | MLP(32,16) ≈ **1,552 พารามิเตอร์** บน training block ~1,000–2,000 แถว | ลดเป็น `(16,)` หรือ `(8,4)` → คุมพารามิเตอร์ ≲ n/10 |
  | ไม่ regularize | `alpha` default = 1e-4 | `alpha` ∈ {0.1, 1.0, 10.0} เลือกด้วย inner-block CV |
  | ไม่มี early stopping | "หลาย fit blocks ชน `max_iter=500` พร้อม training loss ต่ำ" | `early_stopping=True`, `n_iter_no_change=20`, `validation_fraction=0.15` |
  | Target ไม่ scale | ไม่ระบุใน v3 | standardize target หรือใช้หน่วย tick ([H-B1](#h-b1--target-ในหน่วย-tick)) |
  | Seed variance | ไม่มี seed averaging | **ensemble 5–10 seeds แล้วเฉลี่ย — บังคับตามกฎ G-9** |
- **เป้าหมายที่สมจริง:** **R²_OS ∈ [0%, +5%]** ไม่ใช่ชนะ champion
  ทฤษฎีบอกว่าบน $n \approx 1000$, 32 features, SNR ~10% ANN ชนะ Ridge ไม่ได้
- **⚠ หมายเหตุ:** `early_stopping` ของ sklearn ใช้ random split ซึ่งสำหรับ time-series เป็น
  การละเมิดลำดับเวลาเล็กน้อย — แต่เกิดภายใน training partition เท่านั้น ไม่มี lookahead
  ข้าม block ยอมรับได้ถ้าบันทึกไว้ในเอกสาร
- **เกณฑ์:** รับเป็น "ANN ที่ใช้งานได้" ถ้า R²_OS > 0 บนอย่างน้อยหนึ่งหุ้น
- **คุณค่าที่แท้จริง:** การเล่าว่า *"เราแก้ ANN จาก −284% เป็น +3% ด้วย ablation 5 ขั้น
  พร้อมอธิบายด้วย bias-variance ว่าทำไมโมเดลใหญ่กว่าถึงแพ้"* **เป็นเนื้อหา presentation
  ที่ดีกว่าตัวเลข champion มาก** และตอบ requirement ของวิชาได้จริง

### H-D7 — ANN ทางเลือก: 1D-CNN / GRU บน raw sequence
`P2` · `cost 2d` · `spec: 1`

- **สมมติฐาน:** ANN ที่มีเหตุผลจริงคือโมเดลที่เรียน feature เอง ไม่ใช่ MLP บน engineered feature
  ใช้ 1D-CNN หรือ GRU ขนาดเล็ก (8–16 units) บน sequence ของ return 24–36 แท่งดิบ
- **เหตุผล:** MLP บน 32 feature ที่ engineer มาแล้วซ้ำซ้อนกับสิ่งที่ Ridge ทำได้ดีกว่า
  แต่ CNN/GRU บน raw sequence เรียน intraday shape ที่ feature ยังไม่ครอบคลุมได้
- **เกณฑ์:** รับถ้า R²_OS > 0 และไม่แย่กว่า H-D6
- **ผลที่คาด:** ยังไม่ชนะ ET แต่เป็น ANN section ที่น่าสนใจกว่ามากใน presentation
- **⚠:** ด้วย ~1,000 training samples sequence model จะ overfit หนัก
  ต้อง dropout สูง + width เล็ก + seed ensemble + early stopping ครบทุกอย่าง

### H-D8 — LightGBM / XGBoost with proper regularization
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** v3 ลอง `HistGradientBoosting` (C17–C18) แล้วแพ้ ET แต่ยังไม่เคย tune
  `min_child_samples`, `reg_lambda`, `subsample` อย่างจริงจัง
- **เกณฑ์:** รับถ้าชนะ ET บน `RMSE_raw`
- **ผลที่คาด:** marginal — priority ต่ำเพราะ ET/HistGB มักให้ผลใกล้กันบนข้อมูลขนาดนี้

### H-D9 — Weighted least squares
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** WLS ด้วยน้ำหนัก $\propto 1/\hat\sigma_t^2$ เป็นรูปแบบ model ของ
  [H-B2](#h-b2--volatility-normalized-target) — ทดสอบทั้งสองแบบเพื่อดูว่า
  ผลมาจากการเปลี่ยน target หรือการเปลี่ยน loss
- **Gate:** ทำเฉพาะเมื่อ D0.2 ผ่าน

### H-D10 — Two-stage: zero-inflation model
`P2` · `cost 1.5d` · `spec: 1`

- **สมมติฐาน:** $y = 0$ เกิดขึ้น 36–42% ของวัน ซึ่งสูงมาก แยกเป็นสองขั้น:
  (1) classify $\mathbb{1}[y = 0]$ (2) regress magnitude เมื่อ $y \ne 0$
  แล้วรวมเป็น $\hat y = P(y \ne 0) \cdot E[y \mid y \ne 0]$
- **เหตุผล:** mass ที่ศูนย์ใหญ่มากจนอาจดึงโมเดล regression ทั้งตัวให้ shrink เกินจำเป็น
- **ความสัมพันธ์กับ H-D4:** เป็น special case ของ lattice model — ถ้าทำ H-D4 แล้วอาจไม่ต้องทำข้อนี้
- **เกณฑ์:** รับถ้าชนะ H-D4 บน RMSE

### H-D11 — Robust loss (Huber) สำหรับ MAE parity
`P2` · `cost 0.5d` · `spec: 1`

- **สมมติฐาน:** v3 ยอมรับว่า MAE แพ้ B0 (KBANK 0.3715 vs 0.3608) Huber loss จะปรับ MAE ให้ดีขึ้น
- **⚠ คาดว่าจะทำให้ RMSE แย่ลง** เพราะ Huber จะ shrink มากกว่า MSE ในวัน tail
  ซึ่งเป็นวันที่กิน SSE 55%
- **วัตถุประสงค์:** ทำเป็น **secondary specification เพื่อรายงาน** ไม่ใช่ candidate สำหรับ deploy
  เพื่อแสดงว่าเข้าใจ trade-off ระหว่าง metric — มีค่าใน presentation
- **เกณฑ์:** รับเป็น reporting spec ถ้า MAE ชนะ B0 ทั้งสองหุ้น

### สิ่งที่ **ห้าม** ทำในกลุ่มนี้

**อย่าพยายามแก้ "prediction shrink เข้าหาศูนย์"** วันที่ actual gap +5.00 แต่ทำนาย −0.091
**ไม่ใช่บั๊ก** ภายใต้ squared loss กับ SNR ~10% การ shrink คือพฤติกรรมที่ถูกต้องทางคณิตศาสตร์

ถ้าคูณ prediction ด้วย $k > 1$ เพื่อให้ "กล้าทำนาย": $\text{MSE}(k) = \sigma_y^2 - 2k\,\text{Cov}(y,\hat y) + k^2\sigma_{\hat y}^2$
ซึ่งมี optimum ที่ $k^* = \text{Cov}/\sigma_{\hat y}^2$ **ถ้าโมเดล calibrate อยู่แล้ว $k^* = 1$
ทุกค่า $k > 1$ จะเพิ่ม MSE** ใช้ D0.3 ตรวจ: slope ≈ 1 → ไม่มีอะไรให้แก้; slope > 1.2 → ค่อยพิจารณา

---

## 7. Group E — Optimization & Selection Protocol

### H-E1 — Inner-block hyperparameter selection
`P0` · `cost 1d` · `spec: 0`

> **นี่คือคำตอบต่อคำถาม "ควร optimize v3 ให้ดีที่สุดก่อนไหม"**

- **ปัญหา:** การกลับไป tune hyperparameter บน OOF ชุดเดิมที่เห็นผลแล้ว = p-hacking dev set ตัวเอง
  และขัดกับสิ่งที่ v3 เขียนไว้เอง: *"ไม่มีการสุ่ม hyperparameter search หลังเห็นผล"*
- **วิธีแก้:** ย้าย hyperparameter selection **เข้าไปข้างใน walk-forward block**
  ใช้ inner time-split บน training rows เท่านั้น (เช่น 80/20 ตามลำดับเวลาภายใน block)
  แบบนี้ tuning กลายเป็น **ส่วนหนึ่งของ estimator** ไม่ใช่การเลือกบน validation
- **ผลที่ได้:**
  1. ไม่กิน spec budget → 1 spec = 1 estimator ที่ tune ตัวเองได้
  2. Protocol-clean → ลงทะเบียนได้โดยไม่ละเมิดกฎเดิม
  3. ปลดล็อก [H-D2](#h-d2--widened-regularization-grid), [H-D3](#h-d3--extra-trees-regularization),
     [H-B5](#h-b5--exponential-sample-weighting), [H-D6](#h-d6--ann-repair-ตอบ-requirement-ของวิชา) ทั้งหมดพร้อมกัน
- **ต้นทุน:** เวลา fit เพิ่มขึ้นตามขนาด grid × จำนวน block
  KBANK ปัจจุบันใช้ 60.64 วินาที/spec สำหรับ 24 blocks → grid 7 ค่าจะเป็น ~7 นาที ซึ่งยอมรับได้
  (**แต่ต้องไม่กระทบ live path** เพราะ production ใช้โมเดลที่ fit ไว้แล้ว ไม่ refit)
- **เกณฑ์:** ไม่มีเกณฑ์ผ่าน/ไม่ผ่าน — เป็นการเปลี่ยน protocol ที่ต้องทำ

### H-E2 — Spec budget & multiplicity correction
`P0` · `cost 0.25d` · `spec: 0`

- **ข้อเสนอ:** ลด budget จาก 20 → **16 specs ต่อหุ้น** และรายงาน winner's-curse-adjusted estimate
  ควบคู่กับ OOF R²_OS ดิบเสมอ
- **สูตรที่ใช้รายงาน:** $\text{adjusted} \approx \text{observed} - E[\max_n] \times \text{SE}$
  โดย $E[\max_{16}] \approx 1.77$
- **เหตุผล:** ตัวเลข 9.28%/12.94% ที่รายงานใน v3 มีแนวโน้มสูงเกินจริง 3–5pp
  การรายงานทั้งสองค่าเป็นความซื่อสัตย์ทางสถิติที่ตรวจสอบได้

### H-E3 — Seed ensembling เป็นส่วนหนึ่งของ spec
`P1` · `cost 0.25d` · `spec: 0`

- **สมมติฐาน:** ET 500 trees และ MLP มี seed variance ที่ไม่ควรเข้ามาปนกับ model selection
  การเฉลี่ยผลจาก 5 seeds ทำให้การเปรียบเทียบ spec สะอาดขึ้นและลด RMSE เล็กน้อย
- **เกณฑ์:** ทำเป็น default ตามกฎ G-9 ไม่ต้องทดสอบ

### H-E4 — Decision rule ปรับปรุง
`P2` · `cost 0.5d` · `spec: 0`

- **ข้อเสนอ:** เพิ่มเงื่อนไข **stability** เข้าไปใน `DEV_ELIGIBLE`:
  R²_OS ของ fold ที่แย่ที่สุดต้อง > −2% (ปัจจุบันแค่ต้องบวก 2/3 folds)
- **เหตุผล:** F3 อ่อนกว่าอย่างเห็นได้ชัด (4.94%/6.70%) และเป็น fold ที่ใกล้ live window ที่สุด
  เกณฑ์ปัจจุบันยอมให้ spec ที่พังใน 1 fold ผ่านได้
- **⚠:** การเพิ่มเกณฑ์หลังเห็นผล v3 = การเปลี่ยนกฎกลางเกม ต้อง disclose ให้ชัดว่าเป็น
  เกณฑ์ของ **v4** ไม่ใช่การ re-judge v3

---

## 8. Group F — Multi-task Unification (Task 1/2/3)

> **ช่องว่างที่ใหญ่ที่สุด:** v3 ครอบคลุมเฉพาะ Task 3 แต่วิชากำหนดสามงาน

### H-F1 — โมเดลเดียวตอบครบสามงาน
`P0` · `cost 1d` (ต่อยอดจาก H-D4) · `spec: 0`

- **สมมติฐาน:** lattice distribution จาก [H-D4](#h-d4--tick-lattice-ordinal-model)
  ให้คำตอบทั้งสามงานโดยไม่ต้อง fit โมเดลเพิ่ม
- **การ derive:**

  | Task | สูตร |
  |---|---|
  | **Task 3** — regression | $\hat P = L + \sum_k k\,h\,\hat P(k)$ |
  | **Task 2** — up/down | $P(\text{up}) = \sum_{k>0}\hat P(k)$, $P(\text{flat}) = \hat P(0)$, $P(\text{down}) = \sum_{k<0}\hat P(k)$ |
  | **Task 1** — even/odd | $P(\text{even}) = \sum_{k \,:\, L+kh \text{ เป็นเลขคู่}} \hat P(k)$ |

- **ข้อดี:** สอดคล้องกันโดยอัตโนมัติ (ทำนายราคาขึ้นแต่บอกทิศลงไม่ได้), ประหยัดเวลา,
  และเป็นเนื้อหา presentation ที่แข็ง
- **เกณฑ์:** ทำเมื่อ H-D4 ผ่าน

### H-F2 — นิยาม Task 2 ให้ชัดเจน
`P0` · `cost 0.25d` · `spec: 0`

- **ปัญหาที่ต้องตัดสินก่อน:** **36–42% ของวันมี $y = 0$ พอดี** (ราคาปิด = ราคา ณ cutoff)
  binary up/down classifier จัดการกับกรณีนี้ไม่ได้
- **ต้องตัดสินและประกาศก่อน live:**
  1. นิยาม up/down เทียบกับอะไร — $L_t$ (ราคาที่ cutoff) หรือ $P_{t-1}$ (ราคาปิดวันก่อน)?
     **ถ้าเทียบกับ $P_{t-1}$ สัดส่วน flat จะน้อยกว่ามากและปัญหาง่ายขึ้น**
  2. จัดการ tie อย่างไร — 3-class, หรือ 2-class โดยรวม flat เข้ากับ down?
  3. baseline คืออะไร — majority class หรือ "ทำนาย flat เสมอ"?
- **หมายเหตุ:** v3 มี `3-class direction accuracy` และ `non-flat direction accuracy` อยู่แล้ว
  (ADVANC 40.78% vs B0 36.08%; KBANK 44.31% vs 42.16%) — โครงมีแล้ว แค่ต้องยกระดับเป็น deliverable
- **⚠:** ถ้านิยามเทียบ $P_{t-1}$ นี่กลายเป็นการทำนาย daily direction ซึ่งเป็นปัญหาที่ยากกว่ามาก
  และ closing-gap framework ของ v3 จะไม่พอ ต้องมี feature เพิ่มสำหรับทิศทางรายวัน
  **ต้องเคลียร์กับอาจารย์ก่อน**

### H-F3 — นิยาม Task 1 (even/odd) และความคาดหมายที่สมจริง
`P1` · `cost 0.5d` · `spec: 0`

- **ปัญหานิยาม:** "even/odd" ของอะไร? ต้องเคลียร์:
  - ADVANC: $h = 1.00$ ราคาเป็นจำนวนเต็ม → even/odd ของจำนวนเต็มบาท ตรงไปตรงมา
  - KBANK: $h = 0.50$ ราคาเป็น $x.00$ หรือ $x.50$ → even/odd ของอะไร?
    ส่วนจำนวนเต็ม? เลขหลักสุดท้ายในหน่วยสตางค์?
- **ความคาดหมายที่ต้องประกาศล่วงหน้า:** ถ้า $L_t$ เป็นเลขคู่และ $h$ = 1.00
  $$
  P(\text{even}) = P(k \text{ คู่}) = \hat P(0) + \hat P(\pm2) + \dots \approx 36.1\% + 13.5\% + \sim2\% \approx \mathbf{51.5\%}
  $$
  **นี่คือ ceiling ที่แทบเป็น coin flip** ต่อให้ conditional บน feature ก็คาดว่าจะได้ 53–56%
- **เกณฑ์:** รับถ้า accuracy > majority-class baseline อย่างมีนัยสำคัญ (paired test)
- **⚠ สิ่งที่ต้องเขียนในรายงาน:** ต้องประกาศ **ก่อน** live ว่างานนี้แทบไม่มี signal เชิงโครงสร้าง
  และ accuracy ที่สูงกว่า 55% บน 18 วัน (18 ตัวอย่าง!) **คือ noise ไม่ใช่ skill**
  บน n=18 standard error ของ accuracy ≈ 11.8pp → ต้องได้ ~74% ถึงจะมีนัยสำคัญที่ 95%

---

## 9. Group G — Operational & Production

> **กลุ่มนี้คือ P0 ที่แท้จริง** — ไม่มีข้อใดในนี้เสร็จ = ส่งไม่ได้ = คะแนนศูนย์
> ไม่ว่าโมเดลจะดีแค่ไหน

### H-G1 — Implement `confirm-predict`
`P0` · `cost 1.5d`

Fit R2 หนึ่งครั้ง, สร้าง prediction S2 ครบ 242 วัน, hash/lock ก่อนเปิด label, ตรวจ reproducibility

**เกณฑ์:** รันซ้ำสองครั้งได้ hash เดียวกัน; ไม่มี label ใดถูกอ่านก่อน lock

### H-G2 — Implement `confirm-score`
`P0` · `cost 1d`

Verify locked hash ก่อน join label; รายงาน aggregate + staleness slices + paired CI;
ตัดสิน `SUPPORTED` / `INCONCLUSIVE` / `NOT_SUPPORTED` / `INVALID` **ครั้งเดียว**

### H-G3 — Implement `deploy-predict` + R3 refit
`P0` · `cost 1.5d`

ใช้ specification ที่ freeze เท่านั้น, fit ถึง `2026-08-25`, **ห้าม retune จาก S2**

### H-G4 — Reconcile cutoff contract
`P0` · `cost 0.5d`

- **ปัญหา:** v3 ใช้ `15:59` แต่ project-level `README.md` และ `configs/default.yaml` ใช้ `15:45`
- **⚠ ข้อนี้เปลี่ยนคำตอบของ Group A ทั้งกลุ่ม:** ถ้าเป็น 15:45 จริง origin จะเป็น
  15:40 (10m) / 15:45 (5m/1m) และ blind horizon จะเป็น 50–55 นาที → gain จาก 5m/1m เปลี่ยนหมด
- **ต้องเคลียร์ก่อน 6 ก.ย.** ไม่งั้น Group A ทั้งกลุ่มทำไม่ได้
- **หมายเหตุ:** กติกาวิชาระบุ "ส่งอย่างช้า 30 นาทีก่อนตลาดปิด" ถ้าตลาดปิด 16:35–16:40
  deadline ตามกติกาคือ ~16:05 การเลือก 16:00 เป็น conservative ที่ปลอดภัย

### H-G5 — End-to-end latency benchmark
`P0` · `cost 1d`

- **สถานะปัจจุบัน:** มีแค่ development runtime (ADVANC 3.40 วิ, KBANK 60.64 วิ สำหรับ 24 blocks refit)
  ซึ่ง **ห้ามนำไปอ้างว่า production ผ่าน** เพราะ live path รวม data arrival, freshness check,
  feature build, I/O, hash/lock, สองหุ้น และ failure handling
- **ต้องวัด:** p50/p95/max ของ fetch → validate → feature → predict → hash/lock
- **SLO ที่เสนอ:** p95 ≤ 30 วินาที และเหลือ slack ≥ 15 วินาทีก่อน deadline
- **⚠ ข้อนี้เป็น gate ของ [H-A2](#h-a2--1m-bars-origin-1559)** — ไม่ผ่าน = ไม่ใช้ 1m

### H-G6 — 5-day operational dry run
`P0` · `cost 5d` (รันคู่ขนาน)

- **ใช้ `S3_DEAD_ZONE`** (`2026-08-26`–`2026-09-25`) ซึ่งมีข้อมูลตลาดจริงแต่ไม่มี pinned label
  → รัน pipeline เต็มรูปแบบได้โดยไม่กิน S2
- **เกณฑ์:** prediction lock ก่อน 16:00 ทุกวัน, ครบทั้งสองหุ้น, fallback/incident rehearsal ผ่าน
- **นี่คือกิจกรรมที่มี expected value ต่อคะแนนสูงที่สุดในสัปดาห์ที่ 3**

### H-G7 — Point-in-time event ledgers
`P1` · `cost 1.5d`

Half-day sessions, halt/SP, XR, ceiling/floor — ปิด v3 limitation #7 และ #8
และเป็น **prerequisite ของ [H-C1](#h-c1--f4-index--corporate-event-calendar)**

### H-G8 — Fallback rehearsal + incident runbook
`P1` · `cost 0.5d`

ซ้อมทั้ง 4 ชั้น: ML champion → `FALLBACK_RW` → `FALLBACK_PREVCLOSE` → ไม่สร้างแถว
รวมถึงกรณี `SHORT_SESSION_UNSCHEDULED` และ `L_SOURCE_MISMATCH` ใหม่จาก [H-A7](#h-a7--dual-source-cross-check-ของ-l_t)

### H-G9 — Live data arrival monitoring
`P1` · `cost 0.5d`

ปิด v3 limitation #4 — historical data มี `bar_end` แต่ไม่มีหลักฐาน arrival time จริง ณ 15:59
live pipeline ต้อง log ingestion timestamp ทุกแท่งและ alert ถ้า arrival > cutoff − 30 วินาที

### H-G10 — ปิด governance incident dispositions
`P0` · `cost 0.5d`

ปิด disposition ของ 3 เหตุการณ์ที่ค้างใน v3 (bounded-loader bypass, commit cadence,
NC3 run หลัง freeze) **โดยไม่แก้ immutable evidence**

---

## 10. Group H — Evaluation & Reporting

### H-H1 — ประกาศ power analysis ก่อน live
`P0` · `cost 0.25d`

- **สิ่งที่ต้องเขียนใน presentation ครั้งที่ 1 (ก่อน 26 ก.ย.):**
  > "หน้าต่างทดสอบจริงมี 18 วันทำการ ด้วย SE ที่สเกลจาก development เราคาดว่า live R²_OS
  > จะอยู่ในช่วง −16% ถึง +35% (ADVANC) และมีโอกาสประมาณ 24% ที่จะอ่านค่าได้ติดลบ
  > **ทั้งที่โมเดลมี predictive skill จริง** ดังนั้นเราจะไม่ตีความผล live ว่าเป็นหลักฐาน
  > ยืนยันหรือหักล้างโมเดล"
- **เหตุผล:** นี่คือ **สิ่งที่มีค่าที่สุดต่อคะแนน presentation ทั้งหมดในเอกสารนี้**
  เพราะเป็น scientific narrative ที่แข็งกว่าตัวเลขโมเดลใดๆ และแสดงว่าเข้าใจข้อจำกัดของการวัด
- **การส่งมอบ:** ตาราง §0.1 พร้อมกราฟ distribution ของ live R²_OS ที่จำลองจาก bootstrap

### H-H2 — ประกาศเมตริกหลักให้ชัดก่อน
`P0` · `cost 0.25d`

- **ปัญหา:** ถ้าเมตริกของวิชาคือ **RMSE สัมบูรณ์** → [H-A1/A2](#h-a1--5m-bars-origin-1555) คือทางที่ถูก
  ถ้าเป็น **skill เหนือ baseline** → 5m/1m อาจทำให้ตัวเลขดูแย่ลงทั้งที่แม่นขึ้นจริง
- **ต้องเคลียร์กับอาจารย์ก่อน 6 ก.ย.** และรายงานทั้งสองค่าเสมอไม่ว่าคำตอบคืออะไร

### H-H3 — Out-of-fold permutation importance แบบจัดกลุ่ม
`P1` · `cost 1d`

แทน impurity/coefficient importance ที่ v3 ใช้ — ปิด limitation #11
จัดกลุ่มตาม family (F0/F0C/F1/F2/F3/F4/F5/F6/F7) เพื่อจัดการ correlated features

### H-H4 — Prediction interval coverage
`P1` · `cost 0.5d`

จาก [H-D4](#h-d4--tick-lattice-ordinal-model)/[H-D5](#h-d5--quantile--distributional-regression)
— รายงาน empirical coverage ของ 50%/80%/95% interval เทียบ nominal
เป็น diagnostic ที่ v3 ไม่มีเลยและเป็นเนื้อหา presentation ที่ดี

### H-H5 — Slice analysis ที่ขยาย
`P1` · `cost 0.5d`

เพิ่ม slice ตาม event day ([H-C1](#h-c1--f4-index--corporate-event-calendar)),
tick band, และ $\hat\sigma$ quintile เข้าไปในชุด slice เดิม (fold/year/session/XD/quality/staleness)

---

## 11. Spec budget และ config ladder v4

**Budget: 16 specifications ต่อหุ้น** (ลดจาก 20 ตามกฎ G-1)
Hyperparameter grid ที่เลือกด้วย inner-block CV **ไม่นับ** ตามกฎ G-2

| Config | Model / Feature / History | สมมติฐานที่ทดสอบ | Symbol |
|---|---|---|---|
| `C20` | v3 champion บน 5m data | H-A1 | ทั้งสอง |
| `C21` | v3 champion บน 1m data | H-A2 | ทั้งสอง (ถ้า latency ผ่าน) |
| `C22` | Ridge + inner-CV alpha (3–3000) / FS1 / decay | H-D2, H-B5, H-E1 | ทั้งสอง |
| `C23` | ET + inner-CV leaf/depth / FS3 / decay | H-D3, H-B5, H-E1 | ทั้งสอง |
| `C24` | **Blend `C22` + `C23` 50/50** | H-D1 | ทั้งสอง |
| `C25` | Blend `C22` + `C23` + PCA-Ridge 1/3 | H-D1 | ทั้งสอง |
| `C26` | Multinomial logistic บน tick lattice | H-D4 | ทั้งสอง |
| `C27` | HistGB multiclass บน tick lattice | H-D4 | ทั้งสอง |
| `C28` | Ordinal logistic (proportional odds) | H-D4 | ทั้งสอง |
| `C29` | Champion + FS4 (event calendar) | H-C1 | ทั้งสอง |
| `C30` | Champion + FS5 (anchor + microstructure) | H-C2, H-C3 | ทั้งสอง |
| `C31` | Champion + FS6 (market factor) | H-A5, H-C4 | ทั้งสอง |
| `C32` | Champion + peer family | H-A4 | ADVANC เท่านั้น |
| `C33` | MLP repaired (16,) + seed ensemble | H-D6 | ทั้งสอง |
| `C34` | 1D-CNN บน raw sequence | H-D7 | ทั้งสอง |
| `C35` | **Reserve** | — | — |
| `C36`* | Huber (reporting only, ไม่ deploy) | H-D11 | ทั้งสอง |
| `C37`* | Vol-normalized target (ถ้า D0.2 ผ่าน) | H-B2 | ทั้งสอง |

\* `C36`/`C37` เป็น conditional spec ที่ใช้ reserve budget

**ถ้าเวลาไม่พอ ให้ตัดตามลำดับนี้:** `C34` → `C28` → `C31` → `C25` → `C21`
**ห้ามตัด:** `C20`, `C22`, `C23`, `C24`, `C26`, `C29`, `C33`

---

## 12. ตารางเวลา 23 วัน

| ช่วง | วัน | งาน | Owner gate |
|---|---|---|---|
| **W0** | 3–6 ก.ย. (พฤ–อา) | **D0 diagnostics ทั้ง 14 ข้อ** + เริ่ม H-G1 + **H-G4 เคลียร์ cutoff** + H-H2 เคลียร์เมตริก | ต้องได้ D0.1–D0.5, D0.10 ครบ |
| **W1a** | 7–9 ก.ย. (จ–พ) | ตัดสมมติฐานจากผล D0 → **freeze pre-registration 9 ก.ย. 23:59** + H-G2 | Pre-registration signed |
| **W1b** | 10–13 ก.ย. (พฤ–อา) | รัน develop v4 ชุด 1: `C20`–`C25` (data + tuning + blend) | ทุก spec ผ่าน as-of assertions |
| **W2a** | 14–16 ก.ย. (จ–พ) | รัน develop v4 ชุด 2: `C26`–`C34` + **ตัดสิน v3-vs-v4 บน S1 OOF 16 ก.ย.** | Champion frozen |
| **W2b** | 17–18 ก.ย. (พฤ–ศ) | **เปิด `S2_SEALED` ครั้งเดียว** → `confirm-predict` + `confirm-score` | Verdict บันทึกครั้งเดียว |
| **W3a** | 19–22 ก.ย. (ส–อ) | H-G3 `deploy-predict` + R3 refit + **H-G5 latency benchmark** | SLO p95 ≤ 30 วิ |
| **W3b** | 23–25 ก.ย. (พ–ศ) | **H-G6 dry run** บน S3 + H-G8 fallback rehearsal + **Presentation 1** | Lock ก่อน 16:00 ทุกวัน |
| **LIVE** | 28 ก.ย. – 23 ต.ค. | ส่ง prediction วันละครั้ง 2 หุ้น 3 tasks; บันทึก incident ledger ทุกวัน | ห้ามแก้อะไรระหว่าง window |
| **Post** | 26 ต.ค. – | Score live window, เขียนรายงานสุดท้าย, **Presentation 2** | รายงานทั้ง raw และ adjusted |

**Buffer ที่เหลือ:** ~2 วัน ซึ่งน้อยมาก **ถ้า W0 หรือ W1 ล่าช้าเกิน 1 วัน ให้ตัด Group C
ทั้งกลุ่มทิ้งแล้วเดินหน้าด้วย `C20`+`C22`+`C23`+`C24`+`C26`+`C33` เท่านั้น**

---

## 13. Decision rules

ทั้งหมดต้องลงทะเบียนก่อน 9 ก.ย. และห้ามแก้หลังเห็นผล

### R-1 — เลือก champion v4 บน S1 OOF
```
candidate ต้องผ่าน DEV_ELIGIBLE gates ทั้ง 4 ข้อของ v3 (ไม่ผ่อน)
+ เกณฑ์ใหม่: worst-fold R²_OS > -2%  [H-E4]
จากนั้นจัดอันดับด้วย RMSE_raw ต่ำสุด
tie-break ภายใน 1e-6 บาท → ใช้ config ID ต่ำกว่า
```

### R-2 — v3 vs v4 (ตัดสิน 16 ก.ย.)
```
deploy v4 ก็ต่อเมื่อ:
  RMSE_raw(v4) < RMSE_raw(v3) บน S1 OOF ชุดเดียวกัน ด้วยส่วนต่าง > 1%
  AND v4 ผ่าน DEV_ELIGIBLE ทุกข้อ
  AND negative controls ของ v4 ผ่านครบ (NC3 40 placebo runs, future-perturbation)
  AND latency ของ v4 ผ่าน SLO
มิฉะนั้น → deploy v3 ตามเดิม
```
**หมายเหตุ:** ถ้าเปลี่ยน data resolution การเทียบ RMSE ต้องทำบน **วันชุดเดียวกัน**
และต้องระบุว่าเทียบกับ B0 ตัวไหน (B0@15:50 หรือ B0@15:55)

### R-3 — `S2_SEALED` ใช้ครั้งเดียว
```
เปิด S2 กับ candidate เดียวเท่านั้น (ผลของ R-2)
ห้ามใช้ S2 เลือกโมเดล ห้าม retune จาก S2
ผล SUPPORTED → deploy candidate
ผล INCONCLUSIVE / NOT_SUPPORTED / INVALID → deploy B0_RW ทั้ง specification
```

### R-4 — ตัดสินแยกรายหุ้น
```
KBANK และ ADVANC ตัดสินเป็นสอง operational decisions แยกกัน
ถ้าหุ้นใดไม่ผ่าน → ใช้ B0_RW สำหรับหุ้นนั้น
ห้ามให้ผลของอีกหุ้น rescue การตัดสิน
```

### R-5 — Fallback ระหว่าง live
```
ชั้น 1: gates ผ่าน → ML champion
ชั้น 2: model input ไม่พร้อม แต่มี L_t ปลอดภัย → L_t (FALLBACK_RW)
ชั้น 3: ไม่มี intraday origin ปลอดภัย → P_{t-1} (FALLBACK_PREVCLOSE)
ชั้น 4: ไม่ใช่วันส่งตามกติกา → ไม่สร้างแถว
ใหม่ใน v4: L_SOURCE_MISMATCH → fail closed ไปชั้น 3
```

### R-6 — Freeze ระหว่าง live window
```
ห้ามเปลี่ยนโมเดล feature post-processing หรือ cutoff ระหว่าง 28 ก.ย. – 23 ต.ค.
ทุกเหตุการณ์ผิดปกติบันทึกใน incident ledger
ห้ามลบวันที่ล้มเหลวออกจากการรายงาน
```

---

## 14. สิ่งที่ตัดสินใจว่า "ไม่ทำ"

การประกาศสิ่งที่ไม่ทำมีค่าเท่ากับการประกาศสิ่งที่ทำ

| ไม่ทำ | เหตุผล |
|---|---|
| **Retune hyperparameter ของ v3 บน OOF ชุดเดิม** | p-hacking dev set ตัวเอง; ขัดกับ protocol ที่ v3 เขียนไว้เอง; headroom < 1–2% แก้ด้วย [H-E1](#h-e1--inner-block-hyperparameter-selection) แทน |
| **หา model family ใหม่เพิ่มเติม** | Ridge/ET/PCA-Ridge ต่างกัน 0.6% (ADVANC) — อยู่ใน noise; family ไม่ใช่คอขวด |
| **แก้ prediction shrinkage ด้วยการคูณสเกล** | เพิ่ม MSE แน่นอนถ้าโมเดล calibrate อยู่แล้ว (ดูท้าย §6) |
| **Clip / winsorize target** | ซ่อน error แทนแก้โมเดล — คงหลักการ v3 |
| **Snap ราคาก่อนส่ง** | สัญญาณเล็กกว่าครึ่ง tick; การ snap จะลบ gain ของโมเดล — คงหลักการ v3 |
| **ขยายไปหุ้นอื่นนอกจาก KBANK/ADVANC** | ไม่มีเวลาทำ data contract + economic rationale + evaluation ใหม่ |
| **Deep learning architecture ใหญ่กว่า 1D-CNN เล็ก** | $n \approx 1000$; ทฤษฎีบอกว่าจะ overfit แน่นอน — [H-D6](#h-d6--ann-repair-ตอบ-requirement-ของวิชา) มีคุณค่ามากกว่า |
| **Stacking ด้วย meta-learner ที่ fit บน OOF** | กิน validation budget และ leakage risk สูง — [H-D1](#h-d1--equal-weight-blend) equal-weight ปลอดภัยกว่าและได้ผลใกล้กัน |
| **ขยาย spec budget เกิน 16** | winner's curse (§0.2) |
| **ตีความผล live window ว่าเป็นหลักฐานเชิงสถิติ** | n=18 ไม่มี power (§0.1) — รายงานเป็น operational evidence เท่านั้น |

---

## 15. Risk register

| # | ความเสี่ยง | ผลกระทบ | ความน่าจะเป็น | การลด |
|---|---|---|---|---|
| R1 | Operational path ไม่เสร็จทันก่อน 26 ก.ย. | **คะแนนศูนย์** | กลาง | Group G เป็น P0 สูงสุด; ตัด Group C ทิ้งได้ทั้งกลุ่ม |
| R2 | Cutoff contract ไม่ถูกเคลียร์ | Group A ทำไม่ได้; อาจส่งผิดเวลา | กลาง | H-G4 deadline 6 ก.ย. |
| R3 | MT5 ไม่มี 5m/1m ย้อนหลังพอ | H-A1/A2 ตกทั้งคู่ | กลาง | D0.10 ตรวจก่อน; fallback คือ 10m เดิม |
| R4 | Live window อ่านค่าติดลบ | ดูเหมือนโมเดลล้มเหลว | **20–24% ต่อหุ้น** | [H-H1](#h-h1--ประกาศ-power-analysis-ก่อน-live) ประกาศล่วงหน้า |
| R5 | Latency ไม่ผ่านตอน live | ส่งไม่ทัน = fallback ทุกวัน | กลาง | H-G5 + เลือก 5m แทน 1m |
| R6 | Broker feed ล่ม/ผิดระหว่าง live | prediction และ fallback ผิดพร้อมกัน | ต่ำ–กลาง | [H-A7](#h-a7--dual-source-cross-check-ของ-l_t) dual-source cross-check |
| R7 | v4 ทำให้ผลแย่กว่า v3 | เสียเวลาเปล่า | กลาง | R-2 บังคับให้ fallback ไป v3 อัตโนมัติ |
| R8 | Task 1/2 ไม่มีผลลัพธ์ทันส่ง | ขาด deliverable 2 ใน 3 | **สูง** | [H-D4](#h-d4--tick-lattice-ordinal-model) + [H-F1](#h-f1--โมเดลเดียวตอบครบสามงาน) เป็น P0 |
| R9 | ราคาข้าม tick band ระหว่าง live | tick regime เปลี่ยน โมเดลไม่เคยเห็น | ต่ำ | ADVANC ~270–297 (band 200–400), KBANK ~150–164 (band 100–200) — ห่างขอบพอสมควร; dynamic tick selection รองรับอยู่แล้ว |
| R10 | ตลาดมี regime change ระหว่าง live | skill หายไปหมด | ต่ำ–กลาง | ยอมรับ; F3 อ่อนกว่าอยู่แล้วเป็นสัญญาณ; รายงานตรงไปตรงมา |
| R11 | ทำ v4 เยอะเกินจนไม่มีเวลา dry run | R1 เกิดขึ้น | **สูง** | Buffer rule ใน §12: ล่าช้า 1 วัน = ตัด Group C ทิ้ง |

---

## 16. ภาคผนวก: ตัวเลขอ้างอิงจาก v3

### 16.1 ผล champion

| หุ้น | Config | Model | RMSE | B0 RMSE | R²_OS | 95% CI | MAE | B0 MAE |
|---|---|---|---:|---:|---:|---|---:|---:|
| ADVANC | `C08/B` | Ridge α=10 / FS1 / Gold | 1.1839 | 1.2430 | 9.28% | [4.62%, 14.24%] | 0.8850 | 0.8843 |
| KBANK | `C15/A` | ET 500 / FS3 / Full | 0.4827 | 0.5173 | 12.94% | [7.62%, 18.25%] | 0.3715 | 0.3608 |

### 16.2 Tail structure

| ตัวชี้วัด | ADVANC | KBANK |
|---|---:|---:|
| P90 absolute error | 1.923 บาท | 0.790 บาท |
| สัดส่วน SSE จาก top-10% error days | 54.8% | 51.8% |
| Mean \|actual gap\| ในวันเหล่านั้น | 2.63 บาท | 1.02 บาท |
| Mean \|actual gap\| ทั้งชุด | 0.88 บาท | 0.36 บาท |
| สัดส่วนวันที่ champion ชนะ B0 บน squared error | **43.7%** | **40.6%** |

### 16.3 Fold-level R²_OS

| Fold | ช่วง | ADVANC | KBANK |
|---|---|---:|---:|
| F1 | `2023-07-17`–`2024-03-22` (regime A) | — | — |
| F2 | `2024-03-25`–`2024-12-04` (A→B) | — | — |
| F3 | `2024-12-06`–`2025-08-25` (regime B) | **4.94%** | **6.70%** |

### 16.4 Blind horizon vs bar resolution

| Bar | Origin @ cutoff 15:59 | Blind horizon | RW-scaled RMSE reduction |
|---|---|---:|---:|
| 10m (v3) | 15:50 | 45–50 นาที | baseline |
| 5m | 15:55 | 40–45 นาที | **~5.1%** |
| 1m | 15:59 | 36–41 นาที | **~9.4%** |
| *เทียบ: ML gain ทั้งหมดของ v3* | | | *4.75% / 6.70%* |

### 16.5 Data zones

| Zone | ช่วง | สถานะ |
|---|---|---|
| `S0_SILVER_TRAIN` | `2017-04-07`–`2020-12-30` | training only |
| `S1_GOLD_DEV` | `2021-01-04`–`2025-08-25` | เปิด OOF แล้ว |
| `S2_SEALED` | `2025-08-26`–`2026-08-25` (242 วัน) | `SEALED_NEVER_OPENED` |
| `S3_DEAD_ZONE` | `2026-08-26`–`2026-09-25` | ใช้ dry run ได้ |
| `S4_BLIND` | `2026-09-26`–`2026-10-25` | ~18 วันทำการ |

---

**สถานะเอกสาร:** ร่างเพื่ออนุมัติ · ต้อง sign-off และ freeze ก่อน **9 กันยายน 2026 23:59**
**เจ้าของ:** Big (Athiphat Sunsit)
**อ้างอิงหลัก:** `final_report_version3.md`, `versions3/docs/03_protocol_task3_v3.md`
