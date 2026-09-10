# EXP_M1_BASELINE — Reference Baseline Pipeline

- `experiment_id`: `EXP_M1_BASELINE`
- Phase / milestone: `M1`
- Parent / champion: none; this experiment *creates* the champion that `M2` challenges
- Protocol revision: `5.1-phase0`
- Status: `PRE_DECLARED`
- Declared on: `2026-09-10`, **before the runner existed and before any Phase 1 result was seen**

## 1. Research question

ระบบ end-to-end ที่ง่ายที่สุดทำงานถูกต้องครบวงจรหรือไม่ และโจทย์ยากแค่ไหน
เมื่อวัดด้วย pooled out-of-fold price RMSE บน population ที่ freeze แล้ว

## 2. Economic rationale

ก่อนจะอ้างว่าข้อมูลหรือโมเดลใดเพิ่มคุณค่า ต้องมี reference ที่รู้ที่มาทุกบรรทัดก่อน
`B0_NO_CHANGE` คือสมมติฐาน random-walk ที่ราคาปิดคือราคาล่าสุดที่เห็น
`B1_TRAIN_MEAN` ทดสอบว่ามี drift คงที่ให้กินหรือไม่
`B2_OLS_F0` ทดสอบว่าความสัมพันธ์เชิงเส้นล้วนบน F0 พอจะเอาชนะ random walk ได้หรือไม่

## 3. Major hypothesis ที่เปลี่ยน

ไม่มี — นี่ไม่ใช่ challenger เป็นการสร้าง reference configuration
ทุกแกน (target, data, features, folds, metrics) มาจากสิ่งที่ freeze แล้วใน `M0` และ `MD`

## 4. Frozen inputs (ห้ามเปลี่ยนใน experiment นี้)

| แกน | ค่า | มาจาก |
|---|---|---|
| Target | `T1_GAP`, inverse `ŷ_price = L_t + ŷ` | `registries/target_manifest.json` |
| Population | 1,119 sessions, `eligible_dates_sha256 = b749fb45…` | `registries/scoring_manifest.json` |
| Folds | expanding 378 / 186 / 185 / 185 / 185, purge 0 | `registries/development_folds.json` |
| Features | `F0_V5_MINIMAL` 8 ตัว ไม่มี imputation | `03_PROTOCOL.md` §5 |
| Metrics | pooled OOF price RMSE ต่อหุ้น + secondary ตาม §7 | `03_PROTOCOL.md` §7 |
| Data | PIT snapshot `development/` เท่านั้น | `registries/pit_snapshot_manifest.json` |

## 5. Models

`B0_NO_CHANGE`, `B1_TRAIN_MEAN`, `B2_OLS_F0` เท่านั้น
**ไม่รวม** `A0_RIDGE` / `A1_EXTRATREES` — สองตัวนั้นเป็น target-selection anchor ของ `M0`
ไม่ใช่ candidate ใน model-family decision (`03_PROTOCOL.md` §6)

## 6. Config, seed, budget

- Config: `configs/phase0.yaml` (frozen protocol config ที่ใช้ร่วมทุก phase)
- Seed: ไม่ต้องใช้ — ทั้งสามโมเดล deterministic (B0 ไม่ fit, B1 คือ mean, B2 คือ pseudoinverse)
- Budget: 1 run + 1 replay เพื่อพิสูจน์ byte-level reproducibility

## 7. Pass / park / reject criteria — ประกาศก่อนเห็นผล

`M1` เป็น milestone ที่วัด **ความถูกต้อง** ไม่ใช่ความแม่น จึงไม่มีเกณฑ์ RMSE

`PASS` เมื่อครบทุกข้อ:

1. hard gate ผ่านทั้งหมด รวม `DATA_READINESS`, `EXACT_FOLD_MANIFEST`, `TARGET_FROZEN`,
   `FINAL_TEST_ISOLATION`, `COMPARISON_POPULATION`
2. coverage = 100% — ทุก (symbol, model, fold) ทำนายครบทุกแถวที่ fold manifest กำหนด
3. non-finite prediction = 0 และ fallback ที่ใช้ = 0
4. รันซ้ำจาก config เดียวกันได้ผล byte-identical
5. per-fold metrics ครบทั้ง 4 fold ทั้งสองหุ้น

`FAIL` เมื่อข้อใดข้อหนึ่งไม่ผ่าน → เป็น technical failure ต้องแก้ defect
**ไม่ใช่** `REJECT` และไม่ใช่หลักฐานว่าโจทย์ทำไม่ได้

**ประกาศล่วงหน้า:** ถ้า `B2_OLS_F0` แพ้ `B0_NO_CHANGE` ถือว่า `M1` ยัง `PASS` ได้
ตาม `02_MILESTONES.md` §5 — Phase 1 ไม่ได้บังคับว่า learned model ต้องชนะ naive baseline
แต่ต้องรายงานตามจริงและห้ามอ้างว่ามี predictive signal

## 8. Expected artifacts

```text
artifacts/task3/v5/phase1/<run-id>/
├── predictions.parquet       per symbol × model × fold × date
├── metrics.json              aggregate + per-fold, primary + secondary
├── coverage.json             expected vs produced rows, non-finite, fallbacks
├── timing.json               fit/predict seconds per model per fold
├── verification.json         hard gates
└── run_manifest.json         digests, folds, status
```

Frozen output: `registries/baseline_reference_manifest.json` — champion ตั้งต้นของ `M2`

## 9. Failure handling

- gate ไม่ผ่าน → runner `raise` และ manifest บันทึก `status: FAIL` พร้อมชื่อ gate
- prediction หาย/ไม่ finite → เป็น technical failure ทันที ห้าม fallback ห้ามลบแถว (`03_PROTOCOL.md` §7)
- ถ้าพบ defect ที่กระทบ `M0`/`MD` ต้องหยุด ทำ impact analysis และ mark evidence เดิมเป็น
  `INVALIDATED` ตาม `02_MILESTONES.md` §2.3
