# คู่มือใช้โมเดลทำนายคู่/คี่ก่อนตลาดเปิด (Task 1 — preopen_v2)

รุ่นนี้ทำนายราคาปิดคู่/คี่ของ `ADVANC` และ `KBANK` สำหรับวันซื้อขายเป้าหมาย
โดยใช้ข้อมูลจาก session ที่ปิดแล้วล่าสุดก่อนวันเป้าหมาย และ feature ที่สร้างจากแท่ง 1 นาที
ไม่เกิน 15:45 น. เวลาไทย ตัวอย่างเช่น ทำนายวันที่ 28 ให้ใช้ snapshot ของ session
ก่อนวันที่ 28 และต้องบันทึกผลก่อนตลาดเปิดวันที่ 28

## ผลประเมินและการเลือกโมเดล

รุ่นที่ฝึกจากข้อมูล Development ถึงวันที่ `2026-06-11` ได้ผล nested chronological
validation ดังนี้:

| หุ้น | Accuracy V2 | Accuracy V1 อ้างอิง | วิธีเลือก |
|---|---:|---:|---|
| ADVANC | 55.75% | 55.25% | เลือกในแต่ละหน้าต่างฝึกระหว่าง 10 ตัวเลือก ใช้ feature กลุ่ม core และตัด feature ที่คงที่จากข้อมูลฝึก |
| KBANK | 56.75% | 53.25% | เลือกในแต่ละหน้าต่างฝึกระหว่าง pooled/core ด้วย estimator อ้างอิงจาก V1 |

นี่เป็นค่าประเมิน Development จากข้อมูลชุดเดิมที่เคยใช้ค้นหาโมเดลหลายรอบ
จึงอาจมองโลกดีเกินจริง และความแตกต่างยังไม่ใช่หลักฐานว่าโมเดลชนะอย่างมีนัยสำคัญ
ไม่ได้ใช้ sealed Test มาปรับหรือเลือกโมเดล และคะแนนนี้ไม่รับประกันผลในอนาคต
สถานะของ bundle จึงระบุ `DEVELOPMENT_ONLY_PREOPEN_WORKFLOW`

## 1. เตรียมสภาพแวดล้อม

ใช้ Python 3.11 จาก root ของ repository:

```powershell
python -m pip install -r src/task1/requirements_task1.txt -c src/task1/submission/constraints.txt
```

ติดตั้ง constraints เดียวกับรุ่นฝึก โดยเฉพาะ scikit-learn เพราะตัวโหลด bundle
ตรวจเวอร์ชันก่อนใช้งาน

## 2. ใช้ bundle ที่แนบมากับ branch หรือฝึกใหม่

branch นี้มี bundle ที่ฝึกไว้แล้วอยู่ใน `src/task1/preopen_v2/bundle/`
ภายในมีไฟล์ครบ 3 ไฟล์:

```text
src/task1/preopen_v2/bundle/
  task1_preopen_bundle.joblib
  manifest.json
  feature_schema.json
```

ติดตั้ง dependencies ตามข้อ 1 ก่อนใช้งาน ตัวโหลดตรวจ checksum ของไฟล์และเวอร์ชัน
scikit-learn (`1.9.0`) ที่ใช้ฝึกไว้ ห้ามรับหรือโหลดไฟล์ joblib จากแหล่งที่ไม่เชื่อถือ

หากต้องการฝึก bundle ใหม่ เครื่องต้องมีชุดข้อมูลวิจัยที่ตรงกับ checksum ที่ตรึงไว้ใน
`src/task1/submission/selection.json` ให้ฝึก bundle ใหม่จาก repository root:

```powershell
python -m src.task1.preopen_v2.train --output result/task1/task1-preopen-v2-best
```

คำสั่งใช้ข้อมูล `data/processed/task1-pooled-flip-v3/features.parquet` และ
`daily_reference.parquet` โดยปริยาย; ใช้เฉพาะ Development ก่อน `2026-06-12`
และจะหยุดถ้าไฟล์ input ไม่ตรง checksum หรือโฟลเดอร์ output มีอยู่แล้ว

## 3. สร้าง snapshot ก่อนวันเป้าหมาย

ต้องมีข้อมูลแท่ง 1 นาทีที่สมบูรณ์ถึง 15:45 ของ session ล่าสุดที่ปิดแล้วสำหรับหุ้นทั้ง 7:
`ADVANC, KBANK, BBL, KTB, SCB, TRUE, TTB` พร้อมประวัติ parity และ daily close
ที่สิ้นสุดก่อนวันที่สร้าง snapshot ข้อมูลประวัติที่ใช้สร้าง `history` ต้องมี
`symbol`, `trade_date`, `cutoff_parity`, `target`; ส่วน `daily_history` ต้องมี
`symbol`, `trade_date`, `close` และค่า `trade_date` ต้องเป็นวันก่อนหน้าเท่านั้น

ตัวอย่างจาก repository root เมื่อโหลด DataFrame ทั้งสามชุดไว้แล้ว:

```python
import pandas as pd
from src.task1.submission import build_snapshot

snapshot = build_snapshot(
    bars=latest_session_1m_bars,
    history=completed_feature_history,
    daily_history=completed_daily_closes,
    trade_date="2026-09-25",  # session ล่าสุดที่ปิดแล้ว
)
snapshot.to_parquet("latest_preopen_snapshot.parquet", index=False)
```

`bar_end` ต้องมี timezone ที่ยืนยันได้, แท่งต้องเป็น 1 นาทีและครบถ้วน,
และแท่งที่ใช้ต้องไม่จบหลัง 15:45 เวลา `Asia/Bangkok` ตัวสร้าง snapshot
ตรวจ schema, ราคา/tick, หุ้นทั้ง 7 และตัดแท่งหลัง cutoff ออก

ข้อมูลใน repository ที่ตรึงไว้สิ้นสุดวันที่ 2026-06-11 เท่านั้น
หากนำไปใช้หลังจากนั้น ทีมต้องต่อประวัติด้วยข้อมูลจริงที่ตรวจสอบแล้วของทุก session
ก่อนวันที่ทำนาย รวม final parity/daily close ของวันที่ปิดแล้วล่าสุด
ห้ามใช้ราคาปิดหรือ label ของวันเป้าหมายมาสร้าง input

## 4. สร้างผลทำนาย

```powershell
python -m src.task1.preopen_v2.predict `
  --bundle src/task1/preopen_v2/bundle `
  --snapshot latest_preopen_snapshot.parquet `
  --date 2026-09-28 `
  --output task1_preopen_2026-09-28.json
```

ผลลัพธ์ JSON มีหนึ่งแถวต่อหุ้นหลัก พร้อมฟิลด์ `symbol`, `trade_date`,
`prediction_deadline`, `input_feature_date`, `input_cutoff`, `predicted_class`,
`predicted_label`, `probability_odd`, `probability_even`, `model_version` และ
`status` โดย `predicted_class` ใช้ `0 = Even`, `1 = Odd`
และความน่าจะเป็นเป็นคะแนนของโมเดล ไม่ใช่โอกาสที่รับประกันว่าจะเกิดขึ้น

สคริปต์ตรวจ checksum ของ bundle, เวอร์ชัน scikit-learn, schema, ขอบเขตเวลา,
cutoff และการมีหุ้นครบ 7 ตัว ไฟล์ output จะไม่ถูกเขียนทับถ้ามีชื่อซ้ำ
ผู้ใช้ต้องตรวจเองว่า snapshot เป็น session ที่ปิดล่าสุดจริงและตลาดเปิดวันเป้าหมายเมื่อใด
เพราะตัวตรวจยังไม่มี exchange calendar หรือ live data provider

## 5. เชื่อมกับระบบของทีม

หากระบบรวมเรียก Python API ได้ สามารถใช้ `load_bundle` และ `predict_preopen`
แทนการเรียก CLI:

```python
import pandas as pd
from src.task1.preopen_v1.predict import load_bundle, predict_preopen

bundle = load_bundle("src/task1/preopen_v2/bundle")
snapshot = pd.read_parquet("latest_preopen_snapshot.parquet")
predictions = predict_preopen(bundle, snapshot, "2026-09-28")
```

ส่งต่อแถวของ `ADVANC` และ `KBANK` ตาม `trade_date` พร้อม `predicted_label`,
`probability_odd`, `probability_even`, `input_feature_date` และ `status`
เพื่อให้ระบบรวมตรวจย้อนหลังได้

## ไฟล์และคำสั่งสำคัญ

- Training config: [`config.json`](config.json)
- ฝึกโมเดล: `python -m src.task1.preopen_v2.train --output <โฟลเดอร์ใหม่>`
- ทำนาย: `python -m src.task1.preopen_v2.predict --bundle <โฟลเดอร์-bundle> --snapshot <snapshot.parquet> --date YYYY-MM-DD --output <ผล.json>`
- สร้าง snapshot: `src.task1.submission.build_snapshot`
