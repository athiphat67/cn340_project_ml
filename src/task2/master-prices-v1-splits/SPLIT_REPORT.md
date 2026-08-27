# Train / Valid Split Report

สถานะ: **PASS**

- Dataset: `master-prices-v1-splits` (train/valid only)
- Input Master V1 SHA-256: `f1e3f2e6d2e759ae275771bf044fc86f4d235a1b2e8e9d402288e20e3190d223`
- วิธีแบ่ง: chronological date split ตาม `trade_date`; ไม่มี random shuffle
- อัปเดต 2026-08-27: ตัด `test` split ออกจาก bake-off เพื่อป้องกัน test leakage
  (`test.parquet` ถูกนำออกจาก pipeline) — การประเมินผลใช้ train และ validation เท่านั้น

## Boundaries

- `train`: `2016-08-25` inclusive ถึง `2023-08-26` exclusive
- `valid`: `2023-08-26` inclusive ถึง `2025-02-26` exclusive
- `test`: `2025-02-26` inclusive ถึง `2026-09-26` exclusive — **reserved; not used**

## Counts (included splits)

| Split | KBANK | ADVANC | Total |
|---|---:|---:|---:|
| train | 1,702 | 1,702 | 3,404 |
| valid | 289 | 312 | 601 |
| **Total included** | **1,991** | **2,014** | **4,019** |

Reserved rows outside evaluation windows: 0 (test.parquet excluded from pipeline)

ข้อกำหนด leakage: สร้าง target ก่อน apply split โดยเฉพาะ Task 2 ที่ต้องใช้ close ของวันซื้อขายก่อนหน้า และ fit scaler/encoder/imputer เฉพาะ train หลังจาก split แล้ว

Test ยังคงสงวนไว้สำหรับการรายงานผลครั้งสุดท้ายในอนาคตเท่านั้น ห้ามใช้เลือก feature, hyperparameter หรือ model