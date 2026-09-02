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

ผลรันจริง `2026-09-02`: ledger บันทึก baseline `C00–C04` ทั้ง ADVANC/KBANK ครบ 10 PASS runs และ
เก็บ infrastructure attempt ที่ INVALID ไว้หนึ่ง run; ทุก config ถูก commit ก่อน config ถัดไป

`run_manifest.json` เป็น artifact ภายใน gitignored run directory ไม่ใช่สิ่งเดียวกับ ledger ใน
`records/` แต่ outcome ต้องอ้างถึง `RUN_ID` และ artifact hash ของ run เดียวกัน
