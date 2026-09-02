# EDA Figures

โฟลเดอร์นี้เก็บภาพที่สร้างโดยสคริปต์ใน [`../`](../) และใช้ประกอบ
[`../EDA_REPORT.md`](../EDA_REPORT.md)

รูปแบบชื่อไฟล์คือ `<eda_check>_<description>_<SYMBOL>.png` เช่น
`e11_changepoint_ADVANC.png`

| Prefix | ผู้สร้าง | เนื้อหา |
|---|---|---|
| `e11` | `g1_cutoff_mechanics.py` | structural change ของ session/cutoff mechanics |
| `e14` | `g1_cutoff_mechanics.py` | distribution ของ `L_lag_bars` |
| `e15` | `g1_cutoff_mechanics.py` | missing-bar heatmap |
| `e31` | `g3_target_distribution.py` | target distribution |
| `e33` | `g3_target_distribution.py` | autocorrelation |
| `e34` | `g3_target_distribution.py` | heteroskedasticity diagnostic |

ไฟล์เหล่านี้เป็น generated evidence ห้ามแก้ภาพด้วยมือ หากต้องเปลี่ยนให้แก้สคริปต์ต้นทางภายใต้
scope ที่อนุมัติแล้ว rerun EDA
