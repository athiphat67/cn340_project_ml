# Task 3 v4.1 — Tick-classification proof of concept

PoC นี้ตอบคำถามเดียว: การเปลี่ยน representation ของ closing gap จากเงินบาทเป็น distribution
ของจำนวน official SET ticks ช่วยลด validation RMSE หรือไม่ โดยไม่เปลี่ยน target สุดท้าย
ซึ่งยังเป็น official raw daily close หน่วยบาท

## Scope

- หุ้น: KBANK และ ADVANC
- Origin: close ของแท่ง 1min ล่าสุดที่ `bar_end <= 15:59 Asia/Bangkok`
- Training prefix สำหรับกำหนด class support: `2021-01-04..2023-07-14`
- Validation: F1–F3 เดิมจาก v4 แบบ expanding walk-forward และ block 18 วัน
- Features: `FS1` เดิม
- Models: `B0`, direct `RIDGE`, `MULTINOMIAL_LOGIT`, `ORDINAL_LOGIT`
- ไม่มี hyperparameter search และไม่อ่าน S2/final test

## Target และ decoding

`true_tick = ladder_index(official_close) - ladder_index(origin)` ใช้ ladder ที่เดินข้ามราคา
แต่ละ band ได้จริง เช่น `24.90 -> 25.00 -> 25.25 -> 25.50 = +3 ticks`

`K` คือจำนวนเต็มน้อยที่สุดที่ครอบ absolute tick target อย่างน้อย 99% ของ training prefix
ค่าที่ต่ำกว่า `-K` และสูงกว่า `+K` เป็น absorbing tails ตัวแทน tail มาจาก empirical tick
distribution ใน training pool ของ fit block เท่านั้น

Classifier คืน probability ของทุก class แล้วถอดเป็น
`expected_price = sum(probability * class_price_at_that_origin)` ไม่ใช้ argmax เป็นราคา

## GO/STOP

ตัดสินแยกต่อหุ้นและต่อ classifier ตามค่าที่ pin ใน `configs/poc.yaml` ต้องผ่านพร้อมกัน:

1. pooled RMSE ต่ำกว่าทั้ง B0 และ Ridge
2. ชนะ Ridge อย่างน้อย 2 จาก 3 folds และไม่มี fold แย่กว่าเกิน 0.02 บาท
3. MAE ไม่แย่กว่า Ridge เกิน 0.02 บาท
4. เมื่อ validation มี tail rows: tail tick MAE ไม่แย่กว่า Ridge เกิน 1 tick; หากไม่มี tail
   row ให้รายงานว่าไม่มีหลักฐาน tail และไม่ถือว่าแย่ลงโดยอัตโนมัติ
5. 95% paired block-bootstrap CI ของ squared-loss difference เทียบ Ridge อยู่ต่ำกว่า 0
6. coverage เท่ากันและทุก leakage/tick gate ผ่าน

ไม่ครบข้อใดข้อหนึ่งคือ `STOP` โดยไม่จูนเกณฑ์หลังเห็นผล การผ่าน PoC เป็นเพียงเหตุผลให้เพิ่ม
candidate เข้า governed experiment ไม่ใช่ผลยืนยันจาก untouched test

## Run

```bash
.venv/bin/python -m pytest tests/test_task3_v4_1_tick_classification.py -q
.venv/bin/python -m src.task3.versions4_1 \
  --config src/task3/versions4_1/configs/poc.yaml
```

Artifacts เขียนใต้ `artifacts/task3/v4_1/tick_classification/<run_id>/` และถูก `.gitignore`
กันไว้ ผลสรุปขนาดเล็กหลังรันอยู่ใน `RESULTS.md`
