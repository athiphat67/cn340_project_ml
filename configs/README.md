# Configs

โฟลเดอร์นี้เก็บค่าตั้งต้นที่ใช้ร่วมกันใน pipeline เช่น หุ้น ช่วงเวลา ขนาดแท่งราคา feature และช่วงประเมินผล

## ไฟล์

- `default.yaml` — ค่าตั้งต้นของ pipeline
- `symbols.yaml` — รายชื่อหุ้นและข้อมูลเฉพาะของแต่ละหุ้น

## แนวทางการใช้

- เก็บค่าที่เปลี่ยนตามการทดลองไว้ใน config ไม่ hard-code ใน source code
- ระบุ configuration ที่ใช้ในผลการทดลองทุกครั้ง
- หากเปลี่ยน target, cutoff time หรือ data interval ต้องแจ้งทีม เพราะกระทบทุก task
- ห้ามใส่ API key หรือ secret ในไฟล์ YAML ให้เก็บไว้ใน `.env`

## ค่าที่ควรกำหนดร่วมกัน

```yaml
data:
  intervals:
    - "1d"
  timezone: "Asia/Bangkok"
prediction:
  scheduled_time: "15:45:00"
  deadline_exclusive: "16:00:00"
```

เวลา `16:00:00` เป็น deadline แบบ exclusive จึงต้องสร้าง prediction สำเร็จก่อนเวลานี้ รายละเอียด target และ feature ต้องสอดคล้องกับ data schema ที่ทีมประกาศใช้ร่วมกัน

บน branch Phase 3 ปัจจุบัน config เลือก `1d` เป็น release interval เดียว ส่วน `30m` ยังเป็น
ช่วงที่ defer ไว้สำหรับ Phase 2 version ใหม่และไม่ควรนำมาใช้สร้าง master dataset ของ branch นี้

Evaluation split ของ Final Master Dataset V1 ถูกกำหนดเป็น chronological shared boundaries ใน
`default.yaml`: train ถึง `2023-08-25`, valid ตั้งแต่ `2023-08-26` ถึง `2025-02-25`, และ test
ตั้งแต่ `2025-02-26` ถึง `2026-08-25`; `2026-09-26` เป็นต้นไปกันไว้เป็น blind test

Phase 3 กำหนด historical window เป็น `2016-08-25` ถึง `2026-08-25`, ใช้ Yahoo Chart เป็น
primary source และเก็บ provider symbol (`KBANK.BK`, `ADVANC.BK`) ใน `symbols.yaml` ค่าเหล่านี้
ถูกอ่านโดย `src.data_ingestion.fetch_yahoo_daily`; หากเปลี่ยน source, symbol, interval หรือช่วง
ข้อมูล ต้องผ่าน change approval ก่อนแก้ config
