# Task 2 — Up/Not Up Classification

## รุ่นส่งงานช่วงบ่าย (2026-11-01)

ผู้ใช้เลือก ADVANC V10 `random_C2` และ KBANK V16 `stack_C01` บน branch
`task2-evening/Plan` ดู [คู่มือและคำสั่ง](evening_submission/README.md),
[รายงานผลและข้อจำกัด](evening_submission/FINAL_REPORT_TH.md) และ
[การส่งต่อ/commit/push](evening_submission/HANDOFF_TH.md)
ทำนายก่อน13:00ด้วยข้อมูลถึง12:30;ช่วงบ่ายยังใช้first-M1 opening proxy
คะแนนDevelopment69.15%/69.97%เป็นfixed-policy walk-forwardที่เลือกย้อนหลัง
final bundleทั้งคู่มีthreshold1.01และตอบNot Upทั้งหมด จึงไม่ใช้คะแนนย้อนหลัง
เป็นคำรับรองของfinal bundleบนวันใหม่ เนื้อหาด้านล่างเป็นโจทย์เดิมก่อนเปลี่ยนรอบบ่าย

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
