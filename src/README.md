# Source Code

โฟลเดอร์นี้เก็บ logic หลักของโปรเจกต์ที่สามารถนำไปรันซ้ำได้ โดยแบ่งตามงาน prediction

## โครงสร้าง

- `task1/` — classification ราคาคู่หรือคี่
- `task2/` — classification ราคาขึ้นหรือลง
- `task3/` — regression ราคาหุ้น

แต่ละ task ควรมีขั้นตอนหลักที่สอดคล้องกัน:

```text
load data → build features → build target → train → evaluate → predict
```

## แนวทางพัฒนา

- ใช้ function หรือ class ที่รับ config แทนการ hard-code symbol
- แยก feature engineering, model training และ evaluation ออกจากกัน
- ใช้ time-based split สำหรับข้อมูล time series
- บันทึก metric และ configuration ที่ใช้กับทุก experiment
- โค้ดที่ใช้จริงต้องสามารถเรียกจาก script หรือ command ได้ ไม่ควรอยู่ใน notebook อย่างเดียว
