# Task 3 v9 — ส่งมอบ (BIG → Rich)

> **อัปเดต v9.2 (2026-11-11):** รอบเช้าไม่ต้องใช้ S50 futures และหุ้นแบงก์แล้ว (โมเดลหลักใหม่ `huber_lite` เทรนถึง 10-21)
> ดึงข้อมูลทั้งหมดจาก Yahoo ด้วย `python fetch_yahoo.py --out DIR` แล้วรัน `live.py` ตามเดิม · ผล: [REPORT_V92.md](REPORT_V92.md)
> ข้อ "S50 futures" และ "ราคา ATC หุ้นแบงก์" ด้านล่าง **ไม่ต้องทำแล้ว** (หุ้นแบงก์ยังใช้กับโมเดลสำรองบ่ายของ KBANK เท่านั้น)

สถานะ ณ 2026-11-09 · รายละเอียดเต็มอยู่ใน [README.md](README.md)

## ✔ BIG ส่งให้แล้ว (อยู่ในโฟลเดอร์นี้)

| ของ | ไฟล์ |
|---|---|
| โมเดลที่ fit แล้วครบ 6 ตัว: เช้า Huber + สำรอง `ols_atc`, บ่าย HGB + สำรอง `ols_small` | `bundle/models.joblib` |
| ค่า preprocessing ที่ fit มากับโมเดล (clip 1%/99%, mean, SD, sd(y)) | อยู่ใน `bundle/models.joblib` |
| ช่วงข้อมูลเทรน จำนวนแถว hyperparameter hash และเวอร์ชัน library | `bundle/manifest.json` |
| **ตัวรันจริง**: CSV ข้อมูลดิบ → feature (โค้ด v9 ที่ล็อก) → ราคาทาย → log พร้อมเวลา | `live.py`, `v9_features.py` |
| แบบฟอร์ม CSV ของวันจริง (2026-08-31) + ค่าที่ต้องได้ | `inputs_example/` |
| ตัวทาย รับ feature แล้วคืนราคา และสลับไปโมเดลสำรองเองถ้า feature ไม่ครบ | `predict.py` |
| เวอร์ชัน library ที่ต้องติดตั้ง | `requirements.txt` |
| ตัวอย่าง input/output 20 ชุด (10-14 → 10-21) ไว้เทียบผล | `examples.json` |
| สูตร feature ทั้ง 26 ตัว ข้อมูลที่ต้องดึง และเวลาที่ต้องมี | `README.md` ข้อ 3–7, `metadata.json` |
| สคริปต์ fit รายสัปดาห์ | `build_data.py`, `data_config.yaml`, `fit.py` |

**โมเดลเทรนถึง 2026-10-21** ยกเว้น Huber เช้าที่เทรนถึง 08-31 เพราะไม่มี futures หลัง 08-28 และ ols_small บ่ายของ KBANK ที่เทรนถึง 09-04 เพราะข้อมูลหุ้นแบงก์หมด

## ☐ Rich ต้องทำ

- [ ] `pip install -r requirements.txt` (Python 3.11) แล้วรัน `python live.py --selftest` และ `python predict.py --selftest` ให้ขึ้น `ok` ทั้งคู่
- [ ] **ไม่ต้องเขียนสูตร feature เอง** แค่เขียนตัวดึงข้อมูลที่วาง CSV 5 ไฟล์ตามแบบใน `inputs_example/` (README ข้อ 0) แล้วรัน
      `python live.py --inputs DIR --round morning|afternoon --date YYYY-MM-DD --log predictions.jsonl`
- [ ] หาข้อมูลที่ Oanor ยังไม่มี:
  - [ ] ราคารายวันทางการ (OHLCV) ของ KBANK และ ADVANC ย้อนหลัง ≥ 21 วัน
  - [ ] Yahoo: `^GSPC`, `THD`, `THB=X`, `^N225`, `^HSI` (ราคาเปิด Nikkei และ HSI ของวันนี้ต้องได้ก่อน 09:30)
  - [ ] ราคา ATC ของ BBL, KTB, SCB, TTB, KKP, TISCO (ใช้เฉพาะ KBANK)
  - [ ] S50 futures แท่ง 30m ที่เริ่ม 16:45 ของวันก่อน (ถ้าไม่มี รอบเช้าใช้โมเดลสำรองทุกวัน ซึ่งยังชนะตัวเทียบ +5.8%)
  - [ ] ประกาศ XD และปฏิทินวันซื้อขาย SET
- [ ] volume ย้อนหลัง 20 วันกับ volume วันนี้ต้องมาจาก **แหล่งเดียวกัน** ห้ามปน volume ทางการกับ `volume_delta` ของ Oanor
- [ ] ตั้งเวลาให้ระบบรัน `live.py` **ก่อน 09:30** (หลังได้ราคาเปิด HSI 08:30) และ **12:31–12:55** ทุกวัน 11-09 → 11-13 (2 หุ้น × 2 รอบ = 20 ค่า)
      · `predictions.jsonl` เก็บ `created_at` และ `on_time` ให้แล้ว เป็นหลักฐานว่าทายก่อนเวลาตัด · เก็บไฟล์นี้ไว้อย่าลบ
- [ ] เก็บราคาจริงหลังตลาดปิดทุกวันไว้วัดผล: `P_d` (ราคาปิดภาคเช้า) และ `C_d` (ราคาปิดทางการ)
- [ ] (ถ้าทำได้) สร้าง feature ของวันที่ 10-14 → 10-21 ด้วย pipeline ของตัวเอง แล้วเทียบกับ `features` ใน `examples.json`

## ☐ BIG ต้องทำต่อ

- [x] สรุปสิ่งที่เบี่ยงจากแผนไว้ให้ใส่ในรายงานแล้ว: [SUMMARY.md](SUMMARY.md) ข้อ 4 (และจดใน v9 EXPERIMENT_LOG 2026-11-09)

## พักไว้ (เจ้าของตัดสิน 2026-11-09)

- **ไม่ fit ถึงข้อมูลล่าสุดแล้ว** · ใช้ `bundle/` ที่เทรนถึง 2026-10-21 ตลอดสัปดาห์สอบ (11-09 → 11-13) และไม่ fit รายสัปดาห์
  · เหตุผล: ไม่มี export หลัง 10-21 (1m, futures, หุ้นแบงก์) และวันนี้ต้องส่งมอบให้พร้อม deploy ก่อน
  · ถ้าจะกลับมาทำ: export ใหม่ → `build_data.py --mt5 … --yahoo …` → `fit.py` → push `bundle/` + `examples.json`

## ข้อห้าม

ห้ามเปลี่ยน feature, โมเดล หรือ hyperparameter · ห้ามใช้ข้อมูลที่ออกหลังเวลาตัด 09:30 / 13:00 · ห้ามใช้แท่งที่ยังไม่จบ · ห้ามส่ง "ราคาไม่ขยับ" เป็นคำตอบ
