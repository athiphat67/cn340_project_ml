# Task 1 — Pre-open Even/Odd prediction (preopen_v1)

โมเดลชุดนี้แยกจาก `submission/` เดิม จุดประสงค์คือทำนายคู่/คี่ของราคาปิดวันเป้าหมาย
ก่อนตลาดเปิดวันนั้น โดยใช้ snapshot 1 นาทีที่จบไม่เกิน 15:45 ของ **วันซื้อขายก่อนหน้า**
และ feature history ที่รู้แล้วก่อน snapshot วันนั้น

ตัวอย่าง: ทำนายวันที่ 28 ใช้ snapshot ของวันซื้อขายล่าสุดก่อนวันที่ 28 (เช่น วันที่ 27
หรือวันศุกร์ที่ 25 หากวันที่ 27 เป็นวันหยุด) ห้ามใส่แท่ง ราคา หรือ label ของวันที่ 28
ผลนี้มุ่งให้ระบบรันและส่งต่อผลได้ Accuracy ยังไม่ใช่ข้ออ้างหรือเกณฑ์ผ่านของรุ่นนี้

## 1. ติดตั้ง

ใช้ Python 3.11 จาก repository root:

```powershell
python -m pip install -r src/task1/requirements_task1.txt -c src/task1/submission/constraints.txt
```

## 2. ฝึกโมเดลบนเครื่องที่มีชุดข้อมูลวิจัย

ต้องมีไฟล์ข้อมูลส่วนตัวจากชุด Task 1 เดิม (ไฟล์ไม่จำเป็นต้องส่งเข้า Git):

```text
data/processed/task1-pooled-flip-v3/features.parquet
data/processed/task1-pooled-flip-v3/daily_reference.parquet
```

รันจาก repository root:

```powershell
python -m src.task1.preopen_v1.train --output result/task1/task1-preopen-v1
```

คำสั่งตรวจ SHA-256 กับ input ที่ถูก freeze ใน `submission/selection.json`, ใช้เฉพาะ
Development ก่อน `2026-06-12`, และจับคู่ feature ของ session ก่อนหน้าเข้ากับ label
ของ session ถัดไป ต้องมีข้อมูลครบและต้องมีตัวอย่าง flip ทั้งสองคลาสของ ADVANC และ KBANK
หากไม่มี dataset ต้นฉบับ ให้ผู้ฝึกส่งโฟลเดอร์ bundle ที่สร้างแล้ว (สามไฟล์ด้านล่าง)
ผ่านช่องทางของทีม แทนการส่ง Parquet ดิบ
ก่อน refit สุดท้าย โปรแกรมแยกช่วงท้าย 20% ตามลำดับเวลาไว้ตรวจเทียบกับ baseline
ทาย parity ซ้ำจากราคาปิดวันก่อน รายงานใน `manifest.json` เพื่อประกอบการรับรู้เท่านั้น
ไม่ได้ใช้ช่วงนี้เลือกพารามิเตอร์ และไม่ใช้ sealed Test

ค่ารุ่น, cutoff, seed, สัดส่วน validation และพารามิเตอร์โมเดลอยู่ใน
[`config.json`](config.json) ภายในโฟลเดอร์นี้

ผลการฝึก:

```text
result/task1/task1-preopen-v1/
  task1_preopen_bundle.joblib
  manifest.json
  feature_schema.json
```

ห้ามส่งไฟล์ bundle ไปยัง Git สาธารณะ และโหลด joblib เฉพาะจากผู้ส่งที่ทีมเชื่อถือ

## 3. เตรียม snapshot ของวันก่อนหน้า

ก่อนตลาดเปิดวันเป้าหมาย ให้เตรียมข้อมูล 1 นาทีที่สมบูรณ์ของหุ้นทั้ง 7 ตัวถึง cutoff
15:45 ของ session ล่าสุดที่ปิดแล้ว: `ADVANC, KBANK, BBL, KTB, SCB, TRUE, TTB`.
สร้าง snapshot ด้วย helper เดิมที่แยกไว้สำหรับสร้าง features; `history` และ
`daily_history` ต้องมีแต่วันก่อนหน้า `feature_date` และต้องอัปเดตถึง session ล่าสุด
ที่มีข้อมูลครบ ตัวอย่างการเรียกจาก Python:

```python
import pandas as pd
from src.task1.submission import build_snapshot

snapshot = build_snapshot(
    bars=bars_1m_latest_session,
    history=completed_cutoff_history,       # จบก่อน feature_date
    daily_history=completed_daily_closes,   # จบก่อน feature_date
    trade_date="2026-09-25",               # session ล่าสุดที่ปิดแล้ว
)
snapshot.to_parquet("latest_preopen_snapshot.parquet", index=False)
```

`bars_1m_latest_session` ต้องมี OHLC 1 นาทีครบทั้ง 7 หุ้น, timestamp `bar_end` มี
timezone และแท่งที่ใช้จบไม่เกิน 15:45 Bangkok time. `build_snapshot` ตรวจ schema,
วันที่, หุ้น, tick grid และ cutoff ก่อนคืน 47 features. สำหรับตัวอย่างข้างต้น
วันเป้าหมายอาจเป็นวันจันทร์ `2026-09-28`.

## 4. สร้างผลก่อนตลาดเปิด

```powershell
python -m src.task1.preopen_v1.predict --bundle result/task1/task1-preopen-v1 --snapshot latest_preopen_snapshot.parquet --date 2026-09-28 --output task1_preopen_2026-09-28.json
```

ไฟล์ผลเป็น JSON หนึ่งแถวต่อหุ้นหลัก ADVANC/KBANK มี `trade_date`, `predicted_label`,
`probability_even`, `probability_odd`, `input_feature_date` และ `prediction_deadline`.
คำสั่งไม่เขียนทับไฟล์ผลเดิม; เปลี่ยน `--output` เมื่อรันใหม่

## 5. เชื่อมต่อกับผลของเพื่อน

```python
from src.task1.preopen_v1 import load_bundle, predict_preopen

bundle = load_bundle("result/task1/task1-preopen-v1")
task1_result = predict_preopen(bundle, snapshot, target_date="2026-09-28")
# DataFrame ใช้ join กับผล Task อื่นด้วย symbol + trade_date ได้
records = task1_result.to_dict("records")
```

ถ้าเพื่อนรับ JSON จากคำสั่ง CLI ให้โหลดด้วย `pandas.read_json` แล้ว join โดย
`symbol + trade_date`. ไม่ต้องมี label หรือข้อมูลของ target day ตอนเรียก predictor

## ข้อจำกัด

- ต้องใช้ snapshot ของ session ล่าสุดก่อนวันเป้าหมาย; API ตรวจว่า snapshot เก่ากว่าวันเป้าหมายและ cutoff ถูกต้อง แต่ไม่มี exchange calendar สำหรับยืนยันเองว่าวันนั้นเป็น session ล่าสุด
- ผู้เตรียม snapshot ต้องตรวจว่าข้อมูลครบและเป็นข้อมูลที่มีอยู่จริงก่อนตลาดเปิดวันเป้าหมาย
- โมเดลถูกฝึกจาก Development data เดิมเท่านั้น ผลฝึกไม่มี accuracy report และไม่ใช่การรับรองว่าจะทายถูก
- ไม่มีการดึงข้อมูลสดอัตโนมัติ; data provider และการจัดตารางรันเป็นหน้าที่ของระบบรวม
