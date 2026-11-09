# Source Code

โฟลเดอร์นี้เก็บ logic หลักของโปรเจกต์ที่สามารถนำไปรันซ้ำได้ โดยแบ่งตามงาน prediction

## โครงสร้าง

- `task1/` — archived coursework; excluded from active runtime and packaging
- `task2/` — classification `Up`/`Not Up` เทียบราคาปิดวันซื้อขายก่อนหน้า
- `task3/` — regression ราคาหุ้น

แต่ละ task ควรมีขั้นตอนหลักที่สอดคล้องกัน:

```text
load data → build features → build target → train → evaluate → predict
```

## แนวทางพัฒนา

ระบบปัจจุบันรองรับเฉพาะ `task2/` และ `task3/`; `task1/` เก็บไว้เป็นหลักฐานเดิมและไม่ถูกเรียกใช้โดย scheduler หรือ API

- ใช้ function หรือ class ที่รับ config แทนการ hard-code symbol
- แยก feature engineering, model training และ evaluation ออกจากกัน
- ใช้ time-based split สำหรับข้อมูล time series
- บันทึก metric และ configuration ที่ใช้กับทุก experiment
- โค้ดที่ใช้จริงต้องสามารถเรียกจาก script หรือ command ได้ ไม่ควรอยู่ใน notebook อย่างเดียว
