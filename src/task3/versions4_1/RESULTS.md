# Task 3 v4.1 — Tick-classification PoC results

สถานะ: **COMPLETE — STOP ทั้ง KBANK และ ADVANC**

Run หลัก: `artifacts/task3/v4_1/tick_classification/20260907T194706Z-6dd82f/`

Reproduction: `artifacts/task3/v4_1/tick_classification/20260907T195028Z-6dd82f/`

ทั้งสอง run ใช้ code-plus-M2-dependency digest `6dd82f`, ให้ prediction 4,072 แถวและ
probability/metric/decision
ตรงกันทุกค่า (`max numeric difference = 0.0`) หลังตัดเฉพาะ timestamp/run ID ออกจาก report แล้ว
report เหมือนกันทุก field

## Scope และ integrity

- Training prefix ที่ใช้กำหนด `K`: `2021-01-04..2023-07-14`
- Validation: F1–F3 เดิม; 27 fit blocks ต่อหุ้น; fit ใหม่ทุก 18 วันทำการ
- ประชากรร่วม: KBANK 510 วัน, ADVANC 508 วัน
- Features: FS1 จำนวน 32 features; models ใช้วันเดียวกันทั้งหมด
- Fits: 162; ไม่มี hyperparameter search
- ไม่อ่าน S2/final test
- Gates `L-D01`, target isolation, `L-D03`, `L-D04`, `L-D08`, date-aware tick mapping,
  training-only class support และ probability simplex ผ่านทั้งหมด

## Training class support

| Symbol | Training rows | K (≥99%) | Observed coverage | Zero ticks | Lower/upper tail rows |
|---|---:|---:|---:|---:|---:|
| KBANK | 545 | 4 | 99.82% | 40.37% | 0 / 1 |
| ADVANC | 544 | 3 | 99.45% | 35.66% | 1 / 2 |

ราคา origin และ label ทุกแถวที่ใช้ผ่าน official-ladder mapping รวมถึงกรณีข้าม price band
ไม่มี off-grid row ถูกแก้หรือ snap เงียบ ๆ

## Validation metrics

### KBANK

| Model | RMSE (บาท) | MAE | Tick MAE | Exact tick | Within ±1 tick | RPS |
|---|---:|---:|---:|---:|---:|---:|
| B0 | 0.498527 | 0.350000 | 0.700000 | 41.96% | 90.39% | — |
| RIDGE | 0.477525 | 0.358098 | 0.680392 | 45.10% | 89.41% | — |
| MULTINOMIAL_LOGIT | 0.497458 | 0.367627 | 0.735483 | 43.53% | 88.63% | 0.051872 |
| ORDINAL_LOGIT | **0.476769** | **0.356745** | 0.713342 | 44.31% | 89.80% | 0.050120 |

- Multinomial แพ้ Ridge `+0.019933` บาท RMSE และแพ้ทั้ง 3 folds; 95% CI ของ mean
  squared-loss difference = `[+0.002143, +0.045731]` → **STOP**
- Ordinal ดีกว่า Ridge เพียง `-0.000756` บาทและชนะ 2/3 folds แต่ 95% CI
  `[-0.004556, +0.003382]` คร่อมศูนย์ → **STOP**
- Validation ไม่มีแถว `|tick| > K` จึงประเมิน tail error โดยตรงไม่ได้; รายงานเป็นข้อจำกัด
  ไม่ใช่หลักฐานว่า tail ดีหรือแย่

### ADVANC

| Model | RMSE (บาท) | MAE | Tick MAE | Exact tick | Within ±1 tick | RPS |
|---|---:|---:|---:|---:|---:|---:|
| B0 | 1.133335 | 0.805118 | 0.814961 | 38.58% | 84.06% | — |
| RIDGE | 1.105233 | 0.840000 | **0.824803** | 37.99% | 84.45% | — |
| MULTINOMIAL_LOGIT | 1.114424 | 0.842520 | 0.853315 | 37.99% | 84.06% | 0.076850 |
| ORDINAL_LOGIT | **1.103721** | **0.837283** | 0.847779 | 38.39% | 84.65% | 0.076140 |

- Multinomial แพ้ Ridge `+0.009191` บาทและชนะเพียง 1/3 folds; 95% CI
  `[-0.019982, +0.069374]` → **STOP**
- Ordinal ดีกว่า Ridgeเพียง `-0.001512` บาทและชนะ 2/3 folds แต่ 95% CI
  `[-0.020494, +0.014308]` คร่อมศูนย์ → **STOP**
- มี validation tail 3 แถว Ordinal tail tick MAE ดีกว่า Ridgeประมาณ `0.037` tick แต่ sample
  เล็กเกินไปสำหรับข้อสรุป

CI ทุกช่วงข้างต้นเป็น paired block-bootstrap ของ mean squared-loss difference หน่วยบาท²
ใช้ block 18 วัน, 5,000 replicates, seed `20260908`; ค่าติดลบเข้าข้าง classifier

## Decision

**พอแค่นี้สำหรับ tick-classification formulation นี้ และคง direct closing-gap regression เป็น
แนวทางหลัก**

Ordinal ให้ point estimate ดีกว่า Ridge เล็กน้อยทั้งสองหุ้น แต่ขนาด improvement ต่ำกว่า
0.002 บาทและ uncertainty คร่อมศูนย์ จึงยังพิสูจน์ไม่ได้ว่า tick representation เพิ่ม predictive
value จริง ส่วน multinomial แพ้ Ridge โดยตรง ไม่มีเหตุผลรองรับการจูนต่อหลังเห็น validation

ข้อสรุปนี้เป็น development evidence ไม่ใช่ untouched-test confirmation และไม่เปลี่ยนผลหรือ
protocol ของ v4/M4 ที่มีอยู่
