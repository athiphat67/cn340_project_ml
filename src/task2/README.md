# Task 2 — Up/Down Classification

งานนี้ใช้ทำนายว่าราคาหุ้นจะขึ้นหรือลงเมื่อเทียบกับ reference price ที่ทีมกำหนด

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา binary classification
- ต้องกำหนด reference price และ target time ให้เหมือนกันทั้งทีม

ตัวอย่างนิยามเบื้องต้น:

```text
ราคาปิดวันนี้ > ราคาปิดเมื่อวาน  → Up
ราคาปิดวันนี้ ≤ ราคาปิดเมื่อวาน → Down
```

## การประเมินผล

รายงาน Accuracy, F1-score, confusion matrix และผลแยกตามช่วงเวลา หาก class ไม่สมดุลควรพิจารณา balanced accuracy เพิ่ม

การแบ่ง train/validation/test ต้องเรียงตามเวลาเพื่อป้องกัน data leakage

## Backward feature selection (RFE)

v3 pipeline รองรับการเลือกฟีเจอร์แบบถอยหลัง (เริ่มจากฟีเจอร์ครบชุด แล้วค่อย ๆ ตัดออก):

- ตั้งค่าผ่าน `features.selection` ใน `v3_arch/config_task2_v3.yaml` (เปิดใช้เมื่อ `enabled: true`) ทำงานแยกตาม (symbol, model)
- แต่ละรอบตัดฟีเจอร์ที่มีน้ำหนักต่ำสุดออก โดยจัดอันดับด้วย Logistic Regression ที่ fit เฉพาะ data train (`weighted_ranking: true` จะใช้ sample weight) แล้วประเมิน candidate subset ด้วยโมเดลจริง (MLP หรือ GRU) ตัวเดียว seed เดียว ไม่ใช้ weight บน validation ด้วย balanced accuracy ที่ threshold คงที่ 0.5
- เลือก subset ที่มีคะแนนดีที่สุด และถ้าคะแนนเสมอกันจะเลือก subset ที่เล็กกว่า (`adopt-if->=`); เลือกจากคะแนนสูงสุดเท่าที่เคยพบตลอดการสแกน หยุดที่ `min_features` (ค่าเริ่มต้น 3)
- ใช้ train/valid ตามลำดับเวลาโดยไม่แตะ test split
- ผลลัพธ์ถูกแคชไว้ใน `reports_dir/feature_selection_{symbol}_{model}.json`; แคชจะใช้ซ้ำได้เมื่อสัญญาณของ config ที่เกี่ยวข้องเปลี่ยนไปเท่านั้น — การแก้ features/training/model_cfg/preprocessing/data, การ refresh ไฟล์ split, device หรือการเปลี่ยน symbol/model จะทำให้ต้องคำนวณใหม่ (เปิด `cache: false` เพื่อไม่ให้อ่านหรือเขียนแคชเลย)
- เมื่อเปิดใช้ selection (รันด้วย `config_task2_v3_fsel.yaml` ที่มี `features.selection.enabled: true` อยู่ใน v3_arch) รอบสุดท้าย (train ensemble แบบ weighted + threshold sweep) จะรันบน subset ที่เลือก และบันทึก `n_features`, `selection_method` ลง leaderboard
