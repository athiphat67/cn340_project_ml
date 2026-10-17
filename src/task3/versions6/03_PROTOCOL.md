# Task 3 v6 — Protocol (M1)

- Status: `LOCKED` 2026-10-17 · ใช้กับ M2–M5 ทุกการรัน
- Accepted run: `v6-m1-20261017-a` · code: [pipeline/m1.py](pipeline/m1.py) · config: [configs/m1.yaml](configs/m1.yaml) · test: `tests/test_task3_v6_m1.py`
- ข้อมูล: development เท่านั้น ไม่โหลด sealed ไม่เทรนโมเดล

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions6.pipeline.m1 \
  --config src/task3/versions6/configs/m1.yaml --run-id <new-run-id>
```

Artifacts (Git ignore) ใต้ `artifacts/task3/v6/v6-m1-20261017-a/m1/`

| ไฟล์ | SHA-256 |
|---|---|
| `labels.parquet` (2 หุ้น × 1,118 วัน) | `2061dd9aac51a0acd2bd76542e1776ecb767b28e59eb4f5a524b34a9632f2c1b` |
| `summary.json` | `67d515c8d688a7f1246fb669c3572e637bedbd9fae4ce3c3eb73864f1fc1ff87` |

## สรุปสั้น

ไม้บรรทัดที่ทุกโมเดลต้องชนะคือ **B0 (ทายว่าราคาไม่เปลี่ยน)** และมันแข็งมาก: โมเดลทั้ง 13 ตัวของ v5.3 **ไม่มีตัวไหนผ่านเกณฑ์ D7 เทียบ B0 เลย** ทั้งสองหุ้น
ตัวที่ดีที่สุดคือ Ridge บน ADVANC ที่ชนะ B0 แค่ 0.44% และตกข้อ 2 (ชนะแค่ 2 จาก 4 fold) ดังนั้นการที่ CNN จะชนะต้องชนะด้วยส่วนต่างเล็กมากและสม่ำเสมอ

ตรวจแล้วว่าโค้ดวัดผลถูก: B0 ที่คำนวณจาก L_t ของ v6 ตรงกับ `B0_NO_CHANGE` ของ v5.3 ทุกแถว (740 แถว/หุ้น) และ RMSE รวมของทั้ง 13 โมเดลกับ B0 ตรงกับ `metrics.json` ของ M4 ทุกตัว (ต่างกัน 0)

## 1. Label (D1, D1a)

| | นิยาม |
|---|---|
| `L_t` | close ของแท่ง 1m สุดท้ายที่ `is_complete` และ `bar_end <= 15:59:00` ของวัน t |
| `C_n(t)` | ราคาปิดทางการ raw ของ session ถัดไปในปฏิทิน SET (`official_daily.parquet`) |
| `y` | `log(C_n(t) / L_t)` · ราคาที่ทาย `p = L_t · exp(ŷ)` · `ŷ = 0` คือ B0 |
| ขอบเขต | 1,118 วันต่อหุ้น (origin 2021-01-04 – 2025-08-22) · ไม่มีแถว label หาย · population ตรง digest ของ v5.3 (ตรวจใน `load_population`) |

การกระจายของ `y` บน development (ข้อมูลสำรวจ ไม่ใช่ผลโมเดล):

| | mean | std | min | max | y = 0 พอดี | นอก ±5% |
|---|---:|---:|---:|---:|---:|---:|
| KBANK | +0.04% | 1.48% | −8.2% | +8.9% | 12.3% | 0.81% |
| ADVANC | +0.07% | 1.27% | −5.9% | +7.2% | 14.6% | 0.36% |

ส่วนที่นอก ±5% ที่ใช้ bin ริมสุดของ H6 มี 0.4–0.8% ของวัน ตรงกับที่ research plan ประมาณไว้ (~0.5%)
การสเกล y ด้วยสถิติ fit บน inner-train ของแต่ละ fold เป็นงานของ M2 (ไม่ใช่ M1)

## 2. Fold (D8)

Outer fold คือ 4 purged expanding fold ของ v5.3 ตามเดิม (`development_folds_v53.json`) validation รวม 740 แถว/หุ้น

| Fold | train | purged | **inner-train** | gap | **inner-val** | inner-val เริ่ม | outer validation |
|---:|---:|---:|---:|---:|---:|---|---:|
| 1 | 377 | 1 | 301 | 1 | 75 | 2022-04-05 | 186 |
| 2 | 563 | 1 | 449 | 1 | 113 | 2022-11-21 | 185 |
| 3 | 748 | 1 | 597 | 1 | 150 | 2023-06-30 | 185 |
| 4 | 933 | 1 | 745 | 1 | 187 | 2024-02-06 | 184 |

กฎ: inner-val = 20% ท้ายของ train (ปัดเศษแบบ `round`) ตามเวลา · ตัด 1 session ก่อน inner-val ออก (label ของวันสุดท้ายใน inner-train คือราคาปิดของวันแรกใน inner-val) · inner-train เหลือ 301 วันใน fold 1 ตามที่ D8 เตือนไว้
digest ของ inner-train/inner-val ทุก fold อยู่ใน `summary.json` · scaler, normalization และสเกล y fit บน inner-train เท่านั้น · early stopping ดู inner-val · ไม่ refit · ห้ามใช้ outer validation เลือก epoch/hyperparameter/seed

## 3. Metric และเกณฑ์ชนะ (D7)

Metric หลักคือ pooled row-level price RMSE หน่วยบาท ต่อหุ้น (740 แถว) ไม่เฉลี่ย RMSE ราย fold · ตัดสิน KBANK / ADVANC แยกกัน · prediction ที่ไม่ finite = technical failure (โค้ด `score` โยน error) ห้ามปัดเศษ/clip/แทนด้วย B0

ผ่านครบ 5 ข้อต่อหุ้น (`evaluate_gates`, ตั้งค่าใน `configs/m1.yaml`):

1. pooled RMSE เฉลี่ยข้าม seed ต่ำกว่าตัวเทียบ
2. ชนะ ≥ 3 จาก 4 fold (RMSE ราย fold เฉลี่ยข้าม seed)
3. ไม่มี fold ที่แย่กว่าตัวเทียบเกิน 5%
4. pooled MAE แย่กว่าตัวเทียบไม่เกิน 1%
5. ทุก seed มี pooled RMSE ต่ำกว่าตัวเทียบ

**ตัวเทียบที่สุ่มได้** (เช่น H5): ใช้ค่าเฉลี่ย 3 seed ของตัวเทียบเป็นตัวเทียบเดียว และข้อ 5 เทียบแต่ละ seed กับค่าเฉลี่ยนั้น (เพิ่มตอน M2, [05_M2_REPORT.md](05_M2_REPORT.md) §4)

Secondary (รายงาน ไม่ตัดสิน): MAE, median AE, P95 AE, mean signed error, RMSE skill = 1 − RMSE/RMSE_B0, ผลราย fold ที่ `score` คำนวณให้แล้ว · ทิศทางของ `C_n(t) − L_t`, DM test และ block bootstrap เพิ่มใน M3 ถ้าต้องใช้

## 4. Baseline ที่ต้องชนะ

**B0** (`p = L_t`) ไม่ fit ตัดสิน H1

| | RMSE รวม | MAE รวม | median AE | P95 AE | RMSE fold 1 / 2 / 3 / 4 |
|---|---:|---:|---:|---:|---|
| KBANK | **1.7515** | 1.2669 | 1.00 | 3.50 | 1.787 / 1.541 / 1.518 / 2.099 |
| ADVANC | **3.1674** | 2.1784 | 1.75 | 6.00 | 2.017 / 2.119 / 3.516 / 4.392 |

**13 โมเดล v5.3 M4** (A01–A10, B01–B03) โหลดจาก `predictions.parquet` แล้ว join ด้วย (symbol, origin, target, fold) · ทุกแถวมี `cutoff_price` และ `actual_close` ตรงกับ L_t และ C_n(t) ของ v6 · รายงานเท่านั้น ไม่ใช่เกณฑ์ตัดสิน

| โมเดล | KBANK RMSE (skill vs B0) | ADVANC RMSE (skill vs B0) |
|---|---|---|
| A01 Ridge | 1.775 (−1.3%) | **3.154 (+0.4%)** |
| A02 DT | 1.789 (−2.2%) | 3.221 (−1.7%) |
| A03 ET | 1.781 (−1.7%) | **3.155 (+0.4%)** |
| A04 RF | 1.814 (−3.5%) | 3.204 (−1.2%) |
| A05 XGB | 1.820 (−3.9%) | 3.220 (−1.7%) |
| A06 LGBM | 1.843 (−5.2%) | 3.224 (−1.8%) |
| A07 CAT | 1.787 (−2.0%) | 3.182 (−0.5%) |
| A08 ANN1 | 1.841 (−5.1%) | 3.246 (−2.5%) |
| A09 ANN2 | 2.125 (−21.3%) | 3.671 (−15.9%) |
| A10 Hurdle | 1.863 (−6.4%) | 3.246 (−2.5%) |
| B01 Flat MLP | 2.395 (−36.7%) | 4.104 (−29.6%) |
| B02 GRU | 2.171 (−23.9%) | 4.361 (−37.7%) |
| B03 TCN | 2.804 (−60.1%) | 4.507 (−42.3%) |

เกณฑ์ D7 ข้อที่ตก: KBANK ทุกตัวตกข้อ 1 (RMSE ไม่ต่ำกว่า B0) · ADVANC มีแค่ Ridge ที่ตกข้อเดียว คือข้อ 2 (ชนะ 2 จาก 4 fold: ชนะ fold 3 และ 4 แพ้ fold 1 และ 2) ส่วน ET ตกข้อ 2 และ 4

ข้อสังเกตสำหรับ M2+: neural model ที่ v5.3 ลอง (A08, A09, B01–B03) แพ้ B0 หนักสุด จึงเดาได้ว่า hybrid ของ v6 จะชนะยาก ผลลบจาก M2/M3 จึงไม่ใช่ความผิดพลาดของ pipeline

## 5. สิ่งที่ M1 ยังไม่ทำ (ย้ายไป M2)

| ตัวเทียบ | เหตุผล |
|---|---|
| network ตัวเลขอย่างเดียว (H5) และภาพอย่างเดียว | เป็น network เดียวกับ hybrid ถอดสาขาออก ต้องมี architecture (D9) ก่อน จึงสร้างตอน M2 ตามตาราง milestone |
| สเกล y, normalization ของภาพ, 7 features F0 | fit บน inner-train ต่อ fold เป็นส่วนของ training code ใน M2 |

## 6. Population ที่ต้องเช็กทุกครั้ง

ทุกโมเดลต้องให้ prediction ครบ 740 แถว/หุ้นตามคีย์ (symbol, origin, target, fold) เดียวกับ `labels.parquet` ก่อนคำนวณเกณฑ์ · แถวไหนทายไม่ได้ต้องรายงานเป็น technical failure ห้ามตัดทิ้ง
