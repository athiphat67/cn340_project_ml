# Predictions

เก็บผลการทำนายจากโมเดลทั้งในช่วง validation/test และช่วงทดสอบจริง

## ข้อมูลที่ควรบันทึก

- `timestamp`
- `symbol`
- `task`
- `prediction`
- `actual` เมื่อทราบผลจริงแล้ว
- `model_name`
- `model_version` หรือ run identifier
- เวลาที่สร้าง prediction

ตัวอย่างชื่อไฟล์:

```text
KBANK_direction_predictions.csv
ADVANC_regression_predictions.csv
```

ห้ามแก้ผล prediction เดิมทับโดยไม่มีหลักฐาน ควรสร้างไฟล์หรือ version ใหม่เมื่อเปลี่ยนโมเดล
