# Task 2 — Up/Not Up Classification

งานนี้ใช้ทำนายว่าราคาปิดของวันเป้าหมายจะสูงกว่าราคาปิดของวันซื้อขายก่อนหน้าหรือไม่

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา binary classification
- ใช้ official raw closing price หน่วยบาท
- สร้าง prediction เวลา `15:45` และต้องเสร็จก่อน `16:00` ตาม `Asia/Bangkok`

## นิยาม target

```text
raw close วันนี้ > raw close วันซื้อขายก่อนหน้า  → Up
raw close วันนี้ ≤ raw close วันซื้อขายก่อนหน้า → Not Up
```

วันซื้อขายก่อนหน้าต้องอ้างอิงปฏิทิน SET วันหยุดและวันหยุดสุดสัปดาห์ไม่ใช่แถวอ้างอิง

## การประเมินผล

รายงาน Accuracy, F1-score, confusion matrix และผลแยกตามช่วงเวลา หาก class ไม่สมดุลควรพิจารณา balanced accuracy เพิ่ม

การแบ่ง train/validation/test ต้องเรียงตามเวลาเพื่อป้องกัน data leakage
