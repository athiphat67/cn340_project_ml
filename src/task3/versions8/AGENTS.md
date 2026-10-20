# Task 3 v8 — Agent Instructions

ไฟล์นี้ใช้กับทุกงานใน `src/task3/versions8/` · ถ้าขัดกับ root [AGENTS.md](../../../AGENTS.md) ให้ root ชนะ ยกเว้นข้อที่ไฟล์นี้เข้มกว่า
v8 ออกแบบใหม่ทั้งหมด ไม่สืบกติกาจาก AGENTS ของ v6/v7

## 1. ขอบเขตโค้ดและเอกสาร

- เอกสารอยู่ `docs/` · โค้ดหลักอยู่ `pipeline/` · สคริปต์เช็กครั้งเดียวอยู่ `checks/` · config อยู่ `configs/` · test อยู่ `tests/test_task3_v8_*.py` (K23)
- ห้ามแก้ไฟล์ใน `versions1/`–`versions7/` และ `deployment/` · ห้าม `import` จาก version อื่น ถ้าต้องใช้ให้ copy มาพร้อม comment บอกที่มา
- จาก v7 อ่านได้แค่ข้อมูล: `versions7/registries/xd_ledger.csv` · ห้ามอ่านโมเดล ค่าที่ fit หรือผลการทดลองของ version ก่อน (L17)
- ห้ามเขียนโค้ดของรอบใดก่อนการ์ดของรอบนั้นใน [docs/06_EXPERIMENTS.md](docs/06_EXPERIMENTS.md) กรอกครบ
- ห้ามเปลี่ยน decision ที่ `LOCKED` เอง · เสนอแถวใหม่ใน [docs/DECISIONS.md](docs/DECISIONS.md) แล้วรอเจ้าของ

## 2. ข้อมูลต้องห้าม (K07, L10)

- ห้ามอ่านราคาของทุกหุ้น/ทุกตลาดที่ `trade_date ≥ 2026-09-05` จนกว่าจะถึง M5 · origin สุดท้ายของ dev คือ 2026-09-03
- ไฟล์หุ้นเพื่อนใน `data/raw/data_tertiary_1-5M/` มีถึง 2026-09-10 → อ่านผ่าน loader ของ v8 ที่ตัดวันที่ก่อนเสมอ ห้ามเปิดดูด้วยวิธีอื่น
- ห้ามเปิดหน้า quote / NVDR ของ set.or.th และ `~/Downloads/merge_delivery_preview_20261018/` ก่อนตลาดปิด 2026-11-20 · API ของ SET มีระบบกันบอท ห้ามพยายามเลี่ยง
- เผลอเห็นข้อมูลต้องห้าม → จดใน [docs/EXPERIMENT_LOG.md](docs/EXPERIMENT_LOG.md) ทันที

## 3. การแบ่งข้อมูลและการเลือก

- ทุกการเลือก (interval, config, ขนาดภาพ) ทำบนช่วงเลือก (origin ≤ 2022-12-31) เท่านั้น
- ช่วงยืนยันรันครั้งเดียวต่อสมมติฐาน หลัง commit สเปกแล้ว · ช่วงเคยเห็นใช้รายงานรองเท่านั้น
- ค่าคงที่ทุกตัว (scaler, normalize ภาพ, λ, early stop) มาจากหน้าต่างเทรนของ step นั้นเท่านั้น
- ผลใดที่ test T1–T6 ([docs/05_LEAKAGE.md](docs/05_LEAKAGE.md)) ยังไม่ผ่าน ห้ามรายงาน

## 4. การจดบันทึก

- ทุกการรัน รวมที่ล้มเหลวหรือผลแย่ มีแถวใน EXPERIMENT_LOG พร้อม run id, config hash และลำดับสเปกของรอบ
- CNN รายงานทุก seed (เฉลี่ยค่าทาย) ห้ามเลือก seed
- รายงานทุก config ที่ลอง ไม่ใช่แค่ตัวที่ดีที่สุด

## 5. Environment

- ใช้ `.venv/bin/python` ไม่ใช่ system `python3` (ไม่มี pywt และ package ของโปรเจกต์)
- ตั้ง `OMP_NUM_THREADS=1` ทุกครั้งที่รัน torch หรือ booster ไม่งั้น segfault หรือค้างเงียบ
- รัน test ด้วย `.venv/bin/python -m pytest tests/test_task3_v8_*.py` (bare `pytest` import `src` ไม่ได้)
- อ่านข้อมูลดิบผ่าน `pipeline/load.py` เท่านั้น · สร้าง feature store ใหม่ด้วย `OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.store`
- venv ไม่มี `arch` และ `statsmodels` · ห้ามเพิ่ม dependency ถ้า scipy / numpy ทำได้ในไม่กี่บรรทัด

## 6. ภาษาในเอกสาร

- เล่าเป็นภาษาธรรมดาก่อน แล้วค่อยใส่รหัส (K.., H.., L..) ไว้ท้ายประโยค
- สไลด์ให้อาจารย์: ไม่มีรหัส แกนกราฟมีชื่อทุกแกน หนึ่งประเด็นต่อสไลด์
