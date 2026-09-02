# EDA Structured Output

โฟลเดอร์นี้เก็บ structured evidence ที่สร้างโดยสคริปต์ใน [`../`](../)

| Artifact | ผู้สร้าง | เนื้อหา |
|---|---|---|
| `g0_contract.json` | `g0_contract.py` | input/schema/calendar contract checks |
| `g1_cutoff_mechanics.json` | `g1_cutoff_mechanics.py` | cutoff, session, lag และ missing-bar diagnostics |
| `g2_label_basis.json` | `g2_label_basis.py` | label source, parity และ corporate-action evidence |
| `g3_target_distribution.json` | `g3_target_distribution.py` | distribution และ time-series diagnostics |
| `daily_mechanics_<SYMBOL>.parquet` | `g1_cutoff_mechanics.py` | daily cutoff/origin mechanics |
| `zone_a_target_table_<SYMBOL>.parquet` | `g3_target_distribution.py` | target table ของ EDA zone ที่ได้รับอนุญาต |

JSON ใช้สำหรับผลสรุปที่ตรวจ diff ได้ ส่วน Parquet เก็บตารางระดับวันสำหรับสร้าง figure และ audit
เชิงลึก ไฟล์ทั้งหมดเป็น generated evidence ห้ามแก้ด้วยมือหรือใช้แทน production sample จาก
`pipeline build`
