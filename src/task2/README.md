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
