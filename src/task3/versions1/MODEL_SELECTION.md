# Task 3 — Model Selection Record

## Decision

ใช้ **delta parameterization** สำหรับทั้ง ADVANC และ KBANK ใน Phase 5–8 แล้ว reconstruct
prediction กลับเป็น raw close หน่วย THB ก่อนคำนวณ metric การตัดสินนี้ใช้ train สำหรับ fit
และ valid สำหรับเลือกเท่านั้น โดย Phase 4 ไม่ materialize ค่า test

## Reference experiment

- feature เดียวกันทั้งสองแบบ: `close_prev`
- models: Linear Regression, Random Forest และ Gradient Boosting
- seed: `42`
- fit แยกต่อ symbol
- metric หลัก: validation MAE บน reconstructed close
- selection rule: เลือก delta เมื่อ median MAE ต่ำกว่า level อย่างน้อย 2%

| Symbol | Median MAE level | Median MAE delta | Relative gain | Selected |
|---|---:|---:|---:|---|
| ADVANC | 16.20984297 | 2.87783659 | 82.25% | delta |
| KBANK | 1.38901093 | 1.31313449 | 5.46% | delta |

ADVANC แสดงข้อจำกัด extrapolation ชัดเจน: validation close สูงสุด 304 บาท ขณะที่ level target
ใน train สูงสุด 240 บาท และ Random Forest level ทำนายสูงสุดเพียง 234.33775339 บาท ส่วน
Random Forest delta หลัง reconstruct ทำนายได้สูงสุด 300.53875554 บาท Gradient Boosting
level ทำนายสูงสุด 236.26298676 บาท ขณะที่ delta ทำนายได้สูงสุด 301.06558006 บาท

สำหรับ KBANK delta ชนะด้วย median MAE 5.46% แม้ผลแต่ละโมเดลไม่ไปทางเดียวกัน จึงเลือกตาม
กฎ median ที่ประกาศไว้ล่วงหน้า ไม่ได้เลือกจากโมเดลตัวใดตัวหนึ่ง

## Baseline outcome

| Symbol | Naive valid MAE | Best reference valid MAE | Skill vs naive |
|---|---:|---:|---:|
| ADVANC | 2.40705128 | 2.46487775 (Linear delta) | -0.02402378 |
| KBANK | 1.29930796 | 1.30018507 (Linear delta) | -0.00067506 |

ไม่มี reference model ใดชนะ naive และ paired-bootstrap CI ของตัวที่ดีที่สุดก็มีขอบล่างไม่เกิน
ศูนย์ จึง **ยังไม่มี production model ที่ผ่านการเลือก** ผลนี้เป็น baseline สำหรับวัด feature และ
candidate models ใน Phase ถัดไป ไม่ใช่เหตุผลให้เปิด test หรือ tune กับ validation ซ้ำโดยไร้ขอบเขต

หลักฐานเต็มอยู่ใน local artifact
`data/processed/task3/baseline/20260826T135434776969Z/` และเกณฑ์ที่ freeze อยู่ใน
[`ACCEPTANCE_CRITERIA.md`](ACCEPTANCE_CRITERIA.md)

## Phase 8 final selection

Canonical local run `20260827T091539899271Z` เลือก Ridge และ MLP เป็นสอง family สำหรับ
ทั้ง ADVANC และ KBANK จาก Phase 7 ranking แล้วประเมิน frozen search space 6 configurations
ต่อ family รวม 12 configurations ต่อ symbol Default configuration จาก Phase 7 ถูกนับรวม
ใน budget และ search ใช้ train rolling-origin folds เท่านั้น

เลือก configuration ที่มี train-CV skill สูงสุดของแต่ละ family เป็น finalist และ freeze model,
preprocessing, feature และ checksum ก่อนอ่าน external valid หนึ่ง batch:

| Symbol | Finalist | Train-CV median skill | Valid MAE | Valid skill | Block-bootstrap CI | ผ่านครบ |
|---|---|---:|---:|---:|---|---|
| ADVANC | Ridge `alpha=1000` | -0.00435579 | 2.43005100 | -0.00955514 | [-0.03934219, -0.00723468] | ไม่ผ่าน |
| ADVANC | MLP `(64,32)` | -0.00622651 | 2.57522450 | -0.06986690 | [-0.27414145, -0.06876463] | ไม่ผ่าน |
| KBANK | Ridge `alpha=1000` | -0.00193283 | 1.29998004 | -0.00051726 | [-0.00304860, 0.00168815] | ไม่ผ่าน |
| KBANK | MLP `(64,)` | -0.00310138 | 1.30126390 | -0.00150537 | [-0.00871490, 0.00491360] | ไม่ผ่าน |

ทุก finalist มี statistical gate, practical gate และ stability gate เป็น `false` จึงไม่มี ML
model ใดผ่านเกณฑ์ที่ freeze ไว้ ผลเลือกสุดท้ายคือ **NaivePersistence** (`prediction =
close_prev`) สำหรับทั้งสอง symbol:

| Symbol | Selected | Valid MAE | Valid MASE | Valid skill |
|---|---|---:|---:|---:|
| ADVANC | NaivePersistence | 2.40705128 | 1.35778287 | 0.00000000 |
| KBANK | NaivePersistence | 1.29930796 | 0.69984890 | 0.00000000 |

Finalist manifest ถูก freeze เวลา `2026-08-27T09:15:54.665258+00:00` ก่อนเปิด valid เวลา
`2026-08-27T09:15:54.665655+00:00` Validation ถูกอ่านหนึ่ง batch ไม่มี protocol deviation
และไม่มี test values หรือ test features ถูกอ่าน/materialize หลักฐานเต็มอยู่ใน local artifact
`data/processed/task3/selection/20260827T091539899271Z/`
