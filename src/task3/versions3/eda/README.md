# Task 3 v3 EDA

โฟลเดอร์นี้เป็น evidence ของ Phase 3-4 สำหรับตรวจ data contract, cutoff mechanics, label basis
และ target distribution ก่อนสร้าง production pipeline ผลสรุปอยู่ที่ [`EDA_REPORT.md`](EDA_REPORT.md)

EDA เป็น read-only reference ของการตัดสินใจเดิม ไม่ใช่ production builder ปัจจุบัน production
logic อยู่ที่ [`../pipeline/build/`](../pipeline/build/)

## File flow

```text
run_all.py
  +-- g0_contract.run()
  +-- g1_cutoff_mechanics.run()
  +-- g2_label_basis.run()
  +-- g3_target_distribution.run()
        |
        +-- common.py โหลด input และเขียน output
        +-- figures/ เก็บ PNG
        +-- output/ เก็บ JSON/Parquet
```

## หน้าที่ของไฟล์

| ไฟล์ | หน้าที่ | Output หลัก |
|---|---|---|
| `common.py` | path/constants, data loaders, cutoff/origin helpers, tick size และ JSON writer ที่ใช้ร่วมกัน | helper ให้ทุก group |
| `g0_contract.py` | E01-E05: input hash, schema, session taxonomy, symbol reconciliation และ calendar coverage | `output/g0_contract.json` |
| `g1_cutoff_mechanics.py` | E11-E16: schedule change, modal bars, short session, lag, missing grid และ cutoff dry run | `output/g1_cutoff_mechanics.json`, daily mechanics, figures |
| `g2_label_basis.py` | E21-E26: official close basis, source boundary, adjusted parity และ XD/CA state | `output/g2_label_basis.json` |
| `g3_target_distribution.py` | E31-E35: distribution, tick units, autocorrelation, heteroskedasticity และ slices | `output/g3_target_distribution.json`, target tables, figures |
| `run_all.py` | เรียกทุก group ตามลำดับและรวม exit behavior | output ของทุก group |
| `EDA_REPORT.md` | รายงานสรุป evidence และข้อค้นพบ | เอกสารอ่านโดยคน |

## รัน EDA

จาก repository root และ environment ที่มีข้อมูล pinned ครบ:

```bash
python src/task3/versions3/eda/run_all.py
```

สคริปต์ใช้ path และ snapshot ตาม implementation เดิม ควรอ่าน report/protocol ก่อน rerun และห้าม
เปิด sealed row-level data เพื่อทำ EDA เพิ่มโดยไม่มี protocol approval

## Output folders

- [`figures/`](figures/) เก็บภาพ PNG ที่อ้างใน report
- [`output/`](output/) เก็บ structured evidence แบบ JSON และ Parquet

อย่าแก้ output ด้วยมือ หาก logic หรือ input เปลี่ยน ให้ขออนุมัติ scope แล้ว rerun script ที่เกี่ยวข้อง
พร้อมบันทึก lineage ใหม่
