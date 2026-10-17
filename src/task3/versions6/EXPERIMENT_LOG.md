# Task 3 v6 — Experiment Log

ตารางเดียวที่บันทึกทุกการรัน รวมรันที่ล้มเหลวหรือผลแย่ ห้ามลบแถว ถ้าผิดให้เพิ่มแถวใหม่อ้างอิงแถวเดิม

## วิธีกรอก

1. ก่อนรัน: กรอก `date`, `run_id`, `hypothesis`, `change`, `config`, `expected`
2. หลังรัน: กรอก `seeds`, `val_result`, `baseline`, `notes`, `decision`

| คอลัมน์ | ความหมาย |
|---|---|
| `date` | วันที่รัน `YYYY-MM-DD` |
| `run_id` | ชื่อโฟลเดอร์ใต้ `artifacts/task3/v6/` |
| `hypothesis` | H1–H5 หรือ `M0`/`M1`/`M2` ถ้าไม่ใช่ ablation |
| `change` | ตัวแปรเดียวที่เปลี่ยนจาก config อ้างอิง |
| `config` | path ของ config ที่ใช้ |
| `expected` | ผลที่คาดไว้ก่อนรัน |
| `seeds` | seed ที่ใช้ เช่น `0,1,2` |
| `val_result` | metric บน validation (mean ± std ข้าม seed) แยก KBANK / ADVANC |
| `baseline` | metric ของ baseline บนแถวเดียวกัน |
| `notes` | error case, สิ่งที่แปลก, สงสัย leakage |
| `decision` | `KEEP` / `DROP` / `NEW_HYPOTHESIS` / `RERUN` |

## Log

| date | run_id | hypothesis | change | config | expected | seeds | val_result | baseline | notes | decision |
|---|---|---|---|---|---|---|---|---|---|---|
