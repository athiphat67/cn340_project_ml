# Train / Valid / Test Split Report

สถานะ: **PASS**

- Dataset: `master-prices-v1-splits`
- Input Master V1 SHA-256: `f1e3f2e6d2e759ae275771bf044fc86f4d235a1b2e8e9d402288e20e3190d223`
- วิธีแบ่ง: chronological date split ตาม `trade_date`; ไม่มี random shuffle

## Boundaries

- `train`: `2016-08-25` inclusive ถึง `2023-08-26` exclusive
- `valid`: `2023-08-26` inclusive ถึง `2025-02-26` exclusive
- `test`: `2025-02-26` inclusive ถึง `2026-09-26` exclusive

## Counts

| Split | KBANK | ADVANC | Total |
|---|---:|---:|---:|
| train | 1,702 | 1,702 | 3,404 |
| valid | 289 | 312 | 601 |
| test | 358 | 358 | 716 |

Reserved rows outside evaluation windows: 0

ข้อกำหนด leakage: สร้าง target ก่อน apply split โดยเฉพาะ Task 2 ที่ต้องใช้ close ของวันซื้อขายก่อนหน้า และ fit scaler/encoder/imputer เฉพาะ train หลังจาก split แล้ว

Test ใช้รายงานผลครั้งสุดท้ายเท่านั้น ห้ามใช้เลือก feature, hyperparameter หรือ model
