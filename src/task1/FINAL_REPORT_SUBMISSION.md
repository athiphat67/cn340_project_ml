# Task 1 Final Report — Coursework Submission V1

วันที่จัดทำ: 10 กันยายน 2026  
งาน: จำแนกว่าราคาปิดทางการของหุ้นอยู่บน SET tick ลำดับคู่ (`Even`) หรือคี่ (`Odd`)  
หุ้น: `ADVANC`, `KBANK`

## ผลที่ส่ง

| หุ้น | รุ่นที่เลือก | โมเดลสุดท้ายใน bundle | Accuracy จาก walk-forward | Balanced accuracy | จำนวนที่ถูก |
|---|---|---|---:|---:|---:|
| ADVANC | V3.4.1 history workflow | Extra Trees, 192 trees, depth 8, min leaf 12 | **57.33%** | 57.05% | 172/300 |
| KBANK | V3.10 soft-gated workflow | Random Forest 2 ตัว: binary flip + absolute movement, แล้วรวมด้วย soft gate | **57.00%** | 57.09% | 171/300 |

ค่า Accuracy เป็นผลของ workflow ที่ทายครบ 300 วันต่อหุ้นบน Development cohort เดิม
แบ่งตามเวลาและเลือกวิธีภายใน chronological inner folds ค่าเหล่านี้ไม่ใช่คะแนน Test
ของโมเดลที่ refit ใหม่ และไม่มีการใช้ sealed Test ที่เริ่มวันที่ 12 มิถุนายน 2026

## นิยามโจทย์และข้อมูล

เวลา `15:45 Asia/Bangkok` คือเวลาที่สร้างคำทำนาย ส่วน label คือ parity ของราคา
ปิดทางการภายหลัง โดยคำนวณ `tick_index = raw_close / official_SET_tick_size(raw_close)`
แล้วใช้ `tick_index mod 2` จึงเป็นการทาย `Even/Odd` ไม่ใช่การทายว่าหุ้นขึ้นหรือลง

ข้อมูลฝึกที่ถูก pin ไว้คือ feature dataset จากข้อมูลแท่ง 1 นาที 7 หุ้น:
`ADVANC`, `KBANK`, `BBL`, `KTB`, `SCB`, `TRUE`, `TTB` และ official daily labels
จาก SETSMART/ข้อมูลอ้างอิงของโครงการ ครอบคลุม Development ถึงวันที่ 11 มิถุนายน 2026
ก่อน sealed boundary ทุก feature ใช้ข้อมูลที่จบไม่เกิน 15:45 เท่านั้น

ชุด feature หลักมี 47 ตัว ได้แก่ สถานะราคาและ tick grid, การเปลี่ยนแปลงช่วง 5/15/30 นาที,
ความผันผวน การกลับตัว การเคลื่อนที่จาก previous close ความครบถ้วนของแท่ง,
ประวัติการ flip แบบ lag, ค่าเฉลี่ยตลาด/กลุ่มอุตสาหกรรม, วันในสัปดาห์/เดือน
และตัวบ่งชี้หุ้น โมเดลไม่ได้รับราคาปิดหรือ target ของวันทำนาย

## วิธีเลือกโมเดล

ADVANC ใช้ V3.4.1 ซึ่งตรึง data, feature, scenario, model family และ outer dates
ของ V3 ไว้ แล้วให้ history gate เลือกระหว่างประวัติเต็ม, rolling windows และ exponential
decay ภายใน folds เท่านั้น การ refit สุดท้ายได้ scenario `self_flip_pooled`,
Extra Trees และ policy `control` บนข้อมูล ADVANC 1,154 วันตั้งแต่ 6 กันยายน 2021
ถึง 11 มิถุนายน 2026

KBANK ใช้ V3.10 ซึ่งสร้างคำทำนายจาก Random Forest สององค์ประกอบ:
องค์ประกอบแรกทาย parity flip โดยตรง องค์ประกอบที่สองทาย absolute tick movement
แล้วแปลงกลับเป็น probability ของ final parity ตัวรวม soft gate เรียนจาก chronological
inner OOF เท่านั้น ค่า gate ใช้ `log1p(variation_30)` และ `coverage_30` เป็นบริบท
โมเดลฐานฝึกบน 7,560 แถวของ 7 หุ้นถึงวันที่ 11 มิถุนายน 2026

ทั้งสอง workflow ใช้ seed `340`, threshold `0.5`, chronological split และ fit
imputer/scaler จากข้อมูลฝึกของแต่ละรอบเท่านั้น

## การตรวจสอบ

- replay ผลลัพธ์เดิมครบ 5 outer folds ต่อหุ้น: ความคลาดเคลื่อน probability สูงสุด `1.11e-16` สำหรับ ADVANC และ `5.55e-17` สำหรับ KBANK
- สร้าง label-free snapshot จากแท่ง 1 นาทีจริง 3 วันและตรงกับ feature dataset เดิมสูงสุด `1.11e-16`
- API ปฏิเสธข้อมูลที่มีวันปัจจุบันใน history, แท่งหลัง cutoff, timestamp ผิด timezone, หุ้นไม่ครบ, ราคาไม่อยู่บน tick grid และ feature หาย
- automated tests ทั้ง repository ผ่าน `231 passed, 96 warnings, 19 subtests`
- ชุดทดสอบเฉพาะ submission ผ่าน `18 passed`
- Python syntax, imports, documentation links และ `git diff --check` ผ่าน

## ไฟล์ส่งมอบ

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task1/submission/train.py` | refit โมเดลทั้งสองหุ้นบนข้อมูลที่ checksum ตรงกัน |
| `src/task1/submission/predict.py` | API โหลด bundle และคืนผล Even/Odd |
| `src/task1/submission/predict_day.py` | CLI สร้าง snapshot จากแท่งวันปัจจุบันและทำนาย |
| `src/task1/submission/snapshot.py` | สร้าง 47 feature โดยไม่ใช้ label ของวันปัจจุบัน |
| `src/task1/submission/selection.json` | พารามิเตอร์ การเลือก และ checksum ของหลักฐาน |
| `src/task1/submission/README.md` | คู่มือให้เพื่อนติดตั้ง ฝึก และเชื่อมกับ Task 2/3 |
| `result/task1/task1-coursework-v1/task1_bundle.joblib` | โมเดล ADVANC และ KBANK พร้อม preprocessing |
| `result/task1/task1-coursework-v1/manifest.json` | checksum, environment และ fit metadata |
| `result/task1/task1-coursework-v1/feature_schema.json` | schema ของ input 47 ตัวและ class mapping |
| `result/task1/task1-coursework-v1/verification.json` | หลักฐานการ replay และ smoke test |

Bundle SHA-256: `2bcd2e6d9a131d11be3e8ac7bdc54e6a0bae39b101ac05667c799b0702697f95`

## การใช้ร่วมกับ Task อื่น

```python
from src.task1.submission import load_bundle, build_snapshot, predict_features

bundle = load_bundle("result/task1/task1-coursework-v1")
snapshot = build_snapshot(bars_1m_today, completed_cutoff_history,
                          completed_daily_closes, trade_date)
task1 = predict_features(bundle, snapshot)
```

ผลที่คืนมี `symbol`, `trade_date`, `predicted_class`, `predicted_label`,
`probability_odd`, `probability_even`, `prediction_at` และ `model_version`
ให้ join กับผล Task อื่นด้วย `symbol + trade_date`

## ข้อจำกัด

ผล Development ยังถูกใช้เป็นหลักฐานเลือกส่งงานหลายรอบ จึงมีความเสี่ยง selection bias
และไม่ควรนำเสนอว่าเป็นหลักฐานว่าโมเดลจะได้ 57% หรือสูงกว่านี้บนอนาคต
งานวิจัยเดิมมีสถานะ NO-GO ทางสถิติและยังไม่พบหลักฐานว่า Accuracy ถึง 70% หรือ 80%
แหล่งข้อมูล intraday ยังมีข้อจำกัดเรื่องการยืนยัน timezone และ bar-completion semantics
ดังนั้น release นี้เป็น **coursework submission** สำหรับประกอบการส่ง Task 1
ไม่ใช่ production model ที่ผ่านการรับรองข้อมูลหรือ sealed Test
