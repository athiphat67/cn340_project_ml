# Task 3 v6 — Agent Instructions

ไฟล์นี้ขยายกติกาของ [root AGENTS.md](../../../AGENTS.md) สำหรับ `src/task3/versions6/` เท่านั้น
ถ้าขัดกัน root ชนะ ยกเว้นข้อที่เข้มกว่า

## 1. ขอบเขตโค้ด

- ห้ามแก้ไฟล์ใน `versions1/`–`versions5_3/` และ `deployment/` จากงาน v6
- ห้าม `import` จาก `src.task3.versions5*` ถ้าต้องการสูตรเดิม ให้ copy มาไว้ใน `versions6/pipeline/`
  พร้อม comment บอกที่มา แล้วเขียน test ใหม่
- ค่าที่เปลี่ยนได้ (window, ความยาวภาพ, ขนาด CNN, learning rate, seed) อยู่ใน `configs/` เท่านั้น
  เปลี่ยนการทดลอง = แก้ config ไม่ใช่แก้โค้ด

## 2. Leakage — ภาพ spectrogram

- ภาพของ origin day `t` ใช้แท่ง 1m ที่ `is_complete` และ `bar_end <= t 15:59:00+07:00` เท่านั้น
- ห้ามแปลงทั้ง series ทีเดียวแล้วค่อยตัดเป็นภาพ (STFT/CWT/denoise ทั้งเส้น = เห็นอนาคต)
  ต้องแปลงจาก window ของแต่ละ origin แยกกัน
- การ normalize ภาพ (mean/std ต่อ frequency bin ฯลฯ) fit บน train ของแต่ละ fold เท่านั้น
- ผลที่ดีเกินคาด ต้องตรวจ leakage ก่อนบันทึกว่าเป็นการปรับปรุง

## 3. ชุดทดสอบ

- ช่วง `2025-08-26`–`2026-09-04` (`data/final_data/task3-v5-pit-snapshot/sealed/`) ห้ามโหลดจนถึง M5
- ช่วงนี้ v5.2 เคยเปิดแล้ว ทุกรายงานต้องเรียกว่า **reuse** ห้ามเรียก untouched
- ห้ามปรับโมเดลหลังเห็นผล test

## 4. การทดลอง

- ทุกการรันต้องมีแถวใน [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md) รวมรันที่ล้มเหลวหรือผลแย่
- เขียน hypothesis และผลที่คาดไว้ในแถวก่อนรัน
- เปลี่ยนตัวแปรทีละตัว ตัวอื่นคงที่ตาม config อ้างอิง
- โมเดลที่สุ่มได้ (CNN) รันอย่างน้อย 3 seed รายงาน mean ± std ห้ามเลือก seed ที่ดีที่สุด
- นับทุก hypothesis ที่ทดสอบ (H1–H5 และที่เพิ่มภายหลัง) และรายงานครบ รวมข้อที่ไม่ได้ผล

## 5. Environment

- ใช้ `.venv/bin/python` (Python 3.11) ไม่ใช่ system `python3`
- ตั้ง `OMP_NUM_THREADS=1` ทุกครั้งที่รัน torch หรือ booster ไม่งั้น segfault หรือค้างเงียบ
- รัน test ด้วย `.venv/bin/python -m pytest tests/...` (bare `pytest` import `src` ไม่ได้)
- artifact (ภาพ, checkpoint, prediction) อยู่ใต้ `artifacts/task3/v6/<run-id>/` ซึ่ง Git ignore
