# Task 3 v4.1 — มอง gap เป็นการกระจายของจำนวน tick แทนเงินบาท: ไม่ช่วยเกิน Ridge (STOP ทั้งสองหุ้น)

| รายการ | ค่า |
|---|---|
| ประเภทงาน | proof of concept (PoC) ข้างทางของ v4 — ไม่เปลี่ยนผลหรือ protocol ของ v4 |
| หุ้น | KBANK, ADVANC |
| สิ่งที่ทาย | ราคาปิดทางการวันเดียวกัน (บาท) จาก origin = แท่ง 1 นาทีล่าสุดที่ `bar_end ≤ 15:59` |
| สิ่งที่เปลี่ยน | ตัวแทนของเป้าหมาย: จาก "gap เป็นบาท" (regression) เป็น "ความน่าจะเป็นของแต่ละจำนวน tick" (classification) |
| สถานะ | **COMPLETE — STOP ทั้ง KBANK และ ADVANC** · ไม่เปิด final test |
| ช่วงทำงาน | 2026-09-07 – 2026-09-08 |
| แหล่งตัวเลข | [`versions4_1/RESULTS.md`](../../versions4_1/RESULTS.md) · [`versions4_1/README.md`](../../versions4_1/README.md) |

---

## 0. TL;DR

- **คำถาม**: ถ้าให้โมเดลทายความน่าจะเป็นของ "ขยับกี่ tick" แล้วถอดเป็นราคาคาดหวัง จะได้ RMSE ต่ำกว่า Ridge ที่ทาย gap เป็นบาทตรง ๆ ไหม
- **ผล**: ไม่ — ordinal logit ดีกว่า Ridge เล็กมาก (KBANK −0.0008 บาท, ADVANC −0.0015 บาท) แต่ CI 95% คร่อมศูนย์ทั้งคู่ · multinomial logit แพ้ Ridge
- **ข้อสรุป**: หยุดแนวทางนี้ และคง direct gap regression เป็นแนวทางหลัก

## 1. ปัญหาและเป้าหมาย

v4 พบว่า gap เป็นจำนวนเต็มของ tick และ 0 tick เกิดราว 40% ของวัน — ถ้าโมเดลรู้รูปร่างนี้ อาจทายได้ดีกว่าการถดถอยบนบาท

**เกณฑ์ GO (ล็อกใน `configs/poc.yaml` ก่อนรัน)** ต่อหุ้นต่อ classifier ต้องผ่านทุกข้อ:
1. pooled RMSE ต่ำกว่าทั้ง B0 และ Ridge
2. ชนะ Ridge ≥ 2 จาก 3 fold และไม่มี fold แย่กว่าเกิน 0.02 บาท
3. MAE ไม่แย่กว่า Ridge เกิน 0.02 บาท
4. tail tick MAE ไม่แย่กว่า Ridge เกิน 1 tick (ถ้ามีแถว tail)
5. CI 95% paired block bootstrap ของ squared-loss difference เทียบ Ridge อยู่ต่ำกว่า 0
6. coverage เท่ากันและทุก leakage/tick gate ผ่าน

ไม่ครบข้อใดข้อหนึ่ง = STOP · การผ่านเป็นแค่เหตุผลให้เพิ่ม candidate ไม่ใช่ผลยืนยัน

## 2. ข้อมูล

- ช่วงกำหนด class support: train prefix 2021-01-04 – 2023-07-14
- validation: F1–F3 เดิมของ v4 · ประชากรร่วม KBANK 510 วัน, ADVANC 508 วัน

| หุ้น | แถว train | K (ครอบ ≥ 99%) | ครอบจริง | 0 tick | tail ล่าง/บน |
|---|---:|---:|---:|---:|---:|
| KBANK | 545 | 4 | 99.82% | 40.37% | 0 / 1 |
| ADVANC | 544 | 3 | 99.45% | 35.66% | 1 / 2 |

## 3. การเตรียมข้อมูลและ feature

- feature: FS1 ของ v4 (32 ตัว) — ไม่เพิ่มอะไร
- `true_tick = ladder_index(ราคาปิด) − ladder_index(origin)` เดินบนขั้นราคาจริงของ SET (เช่น 24.90 → 25.00 → 25.25 → 25.50 = +3 tick)
- คลาส −K … +K + หางสองด้าน · ค่าตัวแทนของหางมาจาก training pool ของ block เท่านั้น
- ถอดเป็นราคาด้วย `Σ p_c × ราคาของคลาส c` (ไม่ใช้ argmax)

## 4. วิธีแบ่งข้อมูลและการกัน leakage

expanding walk-forward 27 fit block ต่อหุ้น (fit ใหม่ทุก 18 วันทำการ) · gate L-D01, target isolation, L-D03, L-D04, L-D08,
tick mapping ตามวันที่, class support จาก train เท่านั้น และ probability รวมเป็น 1 — **ผ่านทั้งหมด**

## 5. Baseline

B0 (ราคา 15:59) และ **Ridge บน gap** (ตัวที่ classifier ต้องชนะ)

## 6. โมเดลและการออกแบบการทดลอง

MULTINOMIAL_LOGIT และ ORDINAL_LOGIT · 162 fit · **ไม่มีการค้น hyperparameter**

## 7. Metric

RMSE บาท (หลัก) · MAE · tick MAE · exact tick · ภายใน ±1 tick · RPS (ranked probability score)

## 8. ผลลัพธ์

| หุ้น | โมเดล | RMSE (บาท) | MAE | tick MAE | ±1 tick | Δ squared loss เทียบ Ridge [CI 95%] | ผล |
|---|---|---:|---:|---:|---:|---|---|
| KBANK | B0 | 0.4985 | 0.3500 | 0.700 | 90.4% | — | |
| KBANK | Ridge | 0.4775 | 0.3581 | 0.680 | 89.4% | — | |
| KBANK | Multinomial | 0.4975 | 0.3676 | 0.735 | 88.6% | [+0.0021, +0.0457] | STOP (แพ้ทั้ง 3 fold) |
| KBANK | Ordinal | **0.4768** | **0.3567** | 0.713 | 89.8% | [−0.0046, +0.0034] | STOP (CI คร่อม 0) |
| ADVANC | B0 | 1.1333 | 0.8051 | 0.815 | 84.1% | — | |
| ADVANC | Ridge | 1.1052 | 0.8400 | **0.825** | 84.5% | — | |
| ADVANC | Multinomial | 1.1144 | 0.8425 | 0.853 | 84.1% | [−0.0200, +0.0694] | STOP (ชนะ 1/3 fold) |
| ADVANC | Ordinal | **1.1037** | **0.8373** | 0.848 | 84.7% | [−0.0205, +0.0143] | STOP (CI คร่อม 0) |

CI = paired block bootstrap ของ mean squared-loss difference (บาท²) · block 18 วัน · 5,000 รอบ · seed 20260908 · ค่าติดลบเข้าข้าง classifier

→ **สิ่งนี้หมายความว่า** การบอกโมเดลว่า "ราคาขยับเป็นขั้น" ไม่ได้เพิ่มข้อมูลทำนาย — ordinal ดีกว่า Ridge ไม่ถึง 0.002 บาท ซึ่งเล็กกว่าความไม่แน่นอนมาก

## 9–11. Ablation / Error analysis / Explainability

- ablation ในตัว: multinomial (ไม่รู้ลำดับ) เทียบ ordinal (รู้ลำดับ) — ordinal ดีกว่าทั้งสองหุ้น แต่ไม่ชนะ Ridge
- tail: KBANK validation ไม่มีแถว |tick| > K จึงประเมิน tail ไม่ได้ · ADVANC มี 3 แถว ordinal ดีกว่า Ridge ~0.04 tick (ตัวอย่างน้อยเกินสรุป)

## 12. ข้อจำกัด

- เป็นหลักฐานจาก development (F1–F3) ไม่ใช่ final test
- ใช้ FS1 อย่างเดียว · ไม่จูน · K กำหนดจาก train prefix ช่วงเดียว
- ตัวอย่าง tail น้อยมาก

## 13. ข้อสรุปและงานต่อ

**หยุด** tick-classification แบบนี้ · ข้อเสนอ T4_TICK_GAP (หาร gap ด้วย tick) ถูกบันทึกเป็น candidate ใน v5 แต่ไม่ได้รับเข้า เพราะสำหรับ KBANK เป็นแค่การเปลี่ยนสเกลเชิงเส้น

## 14. Reproducibility

```bash
.venv/bin/python -m pytest tests/test_task3_v4_1_tick_classification.py -q
.venv/bin/python -m src.task3.versions4_1 --config src/task3/versions4_1/configs/poc.yaml
```

run หลัก `20260907T194706Z-6dd82f` · reproduction `20260907T195028Z-6dd82f` — prediction 4,072 แถว ตรงกันทุกค่า (ต่างสูงสุด 0.0)
