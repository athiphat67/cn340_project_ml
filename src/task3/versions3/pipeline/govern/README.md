# Pipeline Governance

package นี้สร้างหลักฐาน lineage ของแต่ละ run และบังคับ validation access ผ่าน ledger ที่ commit
อยู่ใน [`../../records/`](../../records/)

## ไฟล์ปัจจุบัน

| ไฟล์ | สถานะ | หน้าที่ |
|---|---|---|
| `manifest.py` | ใช้งานได้ | hash source code, สร้างและ validate `run_manifest.json` |
| `__init__.py` | ใช้งานได้ | export module `manifest` และ `ledger` |
| `ledger.py` | ใช้งานได้ใน M7 | append `ACCESS`/`OUTCOME`, lock+fsync และออก permit ที่ตรวจกลับกับ ledger จริง |

## Manifest flow

```text
stage starts
  +-- utc_now() บันทึก started_at
  +-- code_files()/code_sha256() hash Python source
  +-- stage ทำงานและรวบรวม artifact hash
  +-- build_manifest()
        +-- run/config/parent identity
        +-- input + registry + code + environment hashes
        +-- cutoff/access mode
        +-- resolved parameters, seed, fold และ fit state
        +-- artifact hashes
  +-- validate_manifest()
  +-- io.writers.write_json()
```

manifest ของ `audit` ต้องมี `parent_run_id`; manifest ของ `build` ไม่มี parent ทุก manifest
ต้องบอกอย่างชัดเจนว่าส่วน model/fold ที่ยังไม่ applicable อยู่ในสถานะใด

## Validation ledger flow

```text
append_access() -> ACCESS record + ValidationPermit
                          |
                          +-> M7 runner assert_permit() ก่อนแตะ OOF
                          |
append_outcome() <--------+   append ผล/หลักฐาน ห้ามแก้ record เดิม
```

permit ผูก symbol, config/hash, model variant, feature set และ RUN_ID; หาก ledger หาย ถูกแก้ หรือ
identity ไม่ตรง runner จะหยุดด้วย `LedgerError` ก่อนสร้าง OOF prediction

สถานะถึง `2026-09-03`: ledger มี 38 records หรือ 19 ACCESS/OUTCOME pairs · baseline
`C00–C04` ทั้ง ADVANC/KBANK มี 10 PASS runs, infrastructure attempt มี 1 INVALID run และ
candidate C05–C08 ที่รันแล้วมี algorithmic outcomes เป็น 3 `DEV_ELIGIBLE` กับ 5
`INCONCLUSIVE`; 7 runs ใหม่ใน sequence 25–38 ถูก `QUARANTINED` จาก champion selection
เพราะไม่มี per-config ledger commit ตามข้อ 11.3 และรอ owner final disposition ·
ดูรายละเอียดที่ [`../../README.md#ผล-governed-development-c04c08`](../../README.md#ผล-governed-development-c04c08)

`run_manifest.json` เป็น artifact ภายใน gitignored run directory ไม่ใช่สิ่งเดียวกับ ledger ใน
`records/` แต่ outcome ต้องอ้างถึง `RUN_ID` และ artifact hash ของ run เดียวกัน
