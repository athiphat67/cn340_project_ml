# Pipeline Stages

`stages` เป็น orchestration layer เดียวที่รู้จัก repository path, `RUN_ID`, parent run และลำดับ
อ่าน/เขียน artifact pure logic ใน `build/` และ `gates/` ไม่ควรรู้รายละเอียดเหล่านี้

## ไฟล์ปัจจุบัน

| ไฟล์ | สถานะ | หน้าที่ |
|---|---|---|
| `build.py` | ใช้งานได้ | verify pins, โหลด bounded inputs, เรียก sample builder ต่อ symbol และเขียน build artifacts |
| `audit.py` | ใช้งานได้ | โหลด parent build, รัน direct gates, replay/perturb builder และเขียน audit artifacts |
| `__init__.py` | ใช้งานได้ | package exports |

stage ที่ระบุใน protocol แต่ยังไม่มีไฟล์คือ `develop.py`, `confirm_predict.py`,
`confirm_score.py` และ `deploy_predict.py` การเลือกชื่อบน CLI สำหรับ stage เหล่านี้จะหยุดก่อน
dispatch จนกว่าจะ implement

## Parent-child flow

```text
build RUN_ID
  +-- sample_<symbol>.parquet
  +-- features_<symbol>.parquet
  +-- build_report.json
  +-- run_manifest.json
           |
           | --parent-run-id
           v
audit RUN_ID
  +-- gate_report.json
  +-- run_manifest.json (มี parent_run_id และ parent artifact hashes)
```

## `build.py`

`run()` ทำงานตามลำดับ:

1. โหลด frozen config และ verify pin ทั้งหมด
2. `registry_handles()` โหลด split, feature, session schedule และ completeness registries
3. ตรวจ symbol และจอง build run directory
4. โหลด labels กับ corporate action ledger แบบ bounded
5. โหลด bars และเรียก `build_sample()` ต่อ symbol
6. เมื่อทุก symbol สำเร็จแล้วจึงเขียน sample, feature audit frame และ build report
7. สร้าง/validate/write run manifest
8. คืน summary ให้ CLI พิมพ์เป็น JSON

ถ้า fail ก่อนมี artifact run directory ที่ว่างจะถูกลบได้ แต่ถ้ามีหลักฐานถูกเขียนแล้วจะไม่ลบหรือ
overwrite แบบเงียบ ๆ

## `audit.py`

`run()` ทำงานตามลำดับ:

1. ตรวจว่า parent `RUN_ID` เป็น stage build
2. verify config/input/registry pins อีกครั้ง
3. อ่าน parent manifest, sidecars, sample และ feature frames ทุก symbol
4. inherit feature set และ max date จาก parent
5. รัน direct gates และ NC1
6. โหลด source แบบ bounded แล้ว rebuild เหมือน parent
7. รัน reproducibility, invariance, future perturbation, NC3 และ NC4
8. เขียน gate report และ audit manifest
9. เรียก `assert_all_pass()` หลังเก็บ evidence แล้ว

`audit` ไม่รับ `--symbol` เพราะ verdict ต้องครอบคลุม parent run ทั้งก้อน และไม่รับ
`--max-trade-date` เพราะขอบเขตต้องมาจาก parent manifest

ดูรายละเอียดระดับ function และ artifact ที่ [`../README.md`](../README.md)
